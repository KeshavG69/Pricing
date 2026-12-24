"""
API keys for connecting another application (Collecct) to a PriceIQ account.

Creating, listing and revoking keys needs a normal login: a key can never manage keys.
`whoami` is the one route here a key may call, so the other application can confirm the
connection and show which PriceIQ organization it reached.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from auth import api_keys
from auth.dependencies import get_current_user
from utils.organizations import get_organization_crud
from utils.rate_limit import rate_limit_user

router = APIRouter(prefix="/api/api-keys", tags=["api-keys"])


class KeyCreate(BaseModel):
    name: str = Field(default="", max_length=80)


def _login_only(current_user: dict) -> None:
    if current_user.get("via_api_key"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Sign in to PriceIQ to manage API keys.")


@router.get("")
async def list_my_keys(current_user: dict = Depends(get_current_user)):
    _login_only(current_user)
    return {"keys": api_keys.list_keys(current_user)}


@router.post("", dependencies=[Depends(rate_limit_user("api_key_create", "10/hour"))])
async def create_my_key(body: KeyCreate, current_user: dict = Depends(get_current_user)):
    """Create a key for the organization the user is in now. The key is in this response only."""
    _login_only(current_user)
    if api_keys.count_keys(current_user) >= api_keys.MAX_KEYS_PER_USER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="You have the most keys allowed. Revoke one you no longer use first.")
    shown, plain = api_keys.create_key(current_user, body.name)
    return {**shown, "key": plain}


@router.delete("/{key_id}")
async def revoke_my_key(key_id: str, current_user: dict = Depends(get_current_user)):
    _login_only(current_user)
    if not api_keys.revoke_key(current_user, key_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That key was not found.")
    return {"revoked": True}


@router.get("/whoami")
async def whoami(current_user: dict = Depends(get_current_user)):
    """Who this credential acts for. Used by a connected application to confirm the connection."""
    org = get_organization_crud().get_by_id(current_user["organization_id"]) or {}
    return {
        "email": current_user.get("email"),
        "organization_id": str(current_user["organization_id"]),
        "organization_name": org.get("name"),
        "via_api_key": bool(current_user.get("via_api_key")),
    }
