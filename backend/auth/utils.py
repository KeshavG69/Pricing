import bcrypt
from jose import JWTError
from datetime import datetime, timedelta
from typing import Optional
import uuid
from .models import TokenData
from app.settings import settings

ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES
from .blacklist import is_token_blacklisted
from .jwt_tokens import encode_jwt, decode_jwt


def hash_password(password: str) -> str:
    """Hash a password using bcrypt"""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash"""
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({"exp": expire, "type": "access"})
    encoded_jwt = encode_jwt(to_encode)
    return encoded_jwt


async def verify_token(token: str) -> Optional[TokenData]:
    """Verify JWT token and return token data (async)"""
    try:
        payload = decode_jwt(token)
        if payload.get("type", "access") != "access":
            return None  # a refresh token is not a login
        email: str = payload.get("sub")
        if email is None:
            return None

        # Check if token is blacklisted
        if await is_token_blacklisted(email, token):
            return None  # Token is blacklisted

        token_data = TokenData(email=email)
        return token_data
    except JWTError:
        return None


def generate_user_id() -> str:
    """Generate a unique user ID"""
    return str(uuid.uuid4())
