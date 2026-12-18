from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import RedirectResponse

from app import oauth
from app.dependencies import CurrentUser, DbSession
from app.errors import BusinessRuleError
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.security import check_oauth_state, create_oauth_state
from app.services import users as service

router = APIRouter(prefix="/auth", tags=["auth"])


def _token(db, user) -> TokenResponse:
    token, expires_in = service.issue_token(db, user)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, db: DbSession):
    return service.register(db, data)


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: DbSession):
    return _token(db, service.authenticate(db, data))


@router.post("/refresh", response_model=TokenResponse)
def refresh(principal: CurrentUser, db: DbSession):
    """A new token with the user's current family and role (after a role change)."""
    return _token(db, principal.user)


def _provider(provider: str) -> str:
    if provider not in oauth.PROVIDERS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown OAuth provider")
    if oauth.credentials(provider) is None:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"{provider} login is not configured")
    return provider


@router.get("/oauth/{provider}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
def oauth_start(provider: str):
    """Redirects the browser to Google / Facebook."""
    provider = _provider(provider)
    return RedirectResponse(oauth.authorize_url(provider, create_oauth_state(provider)))


@router.get("/oauth/{provider}/callback", response_model=TokenResponse)
def oauth_callback(
    provider: str,
    db: DbSession,
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
):
    provider = _provider(provider)
    if not check_oauth_state(state, provider):
        raise BusinessRuleError("Invalid or expired state: start the login again")
    try:
        profile = oauth.fetch_profile(provider, code)
    except oauth.OAuthError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    return _token(db, service.oauth_login(db, provider, profile))
