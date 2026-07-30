"""Google OAuth 2.0 login/callback/me/logout routes.

All routes return HTTP 503 when ``GOOGLE_OAUTH_CLIENT_ID`` is not set so the
API boots cleanly in environments that have not yet received OAuth credentials.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse

from hagstrust.api.auth_middleware import (
    assert_email_allowed,
    clear_session_cookie,
    consume_csrf_state,
    create_csrf_state,
    get_current_user,
    get_oauth_client,
    is_oauth_configured,
    set_session_cookie,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])

_503_BODY = {
    "detail": (
        "Google OAuth is not configured on this server. "
        "Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET."
    )
}

_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


def _callback_url(request: Request) -> str:
    base = os.environ.get("OAUTH_REDIRECT_BASE_URL", str(request.base_url).rstrip("/"))
    return f"{base}/v1/auth/google/callback"


def _post_login_default() -> str:
    """Where to send the user when no ?next= param is given.

    Defaults to the frontend dev URL because the API root (port 8000 /) has
    no handler. Override with FRONTEND_BASE_URL or POST_LOGIN_REDIRECT_URL.
    """
    return (
        os.environ.get("POST_LOGIN_REDIRECT_URL")
        or os.environ.get("FRONTEND_BASE_URL")
        or "http://127.0.0.1:5173/"
    )


def _safe_next(raw: str | None) -> str:
    """Return *raw* only when it is a safe same-origin path.

    Falls back to the frontend base URL (env-configurable) when *raw* is
    missing or fails the same-origin check.
    """
    if not raw:
        return _post_login_default()
    if "://" in raw or raw.startswith("//"):
        return _post_login_default()
    return raw


# ---------------------------------------------------------------------------
# GET /v1/auth/google/login
# ---------------------------------------------------------------------------

@router.get("/google/login")
async def google_login(request: Request) -> RedirectResponse:
    """Redirect the browser to the Google consent screen."""
    if not is_oauth_configured():
        return JSONResponse(status_code=503, content=_503_BODY)  # type: ignore[return-value]

    client = get_oauth_client()
    redirect_uri = _callback_url(request)
    next_url = _safe_next(request.query_params.get("next"))
    csrf_state = create_csrf_state(next_url)
    uri, _state = client.create_authorization_url(
        "https://accounts.google.com/o/oauth2/v2/auth",
        redirect_uri=redirect_uri,
        state=csrf_state,
    )
    return RedirectResponse(url=uri)


# ---------------------------------------------------------------------------
# GET /v1/auth/google/callback
# ---------------------------------------------------------------------------

@router.get("/google/callback")
async def google_callback(request: Request) -> RedirectResponse:
    """Exchange the authorisation code for a token, fetch user info, set cookie."""
    if not is_oauth_configured():
        return JSONResponse(status_code=503, content=_503_BODY)  # type: ignore[return-value]

    code = request.query_params.get("code")
    if not code:
        return JSONResponse(status_code=400, content={"detail": "Missing code"})  # type: ignore[return-value]

    state = request.query_params.get("state", "")
    next_url = consume_csrf_state(state)  # raises HTTP 400 on CSRF failure

    client = get_oauth_client()
    redirect_uri = _callback_url(request)

    token = await client.fetch_token(
        _GOOGLE_TOKEN_URL,
        code=code,
        redirect_uri=redirect_uri,
    )

    # Authlib's AsyncOAuth2Client.get(url, token=token) signature differs
    # across versions; using the bearer header directly is portable across
    # httpx-backed clients.
    access_token = token.get("access_token") if isinstance(token, dict) else getattr(token, "access_token", None)
    if not access_token:
        return JSONResponse(status_code=502, content={"detail": "Google did not return an access_token"})  # type: ignore[return-value]
    resp = await client.get(
        _GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    resp.raise_for_status()
    info: dict[str, Any] = resp.json()

    email: str = info.get("email", "")
    assert_email_allowed(email)

    user = {
        "email": email,
        "name": info.get("name", ""),
        "picture": info.get("picture", ""),
    }

    response = RedirectResponse(url=next_url)
    set_session_cookie(response, user)
    return response


# ---------------------------------------------------------------------------
# GET /v1/auth/me
# ---------------------------------------------------------------------------

@router.get("/me")
async def me(user: dict = Depends(get_current_user)) -> dict:
    """Return the currently authenticated user.  Raises 401 if not logged in."""
    return user


# ---------------------------------------------------------------------------
# POST /v1/auth/logout
# ---------------------------------------------------------------------------

@router.post("/logout")
async def logout() -> JSONResponse:
    """Clear the session cookie."""
    response = JSONResponse(content={"detail": "Logged out"})
    clear_session_cookie(response)
    return response
