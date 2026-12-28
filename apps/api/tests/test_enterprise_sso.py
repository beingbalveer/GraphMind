"""Enterprise SSO tests using deterministic local OIDC/SAML IdP fixtures."""

import base64
import hashlib
import html as html_module
import json
import re
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.sso import SsoAuthFlow, SsoIdentity, SsoProvider
from models.user import User, WorkspaceMember
from models.workspace import Workspace
from services.auth_service import create_access_token
from services.sso import (
    DS,
    SAML,
    SAMLP,
    callback_url_for,
    canonicalize_xml,
    get_sso_http_client,
    validate_return_path,
)
from sqlalchemy import select


@pytest.fixture(autouse=True)
def _clear_sso_dependency_overrides():
    yield
    app.dependency_overrides.pop(get_sso_http_client, None)


def _error_message(response) -> str:
    payload = response.json()
    return payload.get("detail") or payload.get("error", {}).get("message", "")


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key_and_cert() -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-idp")])
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
    return key, cert_pem


def _jwks_for(key: rsa.RSAPrivateKey, kid: str = "test-key") -> dict:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return {"keys": [jwk]}


class MockSsoHttpClient:
    def __init__(self, *, jwks: dict | None = None, token_response: dict | None = None) -> None:
        self.jwks = jwks or {"keys": []}
        self.token_response = token_response or {}
        self.get_calls: list[str] = []
        self.post_calls: list[tuple[str, dict, tuple[str, str] | None]] = []

    async def get_json(self, url: str, headers=None) -> dict:
        self.get_calls.append(url)
        return self.jwks

    async def post_form(self, url: str, data: dict, auth=None, headers=None) -> dict:
        self.post_calls.append((url, data, auth))
        return self.token_response


def _oidc_token(
    key: rsa.RSAPrivateKey,
    *,
    nonce: str,
    email: str,
    issuer: str,
    client_id: str,
    sub: str | None = None,
    name: str = "SSO Learner",
    groups: list[str] | None = None,
    email_verified: bool = True,
    jti: str | None = None,
    exp_delta: int = 600,
    kid: str = "test-key",
) -> str:
    now = _now()
    claims = {
        "iss": issuer,
        "aud": client_id,
        "sub": sub or f"sub-{email}",
        "email": email,
        "email_verified": email_verified,
        "name": name,
        "groups": groups or [],
        "nonce": nonce,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=exp_delta)).timestamp()),
        "jti": jti or uuid.uuid4().hex,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def _unique_email(prefix: str = "sso") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"


def _unique_domain(prefix: str = "corp") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}.example.com"


async def _create_user(label: str) -> User:
    async with get_session_factory()() as session:
        user = User(
            id=f"usr_{uuid.uuid4().hex[:12]}",
            email=_unique_email(label),
            full_name=label.title(),
            provider="local",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def _create_workspace(owner_id: str, name: str = "SSO Workspace") -> Workspace:
    async with get_session_factory()() as session:
        ws = Workspace(id=f"ws_{uuid.uuid4().hex[:12]}", name=name, owner_id=owner_id)
        session.add(ws)
        await session.flush()
        session.add(WorkspaceMember(workspace_id=ws.id, user_id=owner_id, role="owner"))
        await session.commit()
        await session.refresh(ws)
        return ws


def _client(user_id: str | None = None) -> AsyncClient:
    cookies = {"access_token": create_access_token(user_id)} if user_id else {}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies)


async def _latest_flow(provider_id: str) -> SsoAuthFlow:
    async with get_session_factory()() as session:
        flow = await session.scalar(
            select(SsoAuthFlow)
            .where(SsoAuthFlow.provider_id == provider_id)
            .order_by(SsoAuthFlow.created_at.desc(), SsoAuthFlow.id.desc())
        )
        assert flow is not None
        return flow


