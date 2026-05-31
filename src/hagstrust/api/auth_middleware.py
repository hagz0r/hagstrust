"""Google OAuth singleton client + session-cookie dependency.

The OAuth client is initialised lazily on first use.  If
``GOOGLE_OAUTH_CLIENT_ID`` is absent from the environment the module is
importable but every consumer must check ``is_oauth_configured()`` and
return HTTP 503 before calling any Authlib method.
"""
from __future__ import annotations

import logging
import os
import secrets
import time
from typing import Any

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_COOKIE_NAME = "hs_session"
_SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days in seconds
_GOOGLE_CONF_URL = (
    "https://accounts.google.com/.well-known/openid-configuration"
)

# ---------------------------------------------------------------------------
# Session secret resolution
# ---------------------------------------------------------------------------

def _resolve_session_secret() -> str:
    """Return the session signing secret.

    Production (HAGSTRUST_ENV != 'dev'): SESSION_SECRET_KEY must be set;
    raises RuntimeError otherwise.
    Dev: generates a random per-process key and logs a warning.
    """
    secret = os.environ.get("SESSION_SECRET_KEY")
    if secret:
        return secret
    env = os.environ.get("HAGSTRUST_ENV", "").lower()
    if env != "dev":
        raise RuntimeError(
            "SESSION_SECRET_KEY env var must be set in non-dev environments. "
            "Refusing to start with an insecure session secret."
        )
    random_secret = secrets.token_hex(32)
    logger.warning(
        "SESSION_SECRET_KEY is unset in dev mode. "
        "Using a random per-process secret — all sessions will be invalidated on restart."
    )
    return random_secret


_SESSION_SECRET: str = _resolve_session_secret()

# ---------------------------------------------------------------------------
# Lazy OAuth client singleton
# ---------------------------------------------------------------------------

_oauth_client: Any | None = None  # authlib.integrations.httpx_client.AsyncOAuth2Client


def is_oauth_configured() -> bool:
    """Return True when Google OAuth env vars are present."""
    return bool(os.environ.get("GOOGLE_OAUTH_CLIENT_ID"))


def get_oauth_client() -> Any:
    """Return (and lazily create) the Authlib OAuth2 client.

    Raises RuntimeError if credentials are not set.
    """
    global _oauth_client  # noqa: PLW0603
    if _oauth_client is not None:
        return _oauth_client

    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET not set"
        )

    from authlib.integrations.httpx_client import AsyncOAuth2Client  # type: ignore[import]

    _oauth_client = AsyncOAuth2Client(
        client_id=client_id,
        client_secret=client_secret,
        scope="openid email profile",
    )
    return _oauth_client


# ---------------------------------------------------------------------------
# Session cookie helpers
# ---------------------------------------------------------------------------

def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_SESSION_SECRET, salt="hs-session")


# ---------------------------------------------------------------------------
# CSRF nonce store (in-process; sufficient for single-process deployments)
# ---------------------------------------------------------------------------

# Maps nonce -> (next_url, expiry_timestamp).  Entries are consumed on use.
_csrf_nonces: dict[str, tuple[str, float]] = {}
_CSRF_TTL = 600  # 10 minutes


def create_csrf_state(next_url: str) -> str:
    """Generate a cryptographic nonce, store it, and return it as the state."""
    nonce = secrets.token_urlsafe(32)
    _csrf_nonces[nonce] = (next_url, time.time() + _CSRF_TTL)
    return nonce


def consume_csrf_state(state: str) -> str:
    """Validate *state* nonce; return the stored next_url or raise HTTP 400."""
    entry = _csrf_nonces.pop(state, None)
    if entry is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid or missing OAuth state (CSRF check failed)",
        )
    next_url, expiry = entry
    if time.time() > expiry:
        raise HTTPException(status_code=400, detail="OAuth state expired")
    return next_url


def encode_session(user: dict[str, Any]) -> str:
    """Serialise *user* dict to a signed, timed token."""
    return _get_serializer().dumps(user)


def decode_session(token: str) -> dict[str, Any]:
    """Decode and verify a session token.

    Raises HTTPException(401) on invalid / expired tokens.
    """
    try:
        payload = _get_serializer().loads(token, max_age=_SESSION_MAX_AGE)
    except SignatureExpired as exc:
        raise HTTPException(status_code=401, detail="Session expired") from exc
    except BadSignature as exc:
        raise HTTPException(status_code=401, detail="Invalid session") from exc
    return payload  # type: ignore[return-value]


def set_session_cookie(response: Any, user: dict[str, Any]) -> None:
    """Write the signed session cookie onto *response*."""
    secure = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    token = encode_session(user)
    response.set_cookie(
        key=_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=_SESSION_MAX_AGE,
    )


def clear_session_cookie(response: Any) -> None:
    """Expire the session cookie on *response*."""
    response.delete_cookie(
        key=_COOKIE_NAME,
        httponly=True,
        samesite="lax",
    )


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------

async def get_current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency — reads + validates the session cookie.

    Returns the stored user dict ``{email, name, picture}``.
    Raises HTTP 401 if the cookie is absent, expired, or invalid.
    """
    token = request.cookies.get(_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return decode_session(token)


# ---------------------------------------------------------------------------
# Allowed-email guard
# ---------------------------------------------------------------------------

def _allowed_emails() -> set[str] | None:
    raw = os.environ.get("ALLOWED_LOGIN_EMAILS", "").strip()
    if not raw:
        return None  # no whitelist → allow everyone
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def assert_email_allowed(email: str) -> None:
    """Raise HTTP 403 if *email* is not on the whitelist (when one is set)."""
    allowed = _allowed_emails()
    if allowed is not None and email.lower() not in allowed:
        raise HTTPException(
            status_code=403,
            detail="This Google account is not allowed to access this service.",
        )
