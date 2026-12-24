"""
The one place login tokens (JWTs) are signed and checked.

Algorithm: HS512 (HMAC with SHA-512), the hash size NSA's CNSA 2.0 suite
calls for. It is fixed here rather than read from configuration, and decoding
accepts only HS512, so a token signed any other way (HS256 from before this
change, RS256, "none") is rejected.

The key is settings.SECRET_KEY; app/settings.py refuses to start a deployed
server unless it is at least 64 bytes.
"""

from typing import Any, Dict

from jose import jwt

from app.settings import settings

JWT_ALGORITHM = "HS512"


def encode_jwt(claims: Dict[str, Any]) -> str:
    """Sign claims into a JWT."""
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_jwt(token: str) -> Dict[str, Any]:
    """Verify signature and expiry, and return the claims. Raises jose.JWTError."""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[JWT_ALGORITHM])