async def _create_oidc_provider(
    client: AsyncClient,
    ws_id: str,
    *,
    domain: str,
    issuer: str = "https://idp.example.com",
    client_id: str = "graphmind-client",
    client_secret: str = "super-secret-client-value",
    default_role: str = "viewer",
    group_role_map: dict | None = None,
) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{ws_id}/sso/providers",
        json={
            "name": "Corp OIDC",
            "protocol": "oidc",
            "enabled": True,
            "issuer": issuer,
            "authorizationEndpoint": "https://idp.example.com/oauth2/v2/auth",
            "tokenEndpoint": "https://idp.example.com/oauth2/v2/token",
            "jwksUri": "https://idp.example.com/.well-known/jwks.json",
            "clientId": client_id,
            "clientSecret": client_secret,
            "scopes": "openid email profile",
            "allowedDomains": [domain],
            "defaultRole": default_role,
            "groupRoleMap": group_role_map or {},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_saml_provider(
    client: AsyncClient,
    ws_id: str,
    *,
    domain: str,
    certificate: str,
    entity_id: str = "https://idp.example.com/saml-metadata",
    sso_url: str = "https://idp.example.com/saml/sso",
    default_role: str = "viewer",
    group_role_map: dict | None = None,
) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{ws_id}/sso/providers",
        json={
            "name": "Corp SAML",
            "protocol": "saml",
            "enabled": True,
            "ssoUrl": sso_url,
            "entityId": entity_id,
            "certificate": certificate,
            "allowedDomains": [domain],
            "defaultRole": default_role,
            "groupRoleMap": group_role_map or {},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _saml_response(
    *,
    key: rsa.RSAPrivateKey,
    certificate: str,
    entity_id: str,
    email: str,
    request_id: str,
    callback_url: str,
    assertion_id: str,
    name: str = "SAML Learner",
    groups: list[str] | None = None,
    email_verified: bool = True,
    issuer: str | None = None,
    audience: str | None = None,
    recipient: str | None = None,
    in_response_to: str | None = None,
    status: str = "Success",
    not_on_or_after: datetime | None = None,
    mutate_after_signing=None,
) -> bytes:
    now = _now()
    future = not_on_or_after or (now + timedelta(minutes=5))
    assertion = ET.Element(
        f"{SAML}Assertion",
        {
            "ID": assertion_id,
            "Version": "2.0",
            "IssueInstant": _iso(now),
        },
    )
    ET.SubElement(assertion, f"{SAML}Issuer").text = issuer or entity_id
    subject = ET.SubElement(assertion, f"{SAML}Subject")
    ET.SubElement(subject, f"{SAML}NameID").text = f"name-{email}"
    confirmation = ET.SubElement(
        subject,
        f"{SAML}SubjectConfirmation",
        {"Method": "urn:oasis:names:tc:SAML:2.0:cm:bearer"},
    )
    ET.SubElement(
        confirmation,
        f"{SAML}SubjectConfirmationData",
        {
            "Recipient": recipient or callback_url,
            "InResponseTo": in_response_to if in_response_to is not None else request_id,
            "NotOnOrAfter": _iso(future),
        },
    )
    conditions = ET.SubElement(
        assertion,
        f"{SAML}Conditions",
        {
            "NotBefore": _iso(now - timedelta(minutes=1)),
            "NotOnOrAfter": _iso(future),
        },
    )
    audience_restriction = ET.SubElement(conditions, f"{SAML}AudienceRestriction")
    ET.SubElement(audience_restriction, f"{SAML}Audience").text = audience or callback_url
    statement = ET.SubElement(assertion, f"{SAML}AttributeStatement")

    def add_attribute(name_value: str, values: list[str]) -> None:
        attribute = ET.SubElement(
            statement, f"{SAML}Attribute", {"Name": name_value}
        )
        for value in values:
            value_el = ET.SubElement(attribute, f"{SAML}AttributeValue")
            value_el.text = value

    add_attribute("email", [email])
    add_attribute("displayName", [name])
    add_attribute("groups", groups or [])
    add_attribute("email_verified", ["true" if email_verified else "false"])

    signature = ET.SubElement(assertion, f"{DS}Signature")
    signed_info = ET.SubElement(signature, f"{DS}SignedInfo")
    ET.SubElement(
        signed_info,
        f"{DS}CanonicalizationMethod",
        {"Algorithm": "http://www.w3.org/2001/10/xml-exc-c14n#"},
    )
    ET.SubElement(
        signed_info,
        f"{DS}SignatureMethod",
        {"Algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"},
    )
    reference = ET.SubElement(
        signed_info, f"{DS}Reference", {"URI": f"#{assertion_id}"}
    )
    transforms = ET.SubElement(reference, f"{DS}Transforms")
    ET.SubElement(
        transforms,
        f"{DS}Transform",
        {"Algorithm": "http://www.w3.org/2000/09/xmldsig#enveloped-signature"},
    )
    ET.SubElement(
        reference,
        f"{DS}DigestMethod",
        {"Algorithm": "http://www.w3.org/2001/04/xmlenc#sha256"},
    )
    digest_el = ET.SubElement(reference, f"{DS}DigestValue")
    signature_value = ET.SubElement(signature, f"{DS}SignatureValue")

    digest = hashlib.sha256(
        canonicalize_xml(assertion, skip=[signature]).encode("utf-8")
    ).digest()
    digest_el.text = base64.b64encode(digest).decode("ascii")
    signed_info_bytes = canonicalize_xml(signed_info).encode("utf-8")
    signature_bytes = key.sign(signed_info_bytes, padding.PKCS1v15(), hashes.SHA256())
    signature_value.text = base64.b64encode(signature_bytes).decode("ascii")

    response = ET.Element(
        f"{SAMLP}Response",
        {
            "ID": f"_resp_{uuid.uuid4().hex}",
            "Version": "2.0",
            "IssueInstant": _iso(now),
            "Destination": callback_url,
            "InResponseTo": request_id,
        },
    )
    ET.SubElement(response, f"{SAML}Issuer").text = issuer or entity_id
    status_el = ET.SubElement(response, f"{SAMLP}Status")
    ET.SubElement(
        status_el,
        f"{SAMLP}StatusCode",
        {"Value": f"urn:oasis:names:tc:SAML:2.0:status:{status}"},
    )
    response.append(assertion)
    if mutate_after_signing is not None:
        mutate_after_signing(assertion)
    return ET.tostring(response, encoding="utf-8")


def _extract_hidden(html: str, name: str) -> str:
    match = re.search(rf'name="{name}" value="([^"]+)"', html)
    assert match is not None
    return html_module.unescape(match.group(1))


@pytest.mark.asyncio
async def test_oidc_provider_crud_discovery_and_secret_redaction(capsys) -> None:
    owner = await _create_user("provider_owner")
    editor = await _create_user("provider_editor")
    outsider = await _create_user("provider_outsider")
    ws = await _create_workspace(owner.id)
    domain = _unique_domain("oidc")
    secret = "top-secret-client-value-123"

    async with get_session_factory()() as session:
        session.add(
            WorkspaceMember(workspace_id=ws.id, user_id=editor.id, role="editor")
        )
        await session.commit()

    async with _client(owner.id) as admin_client:
        created = await _create_oidc_provider(
            admin_client,
            ws.id,
            domain=domain,
            client_secret=secret,
            default_role="contributor",
            group_role_map={"engineers": "editor"},
        )
        provider_id = created["id"]
        assert created["hasClientSecret"] is True
        assert "clientSecret" not in created
        assert secret not in json.dumps(created)
        assert created["allowedDomains"] == [domain]
        assert created["defaultRole"] == "contributor"
        assert created["groupRoleMap"] == {"engineers": "editor"}
        assert created["callbackUrl"].endswith(f"/api/v1/auth/sso/{provider_id}/callback")

        listed = await admin_client.get(f"/api/v1/workspaces/{ws.id}/sso/providers")
        assert listed.status_code == 200
        listed_payload = json.dumps(listed.json())
        assert provider_id in listed_payload
        assert secret not in listed_payload
        assert "clientSecret" not in listed_payload

        # Blank secret update preserves the stored secret; new secret replaces it.
        updated = await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/sso/providers/{provider_id}",
            json={"clientSecret": "", "name": "Corp OIDC Updated"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["hasClientSecret"] is True
        assert updated.json()["name"] == "Corp OIDC Updated"
        assert secret not in json.dumps(updated.json())
        async with get_session_factory()() as session:
            row = await session.get(SsoProvider, provider_id)
            assert row is not None and row.client_secret == secret

        # Disabling hides it from public discovery; enabling restores it.
        await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/sso/providers/{provider_id}",
            json={"enabled": False},
        )
        async with _client() as public_client:
            hidden = await public_client.get(
                "/api/v1/auth/sso/discover", params={"email": f"alice@{domain}"}
            )
            assert hidden.status_code == 200
            assert hidden.json()["provider"] is None
            assert hidden.json()["providers"] == []
        await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/sso/providers/{provider_id}",
            json={"enabled": True},
        )
        async with _client() as public_client:
            discovered = await public_client.get(
                "/api/v1/auth/sso/discover", params={"email": f"alice@{domain}"}
            )
            assert discovered.status_code == 200
            data = discovered.json()
            assert data["domain"] == domain
            assert data["provider"]["providerId"] == provider_id
            assert data["provider"]["protocol"] == "oidc"
            assert data["provider"]["startUrl"] == f"/api/v1/auth/sso/{provider_id}/start"
            unknown = await public_client.get(
                "/api/v1/auth/sso/discover", params={"email": "alice@unknown.example.org"}
            )
            assert unknown.json()["provider"] is None

        # Admin-only management: editor is 403, outsider is 404.
        async with _client(editor.id) as editor_client:
            assert (
                await editor_client.get(f"/api/v1/workspaces/{ws.id}/sso/providers")
            ).status_code == 403
            assert (
                await editor_client.post(
                    f"/api/v1/workspaces/{ws.id}/sso/providers", json={}
                )
            ).status_code in (403, 422)
        async with _client(outsider.id) as outsider_client:
            assert (
                await outsider_client.get(f"/api/v1/workspaces/{ws.id}/sso/providers")
            ).status_code == 404

        # Default role admin and group mapping admin are rejected.
        bad_default = await admin_client.post(
            f"/api/v1/workspaces/{ws.id}/sso/providers",
            json={
                "name": "Bad",
                "protocol": "saml",
                "ssoUrl": "https://idp.example.com/sso",
                "entityId": "https://idp.example.com",
                "certificate": "not-a-cert",
                "allowedDomains": [_unique_domain("bad")],
                "defaultRole": "admin",
                "clientSecret": secret,
            },
        )
        assert bad_default.status_code == 422
        assert secret not in bad_default.text
        validation_capture = capsys.readouterr()
        assert secret not in validation_capture.out
        assert secret not in validation_capture.err
        key, cert = _key_and_cert()
        bad_group = await admin_client.post(
            f"/api/v1/workspaces/{ws.id}/sso/providers",
            json={
                "name": "Bad Group",
                "protocol": "saml",
                "ssoUrl": "https://idp.example.com/sso",
                "entityId": "https://idp.example.com",
                "certificate": cert,
                "allowedDomains": [_unique_domain("bad2")],
                "defaultRole": "viewer",
                "groupRoleMap": {"admins": "admin"},
            },
        )
        assert bad_group.status_code == 422

        captured = capsys.readouterr()
        assert secret not in captured.out
        assert secret not in captured.err

        deleted = await admin_client.delete(
            f"/api/v1/workspaces/{ws.id}/sso/providers/{provider_id}"
        )
        assert deleted.status_code == 204
        gone = await admin_client.get(
            f"/api/v1/workspaces/{ws.id}/sso/providers/{provider_id}"
        )
        assert gone.status_code == 404


@pytest.mark.asyncio
async def test_oidc_flow_jit_provisioning_role_mapping_and_validation() -> None:
    owner = await _create_user("oidc_owner")
    ws = await _create_workspace(owner.id)
    domain = _unique_domain("oidcflow")
    key, cert = _key_and_cert()
    other_key, _other_cert = _key_and_cert()
    issuer = "https://idp.example.com"
    client_id = "client-abc"
    secret = "secret-abc"

    async with _client(owner.id) as admin_client:
        provider = await _create_oidc_provider(
            admin_client,
            ws.id,
            domain=domain,
            issuer=issuer,
            client_id=client_id,
            client_secret=secret,
            default_role="contributor",
            group_role_map={"engineers": "editor"},
        )
        provider_id = provider["id"]

        mock = MockSsoHttpClient(jwks=_jwks_for(key))
        app.dependency_overrides[get_sso_http_client] = lambda: mock

        # Hostile next is sanitized server-side to "/".
        start_bad = await admin_client.get(
            f"/api/v1/auth/sso/{provider_id}/start",
            params={"next": "//evil.example/steal"},
        )
        assert start_bad.status_code == 302
        location = start_bad.headers["location"]
        assert location.startswith("https://idp.example.com/oauth2/v2/auth?")
        assert "code_challenge=" in location and "code_challenge_method=S256" in location
        bad_flow = await _latest_flow(provider_id)
        assert bad_flow.return_to == "/"
        bad_nonce = bad_flow.nonce
        assert bad_nonce

        # Expired/replayed state rejected generically.
        expired_token = _oidc_token(
            key,
            nonce=bad_nonce or "",
            email=f"expired@{domain}",
            issuer=issuer,
            client_id=client_id,
        )
        mock.token_response = {"id_token": expired_token}
        async with get_session_factory()() as session:
            flow_row = await session.get(SsoAuthFlow, bad_flow.id)
            assert flow_row is not None
            flow_row.expires_at = _now() - timedelta(seconds=5)
            await session.commit()
        async with _client() as browser:
            expired = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code-expired", "state": bad_flow.state},
            )
            assert expired.status_code == 400
            assert _error_message(expired) == "SSO authentication failed."

        # Happy path: JIT user + mapped group role editor + cookie session.
        start = await admin_client.get(
            f"/api/v1/auth/sso/{provider_id}/start",
            params={"next": "/w/ws_welcome"},
        )
        assert start.status_code == 302
        flow = await _latest_flow(provider_id)
        assert flow.return_to == "/w/ws_welcome"
        assert flow.nonce

        token = _oidc_token(
            key,
            nonce=flow.nonce or "",
            email=f"alice@{domain}",
            issuer=issuer,
            client_id=client_id,
            name="Alice OIDC",
            groups=["engineers"],
        )
        mock.token_response = {"id_token": token}
        async with _client() as browser:
            callback = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "auth-code-1", "state": flow.state},
            )
            assert callback.status_code == 302, callback.text
            assert callback.headers["location"] == "/w/ws_welcome"
            assert "access_token" in browser.cookies
            assert "refresh_token" in browser.cookies
            me = await browser.get("/api/v1/auth/me")
            assert me.status_code == 200
            user_data = me.json()
            assert user_data["email"] == f"alice@{domain}"
            assert user_data["provider"] == "sso"
            new_user_id = user_data["id"]

        # Verify provider call included PKCE verifier and client auth.
        assert mock.post_calls, "token endpoint was not called"
        _url, posted, auth = mock.post_calls[-1]
        assert posted["code_verifier"] == flow.code_verifier
        assert posted["redirect_uri"] == callback_url_for(provider_id)
        assert auth == (client_id, secret)

        async with get_session_factory()() as session:
            user = await session.get(User, new_user_id)
            assert user is not None
            assert user.hashed_password is None
            membership = await session.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws.id,
                    WorkspaceMember.user_id == new_user_id,
                )
            )
            assert membership is not None and membership.role == "editor"
            identity = await session.scalar(
                select(SsoIdentity).where(
                    SsoIdentity.provider_id == provider_id,
                    SsoIdentity.user_id == new_user_id,
                )
            )
            assert identity is not None
            # Personal workspace was provisioned for the JIT user.
            personal = await session.scalar(
                select(Workspace).where(Workspace.owner_id == new_user_id)
            )
            assert personal is not None

        # State replay rejected.
        async with _client() as browser:
            replay = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "auth-code-1", "state": flow.state},
            )
            assert replay.status_code == 400
            assert _error_message(replay) == "SSO authentication failed."

        # Invalid nonce rejected.
        flow2 = await _flow_via_start(admin_client, provider_id, next_path="/")
        mock.token_response = {
            "id_token": _oidc_token(
                key,
                nonce="wrong-nonce",
                email=f"bob@{domain}",
                issuer=issuer,
                client_id=client_id,
            )
        }
        async with _client() as browser:
            bad_nonce_resp = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code", "state": flow2.state},
            )
            assert bad_nonce_resp.status_code == 400

        # Invalid signature (different key) rejected.
        flow3 = await _flow_via_start(admin_client, provider_id, next_path="/")
        mock.token_response = {
            "id_token": _oidc_token(
                other_key,
                nonce=flow3.nonce or "",
                email=f"bob@{domain}",
                issuer=issuer,
                client_id=client_id,
            )
        }
        async with _client() as browser:
            bad_sig = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code", "state": flow3.state},
            )
            assert bad_sig.status_code == 400

        # Wrong issuer / audience / unverified email / disallowed domain rejected.
        cases = [
            {
                "nonce": None,
                "email": f"user@{domain}",
                "issuer": "https://evil-issuer.example",
                "client_id": client_id,
                "email_verified": True,
            },
            {
                "nonce": None,
                "email": f"user@{domain}",
                "issuer": issuer,
                "client_id": "wrong-client",
                "email_verified": True,
            },
            {
                "nonce": None,
                "email": f"user@{domain}",
                "issuer": issuer,
                "client_id": client_id,
                "email_verified": False,
            },
            {
                "nonce": None,
                "email": "user@other-domain.example.org",
                "issuer": issuer,
                "client_id": client_id,
                "email_verified": True,
            },
        ]
        for case in cases:
            flow_case = await _flow_via_start(admin_client, provider_id, next_path="/")
            token_kwargs = dict(case)
            token_kwargs["nonce"] = flow_case.nonce or ""
            mock.token_response = {
                "id_token": _oidc_token(key, **token_kwargs)
            }
            async with _client() as browser:
                rejected = await browser.get(
                    f"/api/v1/auth/sso/{provider_id}/callback",
                    params={"code": "code", "state": flow_case.state},
                )
                assert rejected.status_code == 400, case

        # Open redirect next is ignored on startup and callback.
        start_redirect = await admin_client.get(
            f"/api/v1/auth/sso/{provider_id}/start",
            params={"next": "https://evil.example/steal"},
        )
        assert start_redirect.status_code == 302
        flow_redirect = await _latest_flow(provider_id)
        assert flow_redirect.return_to == "/"
        mock.token_response = {
            "id_token": _oidc_token(
                key,
                nonce=flow_redirect.nonce or "",
                email=f"carol@{domain}",
                issuer=issuer,
                client_id=client_id,
            )
        }
        async with _client() as browser:
            cb = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code", "state": flow_redirect.state},
            )
            assert cb.status_code == 302
            assert cb.headers["location"] == "/"

        # Authorization endpoint error is generic.
        flow_err = await _flow_via_start(admin_client, provider_id, next_path="/")
        async with _client() as browser:
            err = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"error": "access_denied", "state": flow_err.state},
            )
            assert err.status_code == 400
            assert _error_message(err) == "SSO authentication failed."


