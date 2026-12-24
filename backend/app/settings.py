"""Application settings and configuration."""

import os
from typing import Optional

from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings

# The value shipped in .env.example. A deployment still using it lets anyone
# who has read this repository forge a login token for any user.
PLACEHOLDER_SECRET_KEY = "your-secret-key-change-this-in-production"

# HS512 (HMAC-SHA-512) is the JWT algorithm; see auth/jwt_tokens.py. Its key
# must be at least as long as the hash output: 512 bits = 64 bytes.
MIN_SECRET_KEY_BYTES = 64

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class Settings(BaseSettings):
    """Application configuration from environment variables."""

    OPENROUTER_API_KEY: str
    OPENROUTER_MODEL: str = "openai/gpt-4o"
    OPENAI_API_KEY: str
    CLAUDE_API_KEY: str
    CLAUDE_BASE_URL: str = "https://api.anthropic.com/v1"
    DEBUG_MODE:bool=False
    # LlamaCloud API for document extraction
    LLAMA_CLOUD_API_KEY: str

    # MongoDB configuration
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DATABASE: str = "testing"
    EXA_API_KEY:str=""

    # CareerOneStop API (free gov API for wage data by SOC code)
    CAREERONESTOP_API_KEY: str = ""  # Register at careeronestop.org

    # BLS API (optional - CareerOneStop is easier)
    BLS_API_KEY: str = "73847c2940aa4d59ac8f5f3e77154520"

    # iDrive e2 configuration (S3-compatible storage, optional)
    IDRIVE_E2_ENDPOINT: str = ""
    IDRIVE_E2_ACCESS_KEY: str = ""
    IDRIVE_E2_SECRET_KEY: str = ""
    IDRIVE_E2_BUCKET: str = ""

    # Pinecone configuration (for GSA labor category search)
    PINECONE_API_KEY: str = ""
    PINECONE_INDEX_NAME: str = "gsa-labor-categories"

    # Help Center Pinecone index (separate from GSA)
    HELP_CENTER_PINECONE_INDEX_NAME: str = "help-center"

    # Redis (Celery broker/backend)
    REDIS_URL: str = "redis://localhost:6379"

    # Admin dashboard credentials (HTTP Basic Auth at /admin/users)
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "changeme"

    # SAM.gov API key (RFP Radar opportunity scanner).
    # Free key from sam.gov → Account Details → API Key (rotates every 90 days).
    # When empty, samgov_client raises a clear error; when set, all requests
    # use the documented keyed v2 endpoint at api.sam.gov/opportunities/v2.
    SAMGOV_API_KEY: str = ""

    # ── Authentication / JWT ─────────────────────────────────────────────
    # Signs every login token (HS512). Deployed environments refuse to start
    # unless this is a random value of at least 64 bytes. Generate one with:
    #   python -c "import secrets; print(secrets.token_urlsafe(64))"
    # The algorithm is fixed in code (auth/jwt_tokens.py); an ALGORITHM env
    # var left over from older configs is ignored.
    SECRET_KEY: str = PLACEHOLDER_SECRET_KEY
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Deployment environment (drives cookie security defaults)
    ENVIRONMENT: str = "development"

    # ── Rate limiting (utils/rate_limit.py) ──────────────────────────────
    RATE_LIMIT_ENABLED: bool = True
    # Header the edge proxy sets to the real client IP, overwriting any value the
    # client sent. Railway's edge sets X-Real-IP; its X-Forwarded-For ends in an
    # edge address that changes per request, so keying on that never limits.
    # Empty = fall back to X-Forwarded-For with RATE_LIMIT_TRUSTED_PROXY_HOPS.
    RATE_LIMIT_CLIENT_IP_HEADER: str = "x-real-ip"
    # Fallback only: number of trusted proxies, read from the right of X-Forwarded-For.
    RATE_LIMIT_TRUSTED_PROXY_HOPS: int = 1

    # ── E2B code sandbox (utils/e2b_sandbox.py) ──────────────────────────
    # Model-written Python runs in an E2B microVM, one per chat session, never
    # in this process. Empty key = the Python tool is switched off.
    E2B_API_KEY: str = ""
    # Custom template built from backend/e2b.Dockerfile (document libraries +
    # LibreOffice). Empty = E2B's stock code-interpreter template.
    E2B_TEMPLATE_ID: str = ""
    # Absolute lifetime per resume; on expiry the box pauses instead of dying.
    E2B_SANDBOX_TIMEOUT_S: int = 1800
    # Pause this long after a chat turn ends, unless the box was used again.
    E2B_PAUSE_GRACE_S: int = 30
    E2B_EXEC_TIMEOUT_S: int = 180
    # Paused boxes unused this long are killed by the hourly reaper.
    E2B_SANDBOX_MAX_IDLE_DAYS: int = 7
    E2B_ALLOW_INTERNET: bool = False

    # ── Cookie configuration ─────────────────────────────────────────────
    COOKIE_DOMAIN: Optional[str] = None  # None = current domain
    # env var COOKIE_SAMESITE overrides the derived default (see property below)
    COOKIE_SAMESITE_OVERRIDE: Optional[str] = Field(default=None, alias="COOKIE_SAMESITE")
    COOKIE_ACCESS_TOKEN_NAME: str = "access_token"
    COOKIE_REFRESH_TOKEN_NAME: str = "refresh_token"

    # ── Frontend URL (CORS, email links) ─────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Email configuration ──────────────────────────────────────────────
    # Preferred: Resend HTTP API (no SMTP auth pain). Set RESEND_API_KEY and
    # `EmailService` will route through Resend. SMTP_* vars below remain a
    # fallback used only when RESEND_API_KEY is empty (mostly local dev).
    RESEND_API_KEY: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    FROM_EMAIL: str = "noreply@priceiq.com"
    FROM_NAME: str = "PriceIQ"

    # ── Google OAuth ─────────────────────────────────────────────────────
    GOOGLE_CLIENT_ID: Optional[str] = None

    # ── Terms and Conditions ─────────────────────────────────────────────
    CURRENT_TERMS_VERSION: str = "1.0.0"

    @field_validator("COOKIE_DOMAIN", mode="before")
    @classmethod
    def _empty_cookie_domain_to_none(cls, v):
        # Treat an empty COOKIE_DOMAIN env value as "current domain"
        return v or None

    @property
    def IS_DEPLOYED(self) -> bool:
        """
        True anywhere except a developer's machine.

        Not just ENVIRONMENT == "production": a deployment that forgot to set
        ENVIRONMENT still serves a real frontend URL, and must still get the
        startup security checks below.
        """
        if self.ENVIRONMENT != "development":
            return True
        host = (urlparse(self.FRONTEND_URL).hostname or "").lower()
        return host not in _LOCAL_HOSTS

    @model_validator(mode="after")
    def _refuse_insecure_deployed_config(self):
        """
        Stop a deployed server (API or Celery worker) from starting with
        security settings that are only acceptable on a laptop. Values are
        never included in the message.
        """
        problems = []
        key_bytes = len(self.SECRET_KEY.encode("utf-8"))
        if self.SECRET_KEY == PLACEHOLDER_SECRET_KEY:
            problems.append("SECRET_KEY is the placeholder from .env.example")
        elif key_bytes < MIN_SECRET_KEY_BYTES:
            problems.append(
                f"SECRET_KEY is {key_bytes} bytes; HS512 needs at least "
                f"{MIN_SECRET_KEY_BYTES}"
            )
        # client/llama_client.py reads this from the process environment (not
        # .env) to turn off TLS certificate checks; never allowed when deployed.
        if os.environ.get("DISABLE_SSL_VERIFY", "false").lower() == "true":
            problems.append("DISABLE_SSL_VERIFY is true")

        if not problems:
            return self
        fix = (
            'Generate a key with: python -c "import secrets; '
            'print(secrets.token_urlsafe(64))"'
        )
        if self.IS_DEPLOYED:
            # RuntimeError, not ValueError: pydantic wraps a ValueError in a
            # ValidationError that prints every settings value, API keys included.
            raise RuntimeError(
                "Refusing to start with insecure settings: "
                + "; ".join(problems) + ". " + fix
            )
        import logging
        logging.getLogger(__name__).warning(
            "Insecure settings (allowed only in local development): %s. %s",
            "; ".join(problems), fix,
        )
        return self

    @property
    def COOKIE_SECURE(self) -> bool:
        """HTTPS-only cookies in production."""
        return self.ENVIRONMENT == "production"

    @property
    def COOKIE_SAMESITE(self) -> str:
        """Cross-origin cookies need "none" with secure=True; "lax" otherwise."""
        if self.COOKIE_SAMESITE_OVERRIDE:
            return self.COOKIE_SAMESITE_OVERRIDE
        return "none" if self.COOKIE_SECURE else "lax"

    class Config:
        env_file = ".env"

        env_file_encoding = "utf-8"
        extra = "ignore"
        populate_by_name = True


settings = Settings()
