"""
API keys: how another application (Collecct) acts for a PriceIQ user.

A key is created by a signed-in user, shown once, and stored only as a SHA-256 hash. It is
bound to ONE organization (the one the user was in when they made it), so switching workspace
in the browser never moves an integration's work or billing. It can be revoked at any time.

A key is deliberately weaker than a login: it reaches only the routes in ALLOWED below (upload a
solicitation, read its status and result, buy advanced analysis for it, export it, read billing
status). The only money it can spend is what a person spends from the proposal page: the basic
price on upload and the advanced price on one of its organisation's own proposals, each once.
It can never charge an arbitrary amount, manage members or settings, delete anything, or
create another key.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId

from auth.database import get_mongodb_client

PREFIX = "piq_"
MAX_KEYS_PER_USER = 10
_ID = r"[0-9a-fA-F]{24}"

# (method, full path) a key may call. An allowlist, not a blocklist: a new route is closed to
# keys until someone decides it should be open.
ALLOWED: tuple[tuple[str, re.Pattern], ...] = tuple((m, re.compile(p)) for m, p in (
    ("GET", r"^/api/api-keys/whoami$"),
    ("GET", r"^/api/billing/status$"),
    ("POST", r"^/api/proposals/upload$"),
    ("GET", rf"^/api/proposals/{_ID}$"),
    ("GET", rf"^/api/proposals/{_ID}/status$"),
    ("GET", rf"^/api/proposals/{_ID}/summary$"),
    ("POST", rf"^/api/proposals/{_ID}/advanced$"),
    ("GET", rf"^/api/excel/generate-from-proposal/{_ID}$"),
))


def is_api_key(token: str) -> bool:
    return token.startswith(PREFIX)


def allowed(method: str, path: str) -> bool:
    path = path.rstrip("/") or "/"
    return any(m == method.upper() and p.match(path) for m, p in ALLOWED)


def _hash(plain: str) -> str:
    return hashlib.sha256(plain.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _col():
    return get_mongodb_client().get_collection("api_keys")


def _public(doc: dict) -> dict:
    """What a screen may show: never the hash."""
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name") or "API key",
        "hint": doc.get("hint"),
        "created_at": doc.get("created_at"),
        "last_used_at": doc.get("last_used_at"),
    }


def create_key(user: dict, name: str) -> tuple[dict, str]:
    """A new key for this user in the organization they are in now. Returns (what to show, the
    key itself). The key is returned here once and can never be read again."""
    plain = PREFIX + secrets.token_urlsafe(32)
    doc = {
        "key_hash": _hash(plain),
        "hint": f"{plain[:8]}…{plain[-4:]}",
        "name": (name or "").strip()[:80] or "API key",
        "user_id": user["_id"],
        "organization_id": user["organization_id"],
        "created_at": _now(),
        "last_used_at": None,
        "revoked_at": None,
    }
    doc["_id"] = _col().insert_one(doc).inserted_id
    return _public(doc), plain


def count_keys(user: dict) -> int:
    return _col().count_documents({"user_id": user["_id"], "organization_id": user["organization_id"],
                                   "revoked_at": None})


def list_keys(user: dict) -> list[dict]:
    rows = _col().find({"user_id": user["_id"], "organization_id": user["organization_id"],
                        "revoked_at": None}).sort("created_at", -1)
    return [_public(r) for r in rows]


def revoke_key(user: dict, key_id: str) -> bool:
    try:
        oid = ObjectId(key_id)
    except Exception:
        return False
    r = _col().update_one({"_id": oid, "user_id": user["_id"], "revoked_at": None},
                          {"$set": {"revoked_at": _now()}})
    return r.modified_count == 1


def revoke_for_user(user_id, organization_id=None) -> int:
    """Called when a person leaves an organization or deletes their account."""
    q = {"user_id": user_id, "revoked_at": None}
    if organization_id is not None:
        q["organization_id"] = organization_id
    return _col().update_many(q, {"$set": {"revoked_at": _now()}}).modified_count


def resolve(plain: str) -> Optional[dict]:
    """The live key record for this key, or None. Marks it used (at most once a minute)."""
    doc = _col().find_one({"key_hash": _hash(plain), "revoked_at": None})
    if not doc:
        return None
    last = doc.get("last_used_at")
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last is None or (_now() - last).total_seconds() > 60:
        _col().update_one({"_id": doc["_id"]}, {"$set": {"last_used_at": _now()}})
    return doc


def ensure_indexes() -> None:
    _col().create_index("key_hash", unique=True)
    _col().create_index([("user_id", 1), ("organization_id", 1)])