async def _flow_via_start(admin_client: AsyncClient, provider_id: str, *, next_path: str) -> SsoAuthFlow:
    start = await admin_client.get(
        f"/api/v1/auth/sso/{provider_id}/start",
        params={"next": next_path},
    )
    assert start.status_code == 302
    return await _latest_flow(provider_id)


@pytest.mark.asyncio
async def test_oidc_links_existing_user_preserves_roles_and_blocks_jti_replay() -> None:
    owner = await _create_user("link_owner")
    existing = await _create_user("existing_sso_user")
    ws = await _create_workspace(owner.id)
    domain = _unique_domain("oidclink")
    key, _cert = _key_and_cert()
    issuer = "https://idp.example.com"
    client_id = "client-link"

    # Existing user already has a manual viewer membership in the provider workspace.
    async with get_session_factory()() as session:
        session.add(
            WorkspaceMember(workspace_id=ws.id, user_id=existing.id, role="viewer")
        )
        await session.commit()
    existing_email = existing.email
    # Rewrite the email to the corporate allowed domain for the link flow.
    corporate_email = f"existing@{domain}"
    async with get_session_factory()() as session:
        user_row = await session.get(User, existing.id)
        assert user_row is not None
        user_row.email = corporate_email
        await session.commit()

    async with _client(owner.id) as admin_client:
        provider = await _create_oidc_provider(
            admin_client,
            ws.id,
            domain=domain,
            issuer=issuer,
            client_id=client_id,
            default_role="contributor",
            group_role_map={"engineers": "editor"},
        )
        provider_id = provider["id"]
        mock = MockSsoHttpClient(jwks=_jwks_for(key))
        app.dependency_overrides[get_sso_http_client] = lambda: mock

        flow = await _flow_via_start(admin_client, provider_id, next_path="/w/existing")
        token = _oidc_token(
            key,
            nonce=flow.nonce or "",
            email=corporate_email,
            issuer=issuer,
            client_id=client_id,
            sub="corp-subject-1",
            groups=["engineers"],
            jti="replayed-jti",
        )
        mock.token_response = {"id_token": token}
        async with _client() as browser:
            callback = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code-1", "state": flow.state},
            )
            assert callback.status_code == 302, callback.text
            me = await browser.get("/api/v1/auth/me")
            assert me.status_code == 200
            assert me.json()["id"] == existing.id

        async with get_session_factory()() as session:
            membership = await session.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws.id,
                    WorkspaceMember.user_id == existing.id,
                )
            )
            # Manual viewer role is preserved, not overwritten by group mapping editor.
            assert membership is not None and membership.role == "viewer"
            identity = await session.scalar(
                select(SsoIdentity).where(
                    SsoIdentity.provider_id == provider_id,
                    SsoIdentity.subject == "corp-subject-1",
                )
            )
            assert identity is not None and identity.user_id == existing.id

        # Same JWT jti in a new flow is rejected as replay.
        flow2 = await _flow_via_start(admin_client, provider_id, next_path="/")
        token2 = _oidc_token(
            key,
            nonce=flow2.nonce or "",
            email=corporate_email,
            issuer=issuer,
            client_id=client_id,
            sub="corp-subject-1",
            jti="replayed-jti",
        )
        mock.token_response = {"id_token": token2}
        async with _client() as browser:
            replay = await browser.get(
                f"/api/v1/auth/sso/{provider_id}/callback",
                params={"code": "code-2", "state": flow2.state},
            )
            assert replay.status_code == 400
            assert _error_message(replay) == "SSO authentication failed."
    assert existing_email


