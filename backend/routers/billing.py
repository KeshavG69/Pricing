"""
Billing API router for Stripe payments.
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from bson import ObjectId

from auth.dependencies import get_current_user, require_admin
from client.stripe_client import get_stripe_service, ChargeType, StripeError
from utils.billing_crud import get_billing_crud
from utils.organizations import get_organization_crud
from utils.proposals import get_proposal_crud

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/billing", tags=["billing"])


# =============================================================================
# REQUEST MODELS (Only what we need)
# =============================================================================

class PaymentMethodRequest(BaseModel):
    payment_method_id: str


class ChargeRequest(BaseModel):
    proposal_id: str
    charge_type: str  # "basic" or "advanced"


# =============================================================================
# SETUP INTENT (For Adding Cards)
# =============================================================================

@router.post("/setup-intent")
async def create_setup_intent(current_user: dict = Depends(require_admin)):
    """Create SetupIntent for adding payment method. Admin only."""
    stripe_service = get_stripe_service()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    org_crud = get_organization_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org:
        raise HTTPException(404, "Organization not found")

    try:
        # Create Stripe customer if needed, or if the stored one has gone
        # stale (Stripe account/key rotation, manual deletion) — otherwise
        # this org would be permanently stuck unable to ever add a card.
        customer_id = org.get("stripe_customer_id")
        if customer_id and not stripe_service.customer_exists(customer_id):
            logger.warning(f"Stale stripe_customer_id {customer_id} for org {org['_id']}; recreating")
            customer_id = None

        if not customer_id:
            customer_id = stripe_service.create_customer(
                email=current_user["email"],
                name=org["name"],
                organization_id=str(org["_id"])
            )
            org_crud.collection.update_one(
                {"_id": org["_id"]},
                {
                    "$set": {"stripe_customer_id": customer_id, "updated_at": datetime.utcnow()},
                    # Any saved default payment method belonged to the old
                    # (now-invalid) customer — it can't carry over.
                    "$unset": {"default_payment_method_id": ""},
                }
            )

        result = stripe_service.create_setup_intent(customer_id)
        return result

    except StripeError as e:
        raise HTTPException(500, f"Failed to create setup intent: {e.message}")


# =============================================================================
# PAYMENT METHOD MANAGEMENT
# =============================================================================

@router.post("/payment-methods", status_code=201)
async def save_payment_method(data: PaymentMethodRequest, current_user: dict = Depends(require_admin)):
    """Save payment method after SetupIntent. Admin only."""
    stripe_service = get_stripe_service()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    org_crud = get_organization_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org or not org.get("stripe_customer_id"):
        raise HTTPException(400, "Organization not set up for billing")

    try:
        stripe_service.attach_payment_method(
            customer_id=org["stripe_customer_id"],
            payment_method_id=data.payment_method_id,
            set_as_default=True
        )

        org_crud.collection.update_one(
            {"_id": org["_id"]},
            {"$set": {"default_payment_method_id": data.payment_method_id, "updated_at": datetime.utcnow()}}
        )

        # Auto-completion hook: Mark payment added
        try:
            from utils.onboarding import get_onboarding_crud
            onboarding_crud = get_onboarding_crud()
            onboarding_crud.update_task(
                user_id=str(current_user["_id"]),
                organization_id=str(current_user["organization_id"]),
                task_id="payment_added",
                completed=True
            )
        except Exception as e:
            # Don't fail request if onboarding update fails
            print(f"Failed to update onboarding progress: {e}")

        return {"message": "Payment method saved"}

    except StripeError as e:
        raise HTTPException(400, f"Failed to save payment method: {e.message}")


@router.get("/payment-methods")
async def list_payment_methods(current_user: dict = Depends(require_admin)):
    """List saved payment methods. Admin only."""
    stripe_service = get_stripe_service()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    org_crud = get_organization_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org or not org.get("stripe_customer_id"):
        return []

    try:
        methods = stripe_service.list_payment_methods(org["stripe_customer_id"])
        default_pm = org.get("default_payment_method_id")

        for m in methods:
            m["is_default"] = (m["id"] == default_pm)

        return methods

    except StripeError as e:
        raise HTTPException(500, "Failed to list payment methods")


@router.delete("/payment-methods/{payment_method_id}")
async def delete_payment_method(payment_method_id: str, current_user: dict = Depends(require_admin)):
    """Remove payment method. Admin only."""
    stripe_service = get_stripe_service()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    org_crud = get_organization_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org:
        raise HTTPException(404, "Organization not found")

    try:
        stripe_service.detach_payment_method(payment_method_id)

        if org.get("default_payment_method_id") == payment_method_id:
            org_crud.collection.update_one(
                {"_id": org["_id"]},
                {"$unset": {"default_payment_method_id": ""}, "$set": {"updated_at": datetime.utcnow()}}
            )

        return {"message": "Payment method removed"}

    except StripeError as e:
        raise HTTPException(400, f"Failed to remove payment method: {e.message}")


class SetDefaultRequest(BaseModel):
    payment_method_id: str


@router.patch("/payment-methods/default")
async def set_default_payment_method(data: SetDefaultRequest, current_user: dict = Depends(require_admin)):
    """Set a payment method as default. Admin only."""
    stripe_service = get_stripe_service()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    org_crud = get_organization_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org:
        raise HTTPException(404, "Organization not found")

    if not org.get("stripe_customer_id"):
        raise HTTPException(400, "No Stripe customer configured")

    try:
        # Update default in Stripe
        stripe_service.set_default_payment_method(org["stripe_customer_id"], data.payment_method_id)

        # Update default in our database
        org_crud.collection.update_one(
            {"_id": org["_id"]},
            {"$set": {"default_payment_method_id": data.payment_method_id, "updated_at": datetime.utcnow()}}
        )

        return {"message": "Default payment method updated"}

    except StripeError as e:
        raise HTTPException(400, f"Failed to set default payment method: {e.message}")


# =============================================================================
# BILLING STATUS
# =============================================================================

@router.get("/status")
async def get_billing_status(current_user: dict = Depends(get_current_user)):
    """Check if org has billing configured."""
    stripe_service = get_stripe_service()
    org_crud = get_organization_crud()
    proposal_crud = get_proposal_crud()
    org = org_crud.get_by_id(current_user["organization_id"])

    if not org:
        raise HTTPException(404, "Organization not found")

    # Fast field-read only — NO live Stripe call here. /status is polled on
    # every dashboard/upload/settings mount and after every card mutation, so
    # a live Stripe round-trip on this hot path can block the event loop and
    # hang the whole app during a Stripe slowdown. This drives UI hints only;
    # the authoritative live check (resolve_payment_method) runs where it
    # matters and can tolerate the latency — the upload gate and /charge.
    has_payment_method = bool(
        org.get("stripe_customer_id") and org.get("default_payment_method_id")
    )

    # Check if org qualifies for free first proposal
    # Check if they've used their free proposal (tracked by first_free_proposal_id)
    first_free_proposal_id = org.get("first_free_proposal_id")
    free_proposal_available = first_free_proposal_id is None

    # Also get current count for display purposes
    proposal_count = proposal_crud.get_org_proposal_count(current_user["organization_id"])

    return {
        "has_payment_method": has_payment_method,
        "can_create_proposals": has_payment_method or free_proposal_available,
        "is_admin": current_user.get("role") == "admin",
        "stripe_configured": stripe_service.is_configured,
        "free_proposal_available": free_proposal_available,
        "proposal_count": proposal_count,
        # What the next proposal will cost, so a connected application can say so before it uploads.
        "basic_price_cents": stripe_service.get_price(ChargeType.BASIC),
        # Advanced analysis is what unlocks the Excel workbook, so an application that wants
        # the workbook pays both.
        "advanced_price_cents": stripe_service.get_price(ChargeType.ADVANCED),
    }


# =============================================================================
# CHARGING
# =============================================================================

@router.post("/charge")
async def charge_for_proposal(data: ChargeRequest, current_user: dict = Depends(get_current_user)):
    """Charge for proposal (basic or advanced)."""
    stripe_service = get_stripe_service()
    billing_crud = get_billing_crud()
    org_crud = get_organization_crud()
    proposal_crud = get_proposal_crud()

    if not stripe_service.is_configured:
        raise HTTPException(503, "Payment service not configured")

    # Validate charge type
    if data.charge_type not in ["basic", "advanced"]:
        raise HTTPException(400, "Invalid charge type. Must be 'basic' or 'advanced'")

    charge_type = ChargeType(data.charge_type)

    # Parallel fetch: org + proposal + billing check (all independent)
    org, proposal, already_charged = await asyncio.gather(
        asyncio.to_thread(org_crud.get_by_id, current_user["organization_id"]),
        asyncio.to_thread(proposal_crud.get_by_id, data.proposal_id),
        asyncio.to_thread(billing_crud.is_proposal_charged, data.proposal_id, charge_type.value)
    )

    if not org:
        raise HTTPException(404, "Organization not found")

    if not proposal:
        raise HTTPException(404, "Proposal not found")

    if str(proposal.get("organization_id")) != str(org["_id"]):
        raise HTTPException(403, "Proposal does not belong to your organization")

    # Check if this is the org's first proposal (free)
    # We track the first_free_proposal_id to allow BOTH basic AND advanced to be free
    first_free_proposal_id = org.get("first_free_proposal_id")
    already_free_proposal = (
        first_free_proposal_id is not None and str(first_free_proposal_id) == data.proposal_id
    )

    # Try to atomically claim the free-first-proposal slot for this exact
    # proposal if the org hasn't used one yet. A plain read-then-write here
    # would let two concurrent charge requests (e.g. two different
    # proposals finishing processing around the same time) each observe
    # first_free_proposal_id=None and each be granted a free charge before
    # either commits — find_one_and_update makes the claim atomic.
    won_free_slot = False
    if first_free_proposal_id is None and charge_type == ChargeType.BASIC:
        claimed = org_crud.collection.find_one_and_update(
            {"_id": org["_id"], "first_free_proposal_id": None},
            {"$set": {"first_free_proposal_id": ObjectId(data.proposal_id), "updated_at": datetime.utcnow()}},
        )
        won_free_slot = claimed is not None

    is_first_proposal = won_free_slot or already_free_proposal

    # Only require payment method if not first proposal. resolve_payment_method
    # also self-heals org["default_payment_method_id"] in place if the stored
    # default went stale but another card is still attached, so the actual
    # Stripe charge below uses a card that's really there.
    if not is_first_proposal:
        if not org_crud.resolve_payment_method(org, stripe_service):
            raise HTTPException(402, "No payment method configured. Admin must add a card.")

    # Check if already charged (idempotent) - use pre-fetched value
    if already_charged:
        existing = billing_crud.get_proposal_billing_status(data.proposal_id, charge_type.value)
        return {"success": True, "billing_id": existing["id"] if existing else None, "already_charged": True}

    proposal_name = proposal.get("name", "Untitled")

    # Handle free first proposal
    if is_first_proposal:
        billing_id = billing_crud.create_billing_record(
            organization_id=str(org["_id"]),
            proposal_id=data.proposal_id,
            charge_type=charge_type.value,
            amount_cents=0,
            description=f"PriceIQ {charge_type.value.title()} (Free First Proposal): {proposal_name[:50]}",
            triggered_by_user_id=str(current_user["_id"]),
            status="succeeded"
        )

        # first_free_proposal_id is already claimed atomically above when
        # won_free_slot is True — only the proposal's own billing_status
        # needs updating here (also covers the already_free_proposal case:
        # charging advanced on the same proposal that already got a free
        # basic charge).
        now = datetime.utcnow()
        await asyncio.to_thread(
            proposal_crud.collection.update_one,
            {"_id": ObjectId(data.proposal_id)},
            {"$set": {"billing_status": "paid", "updated_at": now}}
        )

        return {
            "success": True,
            "billing_id": billing_id,
            "free_proposal": True,
            "amount_cents": 0,
            "auto_trigger_advanced": won_free_slot
        }

    # Get price and create billing record
    amount_cents = stripe_service.get_price(charge_type)

    billing_id = billing_crud.create_billing_record(
        organization_id=str(org["_id"]),
        proposal_id=data.proposal_id,
        charge_type=charge_type.value,
        amount_cents=amount_cents,
        description=f"PriceIQ {charge_type.value.title()}: {proposal_name[:50]}",
        triggered_by_user_id=str(current_user["_id"]),
        status="pending"
    )

    # Charge
    result = stripe_service.charge_for_proposal(
        customer_id=org["stripe_customer_id"],
        payment_method_id=org["default_payment_method_id"],
        charge_type=charge_type,
        proposal_id=data.proposal_id,
        proposal_name=proposal_name,
        organization_id=str(org["_id"])
    )

    if result["success"]:
        # Parallel update: billing + proposal
        now = datetime.utcnow()
        await asyncio.gather(
            asyncio.to_thread(
                billing_crud.collection.update_one,
                {"_id": ObjectId(billing_id)},
                {"$set": {
                    "stripe_payment_intent_id": result["payment_intent_id"],
                    "status": "succeeded",
                    "updated_at": now
                }}
            ),
            asyncio.to_thread(
                proposal_crud.collection.update_one,
                {"_id": ObjectId(data.proposal_id)},
                {"$set": {"billing_status": "paid", "updated_at": now}}
            )
        )

        return {
            "success": True,
            "billing_id": billing_id,
            "payment_intent_id": result["payment_intent_id"],
            "amount_cents": amount_cents
        }
    else:
        # Parallel update on failure
        now = datetime.utcnow()
        await asyncio.gather(
            asyncio.to_thread(
                billing_crud.collection.update_one,
                {"_id": ObjectId(billing_id)},
                {"$set": {"status": "failed", "error_message": result.get("error"), "updated_at": now}}
            ),
            # billing_status is the BASIC charge's state: it decides whether the price and the
            # proposal can be read at all. A failed advanced charge must not flip it to
            # "failed", or a paid-for basic result becomes unreadable until someone repairs it.
            asyncio.to_thread(
                proposal_crud.collection.update_one,
                {"_id": ObjectId(data.proposal_id)},
                {"$set": ({"billing_status": "failed", "updated_at": now}
                          if charge_type == ChargeType.BASIC else {"updated_at": now})}
            )
        )

        raise HTTPException(402, result.get("error", "Payment failed"))


# =============================================================================
# HISTORY
# =============================================================================

@router.get("/history")
async def get_billing_history(
    skip: int = 0,
    limit: int = 50,
    current_user: dict = Depends(require_admin)
):
    """Get billing history. Admin only."""
    billing_crud = get_billing_crud()
    records = billing_crud.get_organization_history(
        organization_id=str(current_user["organization_id"]),
        skip=skip,
        limit=limit
    )
    return {"records": records, "count": len(records)}


@router.get("/stats")
async def get_billing_stats(current_user: dict = Depends(require_admin)):
    """Get billing stats. Admin only."""
    billing_crud = get_billing_crud()
    return billing_crud.get_organization_stats(str(current_user["organization_id"]))


@router.get("/proposal/{proposal_id}")
async def get_proposal_billing(proposal_id: str, current_user: dict = Depends(get_current_user)):
    """Get billing for a proposal."""
    billing_crud = get_billing_crud()
    proposal_crud = get_proposal_crud()

    proposal = proposal_crud.get_by_id(proposal_id)
    if not proposal:
        raise HTTPException(404, "Proposal not found")

    if str(proposal.get("organization_id")) != str(current_user["organization_id"]):
        raise HTTPException(403, "Access denied")

    return {
        "proposal_id": proposal_id,
        "basic": billing_crud.get_proposal_billing_status(proposal_id, "basic"),
        "advanced": billing_crud.get_proposal_billing_status(proposal_id, "advanced")
    }
