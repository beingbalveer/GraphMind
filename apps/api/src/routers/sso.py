"""Enterprise SSO admin configuration and public sign-in routes."""

from __future__ import annotations

from html import escape
from typing import Optional

import structlog
from config import get_settings
from database import get_db
from dependencies import require_workspace_admin
from fastapi import APIRouter, Depends, Form, HTTPException, Query, status
from fastapi.responses import HTMLResponse, RedirectResponse
from models.workspace import Workspace
from schemas.sso import (
    SsoDiscoveryProvider,
    SsoDiscoveryResponse,
    SsoProviderCreate,
    SsoProviderResponse,
    SsoProviderUpdate,
)
from services.auth_service import create_access_token, create_refresh_token, set_auth_cookies
from services.sso import (
    SsoAuthError,
    SsoConfigError,
    SsoHttpClient,
    SsoService,
    get_sso_http_client,
)
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()
settings = get_settings()

router = APIRouter(prefix="/workspaces/{workspace_id}/sso/providers", tags=["Enterprise SSO Admin"])
auth_router = APIRouter(prefix="/api/v1/auth/sso", tags=["Enterprise SSO"])

GENERIC_AUTH_ERROR = "SSO authentication failed."


def _service(db: AsyncSession, http_client: SsoHttpClient) -> SsoService:
    return SsoService(db, http_client=http_client)


@router.get("", response_model=list[SsoProviderResponse])
async def list_sso_providers(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> list[SsoProviderResponse]:
    return await SsoService(db).list_providers(workspace_id)


@router.post("", response_model=SsoProviderResponse, status_code=status.HTTP_201_CREATED)
async def create_sso_provider(
    workspace_id: str,
    payload: SsoProviderCreate,
    _workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> SsoProviderResponse:
    try:
        return await SsoService(db).create_provider(workspace_id, payload)
    except SsoConfigError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None


@router.get("/{provider_id}", response_model=SsoProviderResponse)
async def get_sso_provider(
    workspace_id: str,
    provider_id: str,
    _workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> SsoProviderResponse:
    service = SsoService(db)
    provider = await service.get_provider_row(workspace_id, provider_id)
    return await service.provider_response(provider)


@router.patch("/{provider_id}", response_model=SsoProviderResponse)
async def update_sso_provider(
    workspace_id: str,
    provider_id: str,
    payload: SsoProviderUpdate,
    _workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> SsoProviderResponse:
    try:
        return await SsoService(db).update_provider(workspace_id, provider_id, payload)
    except SsoConfigError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sso_provider(
    workspace_id: str,
    provider_id: str,
    _workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    await SsoService(db).delete_provider(workspace_id, provider_id)


@auth_router.get("/discover", response_model=SsoDiscoveryResponse)
async def discover_sso(
    email: Optional[str] = Query(default=None),
    domain: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> SsoDiscoveryResponse:
    target_domain = ""
    if domain:
        target_domain = domain.strip().lower().lstrip("@")
    elif email and "@" in email:
        target_domain = email.strip().lower().rsplit("@", 1)[1]
    providers = await SsoService(db).discover(email=email, domain=domain)
    items = [SsoDiscoveryProvider.model_validate(item) for item in providers]
    return SsoDiscoveryResponse(
        domain=target_domain,
        provider=items[0] if items else None,
        providers=items,
    )


@auth_router.get("/{provider_id}/start", response_model=None)
async def start_sso(
    provider_id: str,
    next: Optional[str] = Query(default=None),
    return_to: Optional[str] = Query(default=None, alias="returnTo"),
    return_to_underscore: Optional[str] = Query(default=None, alias="return_to"),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    return_to_value = next if next is not None else (
        return_to if return_to is not None else return_to_underscore
    )
    try:
        result = await SsoService(db).start_flow(provider_id, return_to_value)
    except SsoAuthError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="SSO provider not found."
        ) from None
    if result["protocol"] == "oidc":
        return RedirectResponse(url=result["redirect_url"], status_code=status.HTTP_302_FOUND)
    form_action = escape(str(result["sso_url"]), quote=True)
    saml_request = escape(str(result["saml_request"]), quote=True)
    relay_state = escape(str(result["relay_state"]), quote=True)
    html = (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>Redirecting to SSO</title></head>"
        "<body onload=\"document.forms[0].submit()\">"
        f"<form method=\"post\" action=\"{form_action}\">"
        f"<input type=\"hidden\" name=\"SAMLRequest\" value=\"{saml_request}\">"
        f"<input type=\"hidden\" name=\"RelayState\" value=\"{relay_state}\">"
        "<noscript><button type=\"submit\">Continue to SSO</button></noscript>"
        "</form></body></html>"
    )
    return HTMLResponse(content=html)


def _finish_login(user_id: str, token_version: int, return_to: str) -> RedirectResponse:
    response = RedirectResponse(url=return_to, status_code=status.HTTP_302_FOUND)
    access_token = create_access_token(user_id)
    refresh_token = create_refresh_token(user_id, token_version)
    set_auth_cookies(response, access_token, refresh_token)
    return response


@auth_router.get("/{provider_id}/callback")
async def oidc_callback(
    provider_id: str,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    http_client: SsoHttpClient = Depends(get_sso_http_client),
) -> RedirectResponse:
    try:
        user, return_to = await _service(db, http_client).complete_oidc_callback(
            provider_id=provider_id, code=code, state=state, error=error
        )
    except SsoAuthError as exc:
        logger.warning("sso_oidc_callback_rejected", provider_id=provider_id, reason=str(exc))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=GENERIC_AUTH_ERROR
        ) from None
    logger.info("sso_login_succeeded", provider_id=provider_id, user_id=user.id, protocol="oidc")
    return _finish_login(user.id, user.token_version, return_to)


@auth_router.post("/{provider_id}/callback")
async def saml_callback(
    provider_id: str,
    saml_response: Optional[str] = Form(default=None, alias="SAMLResponse"),
    relay_state: Optional[str] = Form(default=None, alias="RelayState"),
    db: AsyncSession = Depends(get_db),
    http_client: SsoHttpClient = Depends(get_sso_http_client),
) -> RedirectResponse:
    try:
        user, return_to = await _service(db, http_client).complete_saml_callback(
            provider_id=provider_id,
            saml_response=saml_response,
            relay_state=relay_state,
        )
    except SsoAuthError as exc:
        logger.warning("sso_saml_callback_rejected", provider_id=provider_id, reason=str(exc))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=GENERIC_AUTH_ERROR
        ) from None
    logger.info("sso_login_succeeded", provider_id=provider_id, user_id=user.id, protocol="saml")
    return _finish_login(user.id, user.token_version, return_to)