@pytest.mark.asyncio
async def test_saml_flow_jit_provisioning_and_signature_validation() -> None:
    owner = await _create_user("saml_owner")
    ws = await _create_workspace(owner.id)
    domain = _unique_domain("saml")
    key, cert = _key_and_cert()
    other_key, _other_cert = _key_and_cert()
    entity_id = "https://idp.example.com/saml-metadata"
    sso_url = "https://idp.example.com/saml/sso"

    async with _client(owner.id) as admin_client:
        provider = await _create_saml_provider(
            admin_client,
            ws.id,
            domain=domain,
            certificate=cert,
            entity_id=entity_id,
            sso_url=sso_url,
            default_role="viewer",
            group_role_map={"admins": "editor"},
        )
        provider_id = provider["id"]

        start = await admin_client.get(
            f"/api/v1/auth/sso/{provider_id}/start",
            params={"next": "/w/saml-home"},
        )
        assert start.status_code == 200
        assert start.headers["content-type"].startswith("text/html")
        assert f'action="{sso_url}"' in start.text
        assert 'method="post"' in start.text
        saml_request_b64 = _extract_hidden(start.text, "SAMLRequest")
        relay_state = _extract_hidden(start.text, "RelayState")
        authn_xml = base64.b64decode(saml_request_b64).decode("utf-8")
        assert "AuthnRequest" in authn_xml
        flow = await _latest_flow(provider_id)
        assert flow.request_id and f'ID="{flow.request_id}"' in authn_xml
        assert flow.return_to == "/w/saml-home"
        callback_url = callback_url_for(provider_id)
        assertion_id = f"_assertion_{uuid.uuid4().hex}"
        response_xml = _saml_response(
            key=key,
            certificate=cert,
            entity_id=entity_id,
            email=f"samluser@{domain}",
            request_id=flow.request_id or "",
            callback_url=callback_url,
            assertion_id=assertion_id,
            groups=["admins"],
            name="Saml User",
        )
        saml_response_b64 = base64.b64encode(response_xml).decode("ascii")
        async with _client() as browser:
            callback = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={"SAMLResponse": saml_response_b64, "RelayState": relay_state},
            )
            assert callback.status_code == 302, callback.text
            assert callback.headers["location"] == "/w/saml-home"
            assert "access_token" in browser.cookies
            me = await browser.get("/api/v1/auth/me")
            assert me.status_code == 200
            user_id = me.json()["id"]
            assert me.json()["email"] == f"samluser@{domain}"

        async with get_session_factory()() as session:
            membership = await session.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws.id,
                    WorkspaceMember.user_id == user_id,
                )
            )
            assert membership is not None and membership.role == "editor"
            identity = await session.scalar(
                select(SsoIdentity).where(
                    SsoIdentity.provider_id == provider_id,
                    SsoIdentity.subject == f"name-samluser@{domain}",
                )
            )
            assert identity is not None

        # Replay of the same RelayState/assertion is rejected.
        async with _client() as browser:
            replay = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={"SAMLResponse": saml_response_b64, "RelayState": relay_state},
            )
            assert replay.status_code == 400
            assert _error_message(replay) == "SSO authentication failed."

        # Tampered assertion after signing fails signature/digest validation.
        flow_tamper = await _start_saml(admin_client, provider_id)
        tampered = _saml_response(
            key=key,
            certificate=cert,
            entity_id=entity_id,
            email=f"tampered@{domain}",
            request_id=flow_tamper.request_id or "",
            callback_url=callback_url,
            assertion_id=f"_assertion_{uuid.uuid4().hex}",
            mutate_after_signing=lambda assertion: setattr(
                assertion.find(f".//{SAML}AttributeValue"), "text", "attacker@evil.example"
            ),
        )
        async with _client() as browser:
            rejected = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(tampered).decode("ascii"),
                    "RelayState": flow_tamper.state,
                },
            )
            assert rejected.status_code == 400

        # Untrusted certificate signature fails.
        flow_bad_key = await _start_saml(admin_client, provider_id)
        wrong_sig = _saml_response(
            key=other_key,
            certificate=cert,
            entity_id=entity_id,
            email=f"badkey@{domain}",
            request_id=flow_bad_key.request_id or "",
            callback_url=callback_url,
            assertion_id=f"_assertion_{uuid.uuid4().hex}",
        )
        async with _client() as browser:
            rejected = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(wrong_sig).decode("ascii"),
                    "RelayState": flow_bad_key.state,
                },
            )
            assert rejected.status_code == 400

        # Wrong audience, recipient, InResponseTo, expired conditions, status failure rejected.
        bad_cases = [
            {"audience": "https://other-sp.example"},
            {"recipient": "https://evil.example/callback"},
            {"in_response_to": "_wrong_request_id"},
            {"status": "Responder"},
            {"not_on_or_after": _now() - timedelta(minutes=5)},
        ]
        for overrides in bad_cases:
            flow_case = await _start_saml(admin_client, provider_id)
            kwargs = {
                "key": key,
                "certificate": cert,
                "entity_id": entity_id,
                "email": f"badcase@{domain}",
                "request_id": flow_case.request_id or "",
                "callback_url": callback_url,
                "assertion_id": f"_assertion_{uuid.uuid4().hex}",
            }
            kwargs.update(overrides)
            xml = _saml_response(**kwargs)
            async with _client() as browser:
                rejected = await browser.post(
                    f"/api/v1/auth/sso/{provider_id}/callback",
                    data={
                        "SAMLResponse": base64.b64encode(xml).decode("ascii"),
                        "RelayState": flow_case.state,
                    },
                )
                assert rejected.status_code == 400, overrides

        # Unsafe XML with DTD/entity is rejected before parsing.
        flow_dtd = await _start_saml(admin_client, provider_id)
        dtd_xml = b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><samlp:Response/>'
        async with _client() as browser:
            rejected = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(dtd_xml).decode("ascii"),
                    "RelayState": flow_dtd.state,
                },
            )
            assert rejected.status_code == 400

        # Assertion ID replay with a fresh state is rejected.
        flow_replay = await _start_saml(admin_client, provider_id)
        replay_assertion_id = f"_assertion_{uuid.uuid4().hex}"
        first_replay = _saml_response(
            key=key,
            certificate=cert,
            entity_id=entity_id,
            email=f"replay1@{domain}",
            request_id=flow_replay.request_id or "",
            callback_url=callback_url,
            assertion_id=replay_assertion_id,
        )
        async with _client() as browser:
            first = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(first_replay).decode("ascii"),
                    "RelayState": flow_replay.state,
                },
            )
            assert first.status_code == 302, first.text
        flow_replay2 = await _start_saml(admin_client, provider_id)
        second_replay = _saml_response(
            key=key,
            certificate=cert,
            entity_id=entity_id,
            email=f"replay2@{domain}",
            request_id=flow_replay2.request_id or "",
            callback_url=callback_url,
            assertion_id=replay_assertion_id,
        )
        async with _client() as browser:
            second = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(second_replay).decode("ascii"),
                    "RelayState": flow_replay2.state,
                },
            )
            assert second.status_code == 400

        # Disallowed domain in signed assertion rejected.
        flow_domain = await _start_saml(admin_client, provider_id)
        bad_domain = _saml_response(
            key=key,
            certificate=cert,
            entity_id=entity_id,
            email="user@not-allowed.example.org",
            request_id=flow_domain.request_id or "",
            callback_url=callback_url,
            assertion_id=f"_assertion_{uuid.uuid4().hex}",
        )
        async with _client() as browser:
            rejected = await browser.post(
                f"/api/v1/auth/sso/{provider_id}/callback",
                data={
                    "SAMLResponse": base64.b64encode(bad_domain).decode("ascii"),
                    "RelayState": flow_domain.state,
                },
            )
            assert rejected.status_code == 400


async def _start_saml(admin_client: AsyncClient, provider_id: str) -> SsoAuthFlow:
    start = await admin_client.get(
        f"/api/v1/auth/sso/{provider_id}/start", params={"next": "/"}
    )
    assert start.status_code == 200
    return await _latest_flow(provider_id)


@pytest.mark.asyncio
async def test_sso_domain_uniqueness_and_open_redirect_helpers_and_existing_auth() -> None:
    owner_a = await _create_user("domain_owner_a")
    owner_b = await _create_user("domain_owner_b")
    ws_a = await _create_workspace(owner_a.id)
    ws_b = await _create_workspace(owner_b.id)
    domain = _unique_domain("shared")
    _key, cert = _key_and_cert()

    async with _client(owner_a.id) as client_a:
        await _create_saml_provider(
            client_a, ws_a.id, domain=domain, certificate=cert
        )
        # Same domain on a second provider/workspace is rejected.
        duplicate = await client_a.post(
            f"/api/v1/workspaces/{ws_a.id}/sso/providers",
            json={
                "name": "Duplicate",
                "protocol": "saml",
                "ssoUrl": "https://idp.example.com/saml/sso",
                "entityId": "https://idp.example.com/metadata",
                "certificate": cert,
                "allowedDomains": [domain.upper()],
                "defaultRole": "viewer",
            },
        )
        assert duplicate.status_code == 409
    async with _client(owner_b.id) as client_b:
        duplicate_cross = await client_b.post(
            f"/api/v1/workspaces/{ws_b.id}/sso/providers",
            json={
                "name": "Duplicate B",
                "protocol": "saml",
                "ssoUrl": "https://idp.example.com/saml/sso",
                "entityId": "https://idp.example.com/metadata",
                "certificate": cert,
                "allowedDomains": [domain],
                "defaultRole": "viewer",
            },
        )
        assert duplicate_cross.status_code == 409

    # Redirect return path sanitizer.
    assert validate_return_path(None) == "/"
    assert validate_return_path("") == "/"
    assert validate_return_path("/w/ws_1/chat/c1?node=n1") == "/w/ws_1/chat/c1?node=n1"
    assert validate_return_path("//evil.example/path") == "/"
    assert validate_return_path("https://evil.example/path") == "/"
    assert validate_return_path("/\\evil.example") == "/"
    assert validate_return_path("/%5cevil.example") == "/"
    assert validate_return_path("/w/ok\r\nSet-Cookie: x") == "/"
    assert validate_return_path("javascript:alert(1)") == "/"
    assert validate_return_path("http://localhost:3300/w/same-origin") == "/w/same-origin"
    assert validate_return_path("http://localhost:3300//evil") == "/"

    # Existing email/password auth keeps working alongside SSO routes.
    email = _unique_email("legacy_auth")
    async with _client() as browser:
        registered = await browser.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPass123!", "fullName": "Legacy User"},
        )
        assert registered.status_code == 201
        browser.cookies.clear()
        logged_in = await browser.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPass123!"},
        )
        assert logged_in.status_code == 200
