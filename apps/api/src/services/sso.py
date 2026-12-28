"""Enterprise SSO (OIDC and SAML 2.0) configuration and authentication.

Design goals:
- Deterministic, offline-testable provider verification via an injectable HTTP client.
- Strict claim/assertion/signature/replay/redirect validation.
- Write-only OIDC client secret; secrets are never returned or logged.
- JIT provisioning never auto-assigns workspace admin.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Protocol, Tuple
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
import structlog
from config import get_settings
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from fastapi import HTTPException, status
from models.sso import (
    SsoAuthFlow,
    SsoConsumedAssertion,
    SsoDomain,
    SsoIdentity,
    SsoProvider,
)
from models.user import User, WorkspaceMember
from schemas.sso import SsoProviderCreate, SsoProviderResponse, SsoProviderUpdate
from services.rbac import normalize_role
from services.user_provisioning import provision_user_default_workspace
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()
settings = get_settings()

DOMAIN_REGEX = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
JIT_ROLES = ("viewer", "contributor", "editor")

DS_NS = "http://www.w3.org/2000/09/xmldsig#"
SAML_NS = "urn:oasis:names:tc:SAML:2.0:assertion"
SAMLP_NS = "urn:oasis:names:tc:SAML:2.0:protocol"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
XS_NS = "http://www.w3.org/2001/XMLSchema"
DS = f"{{{DS_NS}}}"
SAML = f"{{{SAML_NS}}}"
SAMLP = f"{{{SAMLP_NS}}}"
PREFIX_BY_URI = {
    SAML_NS: "saml",
    SAMLP_NS: "samlp",
    DS_NS: "ds",
    XSI_NS: "xsi",
    XS_NS: "xs",
}


class SsoConfigError(Exception):
    """Admin-actionable configuration error (safe to return to workspace admins)."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class SsoAuthError(Exception):
    """Generic authentication failure; details are intentionally not disclosed."""


class SsoHttpClient(Protocol):
    async def get_json(
        self, url: str, headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]: ...

    async def post_form(
        self,
        url: str,
        data: Dict[str, str],
        auth: Optional[Tuple[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]: ...


class DefaultSsoHttpClient:
    """Thin httpx transport with strict timeouts; replaceable in tests."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    async def get_json(
        self, url: str, headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as client:
                response = await client.get(url, headers=headers or {})
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise SsoAuthError("provider_transport_error") from exc
        if not isinstance(data, dict):
            raise SsoAuthError("provider_invalid_response")
        return data

    async def post_form(
        self,
        url: str,
        data: Dict[str, str],
        auth: Optional[Tuple[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as client:
                if auth is not None:
                    response = await client.post(
                        url,
                        data=data,
                        auth=httpx.BasicAuth(auth[0], auth[1]),
                        headers=headers or {},
                    )
                else:
                    response = await client.post(url, data=data, headers=headers or {})
                response.raise_for_status()
                payload = response.json()
        except Exception as exc:
            raise SsoAuthError("provider_transport_error") from exc
        if not isinstance(payload, dict):
            raise SsoAuthError("provider_invalid_response")
        return payload


def get_sso_http_client() -> SsoHttpClient:
    return DefaultSsoHttpClient()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def validate_return_path(value: Optional[str]) -> str:
    """Return a safe relative/same-origin post-login path; default '/'."""
    if not value:
        return "/"
    candidate = str(value).strip()
    if not candidate:
        return "/"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate):
        return "/"
    if "\\" in candidate or "%5c" in candidate.lower() or "%0d" in candidate.lower():
        return "/"
    if candidate.startswith("/"):
        if candidate.startswith("//"):
            return "/"
        return candidate
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "/"
    frontend = urlsplit(settings.FRONTEND_URL)
    if parsed.scheme == frontend.scheme and parsed.netloc == frontend.netloc:
        path = parsed.path or "/"
        if not path.startswith("/") or path.startswith("//"):
            return "/"
        return f"{path}?{parsed.query}" if parsed.query else path
    return "/"


def normalize_domains(domains: List[str]) -> List[str]:
    cleaned: List[str] = []
    for raw in domains:
        domain = str(raw).strip().lower().lstrip("@")
        if not domain or not DOMAIN_REGEX.match(domain):
            raise SsoConfigError(f"Invalid email domain: {raw}")
        if domain not in cleaned:
            cleaned.append(domain)
    if not cleaned:
        raise SsoConfigError("At least one allowed email domain is required")
    return sorted(cleaned)


def validate_http_url(value: Optional[str], field_name: str) -> str:
    candidate = (value or "").strip()
    if not candidate:
        raise SsoConfigError(f"{field_name} is required")
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise SsoConfigError(f"{field_name} must be a valid http(s) URL")
    return candidate


def load_certificate(certificate: str) -> x509.Certificate:
    raw = (certificate or "").strip()
    if not raw:
        raise SsoConfigError("SAML certificate is required")
    try:
        if "BEGIN CERTIFICATE" in raw:
            return x509.load_pem_x509_certificate(raw.encode("utf-8"))
        der = base64.b64decode(raw)
        return x509.load_der_x509_certificate(der)
    except Exception as exc:
        raise SsoConfigError("SAML certificate is not a valid X.509 certificate") from exc


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return value is True or value == 1


def _groups(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item for item in re.split(r"[,\s]+", value.strip()) if item]
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value)]


def _get_claim(data: Dict[str, Any], name: Optional[str], default: str) -> Any:
    key = name or default
    if key in data:
        return data[key]
    if "." in key:
        current: Any = data
        for part in key.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current
    return None


def _callback_base() -> str:
    return str(settings.SSO_CALLBACK_BASE_URL or settings.FRONTEND_URL).rstrip("/")


def callback_url_for(provider_id: str) -> str:
    return f"{_callback_base()}/api/v1/auth/sso/{provider_id}/callback"


def _effective_claim(config: Dict[str, Any], *keys: str, default: str) -> str:
    for key in keys:
        value = config.get(key)
        if value:
            return str(value)
    return default


def _provider_config(
    protocol: str,
    payload: Any,
    existing: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    config = dict(existing or {})
    fields = (
        "issuer",
        "authorization_endpoint",
        "token_endpoint",
        "jwks_uri",
        "client_id",
        "scopes",
        "sso_url",
        "entity_id",
        "sp_entity_id",
        "certificate",
        "email_claim",
        "name_claim",
        "groups_claim",
        "email_verified_claim",
        "default_role",
        "group_role_map",
    )
    for field in fields:
        value = getattr(payload, field, None)
        if value is not None:
            config[field] = value
    # Accept SAML-style attribute aliases and store under canonical claim keys.
    for alias, canonical in (
        ("email_attribute", "email_claim"),
        ("name_attribute", "name_claim"),
        ("groups_attribute", "groups_claim"),
    ):
        value = getattr(payload, alias, None)
        if value:
            config[canonical] = value
    default_role = str(config.get("default_role") or "viewer").lower()
    if default_role not in JIT_ROLES:
        raise SsoConfigError("Default role must be viewer, contributor, or editor")
    config["default_role"] = default_role
    mapping = config.get("group_role_map") or {}
    if not isinstance(mapping, dict):
        raise SsoConfigError("Group role map must be an object")
    sanitized_map: Dict[str, str] = {}
    for group, role in mapping.items():
        normalized = str(role).lower()
        if normalized == "admin":
            raise SsoConfigError("SSO role mapping cannot assign workspace admin")
        if normalized not in JIT_ROLES:
            raise SsoConfigError("Group role values must be viewer, contributor, or editor")
        sanitized_map[str(group)] = normalized
    config["group_role_map"] = sanitized_map
    for key in (
        "issuer",
        "authorization_endpoint",
        "token_endpoint",
        "jwks_uri",
        "client_id",
        "scopes",
        "sso_url",
        "entity_id",
        "sp_entity_id",
        "certificate",
        "email_claim",
        "name_claim",
        "groups_claim",
        "email_verified_claim",
    ):
        if isinstance(config.get(key), str):
            config[key] = config[key].strip()

    if protocol == "oidc":
        config["issuer"] = validate_http_url(config.get("issuer"), "Issuer URL")
        config["authorization_endpoint"] = validate_http_url(
            config.get("authorization_endpoint"), "Authorization endpoint"
        )
        config["token_endpoint"] = validate_http_url(
            config.get("token_endpoint"), "Token endpoint"
        )
        config["jwks_uri"] = validate_http_url(config.get("jwks_uri"), "JWKS URI")
        if not config.get("client_id"):
            raise SsoConfigError("OIDC client ID is required")
        config.setdefault("scopes", "openid email profile")
        config.setdefault("email_claim", "email")
        config.setdefault("name_claim", "name")
        config.setdefault("groups_claim", "groups")
        config.setdefault("email_verified_claim", "email_verified")
    elif protocol == "saml":
        config["sso_url"] = validate_http_url(config.get("sso_url"), "SAML SSO URL")
        if not config.get("entity_id"):
            raise SsoConfigError("SAML entity ID is required")
        if not config.get("certificate"):
            raise SsoConfigError("SAML certificate is required")
        load_certificate(str(config.get("certificate")))
        config.setdefault("email_claim", "email")
        config.setdefault("name_claim", "displayName")
        config.setdefault("groups_claim", "groups")
    else:
        raise SsoConfigError("Protocol must be oidc or saml")
    return config, None


def build_provider_response(
    provider: SsoProvider, domains: List[str]
) -> SsoProviderResponse:
    config = provider.config or {}
    email_claim = _effective_claim(
        config, "email_claim", "email_attribute", default="email"
    )
    name_claim = _effective_claim(
        config,
        "name_claim",
        "name_attribute",
        default="name" if provider.protocol == "oidc" else "displayName",
    )
    groups_claim = _effective_claim(
        config, "groups_claim", "groups_attribute", default="groups"
    )
    return SsoProviderResponse(
        id=provider.id,
        workspace_id=provider.workspace_id,
        name=provider.name,
        protocol=provider.protocol,
        enabled=bool(provider.enabled),
        issuer=config.get("issuer"),
        authorization_endpoint=config.get("authorization_endpoint"),
        token_endpoint=config.get("token_endpoint"),
        jwks_uri=config.get("jwks_uri"),
        client_id=config.get("client_id"),
        has_client_secret=bool(provider.client_secret),
        scopes=config.get("scopes"),
        sso_url=config.get("sso_url"),
        entity_id=config.get("entity_id"),
        sp_entity_id=config.get("sp_entity_id"),
        certificate=config.get("certificate"),
        email_claim=email_claim,
        name_claim=name_claim,
        groups_claim=groups_claim,
        email_verified_claim=config.get("email_verified_claim"),
        email_attribute=email_claim,
        name_attribute=name_claim,
        groups_attribute=groups_claim,
        allowed_domains=sorted(domains),
        default_role=str(config.get("default_role") or "viewer"),
        group_role_map={
            str(k): str(v) for k, v in (config.get("group_role_map") or {}).items()
        },
        callback_url=callback_url_for(provider.id),
        created_at=provider.created_at,
        updated_at=provider.updated_at,
    )


# ---------------------------------------------------------------------------
# XML canonicalization / signature verification for SAML
# ---------------------------------------------------------------------------


def _esc_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _esc_attr(value: str) -> str:
    return _esc_text(value).replace('"', "&quot;")


def canonicalize_xml(element: ET.Element, *, skip: Optional[List[ET.Element]] = None) -> str:
    """Compact deterministic canonicalization for XML-DSig fixtures and checks.

    Implements the used-namespace subset of exclusive canonicalization without
    comments. Signatures created by IdPs using a different canonicalization
    profile may be rejected; this limitation is documented in the SSO guide.
    """
    skip_ids = {id(node) for node in (skip or [])}
    used: set[str] = set()

    def collect(node: ET.Element) -> None:
        for qname in [node.tag, *node.attrib.keys()]:
            if isinstance(qname, str) and qname.startswith("{"):
                used.add(qname[1:].split("}", 1)[0])
        for child in node:
            collect(child)

    collect(element)
    prefixes = dict(PREFIX_BY_URI)
    next_index = 0
    for uri in sorted(used):
        if uri not in prefixes:
            prefixes[uri] = f"ns{next_index}"
            next_index += 1

    def qname(name: str) -> str:
        if name.startswith("{"):
            uri, local = name[1:].split("}", 1)
            return f"{prefixes.get(uri, 'nsx')}:{local}"
        return name

    def render(node: ET.Element, is_root: bool = False) -> str:
        tag = qname(node.tag)
        attrs = sorted(
            (qname(key), value) for key, value in node.attrib.items()
        )
        parts = [f"<{tag}"]
        if is_root:
            for prefix, uri in sorted(
                (prefixes[uri], uri) for uri in used
            ):
                parts.append(f' xmlns:{prefix}="{_esc_attr(uri)}"')
        for key, value in attrs:
            parts.append(f' {key}="{_esc_attr(str(value))}"')
        parts.append(">")
        if node.text:
            parts.append(_esc_text(node.text))
        for child in node:
            if id(child) in skip_ids:
                continue
            parts.append(render(child))
            if child.tail:
                parts.append(_esc_text(child.tail))
        parts.append(f"</{tag}>")
        return "".join(parts)

    return render(element, True)


def _find_descendant_with_id(root: ET.Element, identifier: str) -> Optional[ET.Element]:
    for node in root.iter():
        for attr in ("ID", "Id", "id"):
            if node.attrib.get(attr) == identifier:
                return node
    return None


def _verify_signature_element(
    target: ET.Element, signature: ET.Element, certificate: x509.Certificate
) -> bool:
    signed_info = signature.find(f"{DS}SignedInfo")
    signature_value_el = signature.find(f"{DS}SignatureValue")
    if signed_info is None or signature_value_el is None or not signature_value_el.text:
        return False
    signature_method = signed_info.find(f"{DS}SignatureMethod")
    sig_alg = signature_method.attrib.get("Algorithm", "") if signature_method is not None else ""
    references = signed_info.findall(f"{DS}Reference")
    if not references:
        return False
    signed_target = False
    for reference in references:
        uri = reference.attrib.get("URI")
        ref_target: Optional[ET.Element]
        if not uri:
            ref_target = target
        elif uri.startswith("#"):
            ref_target = _find_descendant_with_id(target, uri[1:])
        else:
            return False
        if ref_target is None:
            return False
        if ref_target is target:
            signed_target = True
        digest_method = reference.find(f"{DS}DigestMethod")
        digest_value_el = reference.find(f"{DS}DigestValue")
        if digest_method is None or digest_value_el is None or not digest_value_el.text:
            return False
        alg = digest_method.attrib.get("Algorithm", "")
        if alg.endswith("sha256"):
            hash_name = "sha256"
        elif alg.endswith("sha384"):
            hash_name = "sha384"
        elif alg.endswith("sha512"):
            hash_name = "sha512"
        elif alg.endswith("sha1"):
            hash_name = "sha1"
        else:
            return False
        canonical = canonicalize_xml(ref_target, skip=[signature]).encode("utf-8")
        computed = hashlib.new(hash_name, canonical).digest()
        try:
            expected = base64.b64decode(digest_value_el.text.strip())
        except Exception:
            return False
        if not hmac.compare_digest(computed, expected):
            return False
    if not signed_target:
        return False
    signed_info_bytes = canonicalize_xml(signed_info).encode("utf-8")
    try:
        signature_bytes = base64.b64decode(signature_value_el.text.strip())
    except Exception:
        return False
    public_key = certificate.public_key()
    try:
        if sig_alg.endswith("rsa-sha256"):
            if not isinstance(public_key, rsa.RSAPublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, padding.PKCS1v15(), hashes.SHA256())
        elif sig_alg.endswith("rsa-sha384"):
            if not isinstance(public_key, rsa.RSAPublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, padding.PKCS1v15(), hashes.SHA384())
        elif sig_alg.endswith("rsa-sha512"):
            if not isinstance(public_key, rsa.RSAPublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, padding.PKCS1v15(), hashes.SHA512())
        elif sig_alg.endswith("rsa-sha1"):
            if not isinstance(public_key, rsa.RSAPublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, padding.PKCS1v15(), hashes.SHA1())
        elif sig_alg.endswith("ecdsa-sha256"):
            if not isinstance(public_key, ec.EllipticCurvePublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, ec.ECDSA(hashes.SHA256()))
        elif sig_alg.endswith("ecdsa-sha384"):
            if not isinstance(public_key, ec.EllipticCurvePublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, ec.ECDSA(hashes.SHA384()))
        elif sig_alg.endswith("ecdsa-sha512"):
            if not isinstance(public_key, ec.EllipticCurvePublicKey):
                return False
            public_key.verify(signature_bytes, signed_info_bytes, ec.ECDSA(hashes.SHA512()))
        else:
            return False
    except Exception:
        return False
    return True


def verify_saml_signature(root: ET.Element, certificate_text: str) -> bool:
    try:
        certificate = load_certificate(certificate_text)
    except SsoConfigError:
        return False
    candidates: List[Tuple[ET.Element, ET.Element]] = []
    for sig in root.findall(f"{DS}Signature"):
        candidates.append((root, sig))
    assertions = root.findall(f".//{SAML}Assertion")
    for assertion in assertions:
        for sig in assertion.findall(f"{DS}Signature"):
            candidates.append((assertion, sig))
    if not candidates:
        return False
    # If an assertion is signed, verify that signature; otherwise a signed Response suffices.
    verified = False
    for target, sig in candidates:
        if _verify_signature_element(target, sig, certificate):
            verified = True
        else:
            return False
    return verified


def parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _xml_precheck(raw: bytes) -> None:
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise SsoAuthError("unsafe_xml")


def validate_saml_response(
    xml_bytes: bytes,
    provider_config: Dict[str, Any],
    *,
    callback_url: str,
    request_id: str,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    _xml_precheck(xml_bytes)
    if len(xml_bytes) > 2_000_000:
        raise SsoAuthError("oversized_assertion")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise SsoAuthError("invalid_xml") from exc
    if root.tag != f"{SAMLP}Response":
        raise SsoAuthError("invalid_response")
    assertions = root.findall(f".//{SAML}Assertion")
    if len(assertions) != 1:
        raise SsoAuthError("invalid_assertion_count")
    if not verify_saml_signature(root, str(provider_config.get("certificate") or "")):
        raise SsoAuthError("invalid_signature")

    current = now or utc_now()
    skew = timedelta(seconds=settings.SSO_CLOCK_SKEW_SECONDS)

    status_code = root.find(f".//{SAMLP}StatusCode")
    if status_code is None or not status_code.attrib.get("Value", "").endswith(
        "urn:oasis:names:tc:SAML:2.0:status:Success"
    ):
        raise SsoAuthError("saml_status_failure")

    destination = root.attrib.get("Destination")
    if destination and destination != callback_url:
        raise SsoAuthError("destination_mismatch")
    response_in_response_to = root.attrib.get("InResponseTo")
    if response_in_response_to is not None and response_in_response_to != request_id:
        raise SsoAuthError("in_response_to_mismatch")

    expected_issuer = str(provider_config.get("entity_id") or "")
    response_issuer = root.findtext(f"{SAML}Issuer")
    if expected_issuer and (response_issuer or "").strip() != expected_issuer:
        raise SsoAuthError("issuer_mismatch")

    assertion = assertions[0]
    assertion_id = assertion.attrib.get("ID") or assertion.attrib.get("Id")
    if not assertion_id:
        raise SsoAuthError("missing_assertion_id")

    conditions = assertion.find(f"{SAML}Conditions")
    if conditions is not None:
        not_before = parse_iso_datetime(conditions.attrib.get("NotBefore"))
        not_on_or_after = parse_iso_datetime(conditions.attrib.get("NotOnOrAfter"))
        if not_before is not None and current + skew < not_before:
            raise SsoAuthError("assertion_not_yet_valid")
        if not_on_or_after is not None and current - skew >= not_on_or_after:
            raise SsoAuthError("assertion_expired")
        audiences = [
            (aud.text or "").strip()
            for aud in conditions.findall(f".//{SAML}AudienceRestriction/{SAML}Audience")
        ]
        expected_audience = str(
            provider_config.get("sp_entity_id") or callback_url
        ).strip()
        if not audiences or expected_audience not in audiences:
            raise SsoAuthError("audience_mismatch")

    subject = assertion.find(f"{SAML}Subject")
    if subject is None:
        raise SsoAuthError("missing_subject")
    name_id_el = subject.find(f"{SAML}NameID")
    if name_id_el is None or not (name_id_el.text or "").strip():
        raise SsoAuthError("missing_name_id")
    subject_id = (name_id_el.text or "").strip()

    confirmation = subject.find(f"{SAML}SubjectConfirmation")
    confirmation_data = (
        confirmation.find(f"{SAML}SubjectConfirmationData")
        if confirmation is not None
        else None
    )
    if confirmation_data is None:
        raise SsoAuthError("missing_subject_confirmation")
    recipient = confirmation_data.attrib.get("Recipient")
    if recipient != callback_url:
        raise SsoAuthError("recipient_mismatch")
    confirmation_in_response_to = confirmation_data.attrib.get("InResponseTo")
    if confirmation_in_response_to is not None:
        if confirmation_in_response_to != request_id:
            raise SsoAuthError("in_response_to_mismatch")
    elif response_in_response_to is None:
        raise SsoAuthError("missing_in_response_to")
    confirmation_not_on_or_after = parse_iso_datetime(
        confirmation_data.attrib.get("NotOnOrAfter")
    )
    if confirmation_not_on_or_after is not None and current - skew >= confirmation_not_on_or_after:
        raise SsoAuthError("assertion_expired")
    confirmation_not_before = parse_iso_datetime(confirmation_data.attrib.get("NotBefore"))
    if confirmation_not_before is not None and current + skew < confirmation_not_before:
        raise SsoAuthError("assertion_not_yet_valid")

    attributes: Dict[str, List[str]] = {}
    for attr in assertion.findall(f".//{SAML}AttributeStatement/{SAML}Attribute"):
        attr_name = attr.attrib.get("Name")
        if not attr_name:
            continue
        values = [
            (value.text or "").strip()
            for value in attr.findall(f"{SAML}AttributeValue")
        ]
        attributes[attr_name] = values

    def find_attribute(*names: str) -> Optional[List[str]]:
        for name in names:
            if name in attributes:
                return attributes[name]
        lowered = {key.lower(): value for key, value in attributes.items()}
        for name in names:
            if name.lower() in lowered:
                return lowered[name.lower()]
        return None

    email_values = find_attribute(
        str(provider_config.get("email_claim") or ""),
        str(provider_config.get("email_attribute") or ""),
        "email",
        "mail",
    )
    if not email_values or not email_values[0]:
        raise SsoAuthError("missing_email")
    email = email_values[0].strip().lower()
    if not EMAIL_REGEX.match(email):
        raise SsoAuthError("invalid_email")
    name_values = find_attribute(
        str(provider_config.get("name_claim") or ""),
        str(provider_config.get("name_attribute") or ""),
        "displayName",
        "name",
    )
    full_name = name_values[0] if name_values and name_values[0] else None
    group_values = find_attribute(
        str(provider_config.get("groups_claim") or ""),
        str(provider_config.get("groups_attribute") or ""),
        "groups",
    ) or []
    verified_values = find_attribute(
        str(provider_config.get("email_verified_claim") or ""), "email_verified", "emailVerified"
    )
    email_verified = True
    if verified_values:
        email_verified = _truthy(verified_values[0])

    expires_at = None
    if conditions is not None:
        expires_at = parse_iso_datetime(conditions.attrib.get("NotOnOrAfter"))
    if expires_at is None:
        expires_at = confirmation_not_on_or_after

    return {
        "subject": subject_id,
        "email": email,
        "full_name": full_name,
        "groups": _groups(group_values),
        "email_verified": email_verified,
        "assertion_id": assertion_id,
        "expires_at": expires_at,
    }


def build_saml_authn_request(
    *,
    request_id: str,
    sso_url: str,
    callback_url: str,
    sp_entity_id: Optional[str] = None,
) -> str:
    issue_instant = utc_now().isoformat().replace("+00:00", "Z")
    issuer = sp_entity_id or callback_url
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<samlp:AuthnRequest xmlns:samlp="{SAMLP_NS}" xmlns:saml="{SAML_NS}" '
        f'ID="{_esc_attr(request_id)}" Version="2.0" IssueInstant="{issue_instant}" '
        f'Destination="{_esc_attr(sso_url)}" '
        f'AssertionConsumerServiceURL="{_esc_attr(callback_url)}" '
        'ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST">'
        f"<saml:Issuer>{_esc_text(issuer)}</saml:Issuer>"
        "</samlp:AuthnRequest>"
    )


class SsoService:
    def __init__(self, session: AsyncSession, http_client: Optional[SsoHttpClient] = None) -> None:
        self.session = session
        self.http = http_client or DefaultSsoHttpClient()

    # ------------------------------------------------------------------
    # Admin provider management
    # ------------------------------------------------------------------
    async def _domains_for_provider(self, provider_id: str) -> List[str]:
        rows = (
            await self.session.scalars(
                select(SsoDomain.domain)
                .where(SsoDomain.provider_id == provider_id)
                .order_by(SsoDomain.domain)
            )
        ).all()
        return list(rows)

    async def get_provider_row(self, workspace_id: str, provider_id: str) -> SsoProvider:
        provider = await self.session.scalar(
            select(SsoProvider).where(
                SsoProvider.id == provider_id,
                SsoProvider.workspace_id == workspace_id,
            )
        )
        if provider is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="SSO provider not found."
            )
        return provider

    async def provider_response(self, provider: SsoProvider) -> SsoProviderResponse:
        return build_provider_response(
            provider, await self._domains_for_provider(provider.id)
        )

    async def list_providers(self, workspace_id: str) -> List[SsoProviderResponse]:
        providers = (
            await self.session.scalars(
                select(SsoProvider)
                .where(SsoProvider.workspace_id == workspace_id)
                .order_by(SsoProvider.created_at)
            )
        ).all()
        return [await self.provider_response(provider) for provider in providers]

    async def _ensure_domains_available(
        self, domains: List[str], *, exclude_provider_id: Optional[str] = None
    ) -> None:
        stmt = select(SsoDomain).where(SsoDomain.domain.in_(domains))
        if exclude_provider_id:
            stmt = stmt.where(SsoDomain.provider_id != exclude_provider_id)
        conflicts = (await self.session.scalars(stmt)).all()
        if conflicts:
            raise SsoConfigError(
                "One or more email domains are already configured for another SSO provider.",
                status_code=status.HTTP_409_CONFLICT,
            )

    async def create_provider(
        self, workspace_id: str, payload: SsoProviderCreate
    ) -> SsoProviderResponse:
        domains = normalize_domains(payload.allowed_domains)
        await self._ensure_domains_available(domains)
        config, _ = _provider_config(payload.protocol, payload)
        provider = SsoProvider(
            workspace_id=workspace_id,
            name=payload.name.strip(),
            protocol=payload.protocol,
            enabled=payload.enabled,
            config=config,
            client_secret=(payload.client_secret or None),
        )
        if provider.protocol == "saml":
            provider.client_secret = None
        self.session.add(provider)
        await self.session.flush()
        for domain in domains:
            self.session.add(
                SsoDomain(workspace_id=workspace_id, provider_id=provider.id, domain=domain)
            )
        try:
            await self.session.flush()
        except IntegrityError:
            raise SsoConfigError(
                "One or more email domains are already configured for another SSO provider.",
                status_code=status.HTTP_409_CONFLICT,
            ) from None
        await self.session.refresh(provider)
        return await self.provider_response(provider)

    async def update_provider(
        self,
        workspace_id: str,
        provider_id: str,
        payload: SsoProviderUpdate,
    ) -> SsoProviderResponse:
        provider = await self.get_provider_row(workspace_id, provider_id)
        protocol = payload.protocol or provider.protocol
        config, _ = _provider_config(protocol, payload, existing=provider.config or {})
        domains: Optional[List[str]] = None
        if payload.allowed_domains is not None:
            domains = normalize_domains(payload.allowed_domains)
            await self._ensure_domains_available(domains, exclude_provider_id=provider.id)
        provider.protocol = protocol
        if payload.name is not None:
            provider.name = payload.name.strip()
        if payload.enabled is not None:
            provider.enabled = payload.enabled
        provider.config = config
        # Blank/missing secret preserves the stored value; write-only semantics.
        if payload.client_secret is not None and payload.client_secret.strip():
            provider.client_secret = payload.client_secret.strip()
        if protocol == "saml":
            provider.client_secret = None
        if domains is not None:
            await self.session.execute(
                delete(SsoDomain).where(SsoDomain.provider_id == provider.id)
            )
            for domain in domains:
                self.session.add(
                    SsoDomain(
                        workspace_id=workspace_id, provider_id=provider.id, domain=domain
                    )
                )
        try:
            await self.session.flush()
        except IntegrityError:
            raise SsoConfigError(
                "One or more email domains are already configured for another SSO provider.",
                status_code=status.HTTP_409_CONFLICT,
            ) from None
        await self.session.refresh(provider)
        return await self.provider_response(provider)

    async def delete_provider(self, workspace_id: str, provider_id: str) -> None:
        provider = await self.get_provider_row(workspace_id, provider_id)
        await self.session.delete(provider)
        await self.session.flush()

    async def discover(self, *, email: Optional[str] = None, domain: Optional[str] = None) -> List[Dict[str, str]]:
        target_domain = ""
        if domain:
            target_domain = domain.strip().lower().lstrip("@")
        elif email and "@" in email:
            target_domain = email.strip().lower().rsplit("@", 1)[1]
        if not target_domain:
            return []
        rows = (
            await self.session.execute(
                select(SsoProvider, SsoDomain)
                .join(SsoDomain, SsoDomain.provider_id == SsoProvider.id)
                .where(
                    SsoDomain.domain == target_domain,
                    SsoProvider.enabled.is_(True),
                )
            )
        ).all()
        results = []
        for provider, _domain in rows:
            results.append(
                {
                    "provider_id": provider.id,
                    "name": provider.name,
                    "protocol": provider.protocol,
                    "start_url": f"/api/v1/auth/sso/{provider.id}/start",
                }
            )
        return results

    # ------------------------------------------------------------------
    # SSO flow start / callback
    # ------------------------------------------------------------------
    async def start_flow(
        self, provider_id: str, return_to: Optional[str]
    ) -> Dict[str, Any]:
        provider = await self.session.get(SsoProvider, provider_id)
        if provider is None or not provider.enabled:
            raise SsoAuthError("provider_unavailable")
        safe_return = validate_return_path(return_to)
        state = secrets.token_urlsafe(32)
        expires_at = utc_now() + timedelta(seconds=settings.SSO_STATE_TTL_SECONDS)
        callback_url = callback_url_for(provider.id)
        config = provider.config or {}
        if provider.protocol == "oidc":
            nonce = secrets.token_urlsafe(32)
            code_verifier = secrets.token_urlsafe(64)
            challenge = (
                base64.urlsafe_b64encode(
                    hashlib.sha256(code_verifier.encode("ascii")).digest()
                )
                .rstrip(b"=")
                .decode("ascii")
            )
            flow = SsoAuthFlow(
                provider_id=provider.id,
                workspace_id=provider.workspace_id,
                protocol="oidc",
                state=state,
                nonce=nonce,
                code_verifier=code_verifier,
                return_to=safe_return,
                expires_at=expires_at,
            )
            self.session.add(flow)
            await self.session.flush()
            params = {
                "response_type": "code",
                "client_id": str(config.get("client_id") or ""),
                "redirect_uri": callback_url,
                "scope": str(config.get("scopes") or "openid email profile"),
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
            endpoint = str(config.get("authorization_endpoint") or "")
            separator = "&" if "?" in endpoint else "?"
            return {
                "protocol": "oidc",
                "redirect_url": f"{endpoint}{separator}{urlencode(params)}",
            }
        if provider.protocol == "saml":
            request_id = f"_{uuid.uuid4().hex}"
            flow = SsoAuthFlow(
                provider_id=provider.id,
                workspace_id=provider.workspace_id,
                protocol="saml",
                state=state,
                request_id=request_id,
                return_to=safe_return,
                expires_at=expires_at,
            )
            self.session.add(flow)
            await self.session.flush()
            xml = build_saml_authn_request(
                request_id=request_id,
                sso_url=str(config.get("sso_url") or ""),
                callback_url=callback_url,
                sp_entity_id=config.get("sp_entity_id"),
            )
            return {
                "protocol": "saml",
                "sso_url": str(config.get("sso_url") or ""),
                "saml_request": base64.b64encode(xml.encode("utf-8")).decode("ascii"),
                "relay_state": state,
            }
        raise SsoAuthError("unsupported_protocol")

    async def _consume_flow(
        self, *, state: Optional[str], protocol: str
    ) -> SsoAuthFlow:
        if not state:
            raise SsoAuthError("missing_state")
        flow = await self.session.scalar(
            select(SsoAuthFlow)
            .where(SsoAuthFlow.state == state, SsoAuthFlow.protocol == protocol)
            .with_for_update()
        )
        if flow is None or flow.consumed_at is not None:
            raise SsoAuthError("invalid_state")
        if flow.expires_at <= utc_now():
            raise SsoAuthError("expired_state")
        flow.consumed_at = utc_now()
        await self.session.flush()
        return flow

    async def _consume_assertion(
        self,
        provider_id: str,
        identifier: str,
        expires_at: Optional[datetime] = None,
    ) -> None:
        try:
            async with self.session.begin_nested():
                existing = await self.session.scalar(
                    select(SsoConsumedAssertion.id).where(
                        SsoConsumedAssertion.provider_id == provider_id,
                        SsoConsumedAssertion.identifier == identifier,
                    )
                )
                if existing is not None:
                    raise SsoAuthError("replay")
                self.session.add(
                    SsoConsumedAssertion(
                        provider_id=provider_id,
                        identifier=identifier,
                        expires_at=expires_at,
                    )
                )
                await self.session.flush()
        except IntegrityError:
            raise SsoAuthError("replay") from None

    async def _verify_oidc_token(
        self, provider: SsoProvider, id_token: str, flow: SsoAuthFlow
    ) -> Dict[str, Any]:
        config = provider.config or {}
        try:
            header = jwt.get_unverified_header(id_token)
        except Exception as exc:
            raise SsoAuthError("invalid_id_token") from exc
        alg = header.get("alg")
        allowed_algs = {
            "RS256",
            "RS384",
            "RS512",
            "PS256",
            "PS384",
            "PS512",
            "ES256",
            "ES384",
            "ES512",
        }
        if alg not in allowed_algs:
            raise SsoAuthError("invalid_algorithm")
        jwks = await self.http.get_json(str(config.get("jwks_uri") or ""))
        keys = jwks.get("keys")
        if not isinstance(keys, list) or not keys:
            raise SsoAuthError("invalid_jwks")
        kid = header.get("kid")
        candidates = [
            key for key in keys if isinstance(key, dict) and (not kid or key.get("kid") == kid)
        ]
        if not candidates:
            raise SsoAuthError("unknown_signing_key")
        claims: Optional[Dict[str, Any]] = None
        for jwk_dict in candidates:
            try:
                key = jwt.PyJWK(jwk_dict).key
                claims = jwt.decode(
                    id_token,
                    key,
                    algorithms=[str(alg)],
                    audience=str(config.get("client_id") or ""),
                    issuer=str(config.get("issuer") or ""),
                    options={"require": ["exp", "iat", "iss", "aud", "sub"]},
                    leeway=30,
                )
                break
            except Exception:
                continue
        if claims is None:
            raise SsoAuthError("invalid_id_token")
        nonce = claims.get("nonce")
        if not flow.nonce or not isinstance(nonce, str) or not hmac.compare_digest(nonce, flow.nonce):
            raise SsoAuthError("nonce_mismatch")
        aud = claims.get("aud")
        if isinstance(aud, list) and len(aud) > 1:
            if claims.get("azp") != config.get("client_id"):
                raise SsoAuthError("azp_mismatch")
        return claims

    async def complete_oidc_callback(
        self,
        *,
        provider_id: str,
        code: Optional[str],
        state: Optional[str],
        error: Optional[str] = None,
    ) -> Tuple[User, str]:
        flow = await self._consume_flow(state=state, protocol="oidc")
        if flow.provider_id != provider_id:
            raise SsoAuthError("provider_mismatch")
        if error or not code:
            raise SsoAuthError("authorization_denied")
        provider = await self.session.get(SsoProvider, flow.provider_id)
        if provider is None or not provider.enabled or provider.protocol != "oidc":
            raise SsoAuthError("provider_unavailable")
        config = provider.config or {}
        token_data: Dict[str, str] = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": callback_url_for(provider.id),
            "client_id": str(config.get("client_id") or ""),
            "code_verifier": flow.code_verifier or "",
        }
        client_secret = provider.client_secret
        auth = (
            (str(config.get("client_id") or ""), client_secret)
            if client_secret
            else None
        )
        try:
            token_response = await self.http.post_form(
                str(config.get("token_endpoint") or ""),
                token_data,
                auth=auth,
            )
        except SsoAuthError:
            raise
        except Exception as exc:
            raise SsoAuthError("token_exchange_failed") from exc
        id_token = token_response.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise SsoAuthError("missing_id_token")
        claims = await self._verify_oidc_token(provider, id_token, flow)
        email = str(
            _get_claim(claims, config.get("email_claim"), "email") or ""
        ).strip().lower()
        if not email or not EMAIL_REGEX.match(email):
            raise SsoAuthError("invalid_email")
        verified_claim = config.get("email_verified_claim") or "email_verified"
        if not _truthy(_get_claim(claims, verified_claim, "email_verified")):
            raise SsoAuthError("email_not_verified")
        full_name_value = _get_claim(claims, config.get("name_claim"), "name")
        full_name = str(full_name_value).strip() if full_name_value else None
        groups = _groups(_get_claim(claims, config.get("groups_claim"), "groups"))
        subject = str(claims.get("sub") or "").strip()
        if not subject:
            raise SsoAuthError("missing_subject")
        jti = claims.get("jti")
        if not isinstance(jti, str) or not jti:
            jti = hashlib.sha256(id_token.encode("utf-8")).hexdigest()
        exp = claims.get("exp")
        expires_at = (
            datetime.fromtimestamp(int(exp), tz=timezone.utc)
            if isinstance(exp, (int, float))
            else flow.expires_at
        )
        await self._consume_assertion(provider.id, f"oidc:{jti}", expires_at)
        user = await self._resolve_sso_user(
            provider=provider,
            subject=subject,
            email=email,
            full_name=full_name,
            groups=groups,
            email_verified=True,
        )
        return user, flow.return_to

    async def complete_saml_callback(
        self,
        *,
        provider_id: str,
        saml_response: Optional[str],
        relay_state: Optional[str],
    ) -> Tuple[User, str]:
        flow = await self._consume_flow(state=relay_state, protocol="saml")
        if flow.provider_id != provider_id:
            raise SsoAuthError("provider_mismatch")
        if not saml_response:
            raise SsoAuthError("missing_saml_response")
        provider = await self.session.get(SsoProvider, flow.provider_id)
        if provider is None or not provider.enabled or provider.protocol != "saml":
            raise SsoAuthError("provider_unavailable")
        try:
            xml_bytes = base64.b64decode(saml_response, validate=True)
        except Exception as exc:
            raise SsoAuthError("invalid_saml_encoding") from exc
        config = provider.config or {}
        parsed = validate_saml_response(
            xml_bytes,
            config,
            callback_url=callback_url_for(provider.id),
            request_id=flow.request_id or "",
        )
        if not parsed["email_verified"]:
            raise SsoAuthError("email_not_verified")
        await self._assert_domain_allowed(provider.id, parsed["email"])
        await self._consume_assertion(
            provider.id,
            f"saml:{parsed['assertion_id']}",
            parsed.get("expires_at"),
        )
        user = await self._resolve_sso_user(
            provider=provider,
            subject=parsed["subject"],
            email=parsed["email"],
            full_name=parsed["full_name"],
            groups=parsed["groups"],
            email_verified=True,
        )
        return user, flow.return_to

    async def _assert_domain_allowed(self, provider_id: str, email: str) -> None:
        domain = email.rsplit("@", 1)[1] if "@" in email else ""
        allowed = await self.session.scalar(
            select(SsoDomain.id).where(
                SsoDomain.provider_id == provider_id,
                SsoDomain.domain == domain,
            )
        )
        if allowed is None:
            raise SsoAuthError("domain_not_allowed")

    def _mapped_role(self, config: Dict[str, Any], groups: List[str]) -> str:
        mapping = config.get("group_role_map") or {}
        lower_map = {str(k).lower(): str(v).lower() for k, v in mapping.items()}
        rank = {"viewer": 0, "contributor": 1, "editor": 2}
        best: Optional[str] = None
        for group in groups:
            role = mapping.get(group) or lower_map.get(group.lower())
            if role in JIT_ROLES and (best is None or rank[role] > rank[best]):
                best = str(role)
        role = best or str(config.get("default_role") or "viewer").lower()
        normalized = normalize_role(role)
        if normalized == "admin":
            return "editor"
        if normalized not in JIT_ROLES:
            return "viewer"
        return str(normalized)

    async def _resolve_sso_user(
        self,
        *,
        provider: SsoProvider,
        subject: str,
        email: str,
        full_name: Optional[str],
        groups: List[str],
        email_verified: bool,
    ) -> User:
        if not email_verified:
            raise SsoAuthError("email_not_verified")
        await self._assert_domain_allowed(provider.id, email)
        now = utc_now()
        identity = await self.session.scalar(
            select(SsoIdentity).where(
                SsoIdentity.provider_id == provider.id,
                SsoIdentity.subject == subject,
            )
        )
        if identity is not None:
            user = await self.session.get(User, identity.user_id)
            if user is None or not user.is_active:
                raise SsoAuthError("account_unavailable")
            identity.last_login_at = now
            identity.email = email
            await self.session.flush()
            return user

        user = await self.session.scalar(select(User).where(User.email == email))
        if user is not None:
            if not user.is_active:
                raise SsoAuthError("account_unavailable")
            if full_name and not user.full_name:
                user.full_name = full_name
            user.updated_at = now
        else:
            user = User(
                email=email,
                full_name=full_name,
                provider="sso",
                hashed_password=None,
                token_version=1,
                is_active=True,
            )
            self.session.add(user)
            await self.session.flush()
            await self.session.refresh(user)
            await provision_user_default_workspace(self.session, user.id, user.full_name)
            logger.info(
                "sso_user_provisioned",
                provider_id=provider.id,
                user_id=user.id,
                protocol=provider.protocol,
            )

        try:
            async with self.session.begin_nested():
                self.session.add(
                    SsoIdentity(
                        provider_id=provider.id,
                        user_id=user.id,
                        subject=subject,
                        email=email,
                        last_login_at=now,
                    )
                )
                await self.session.flush()
        except IntegrityError:
            # Concurrent first login: reuse the identity already recorded.
            existing = await self.session.scalar(
                select(SsoIdentity).where(
                    SsoIdentity.provider_id == provider.id,
                    SsoIdentity.subject == subject,
                )
            )
            if existing is None or existing.user_id != user.id:
                raise SsoAuthError("identity_conflict") from None
        # Assign default/mapped membership only if the user has no existing role in
        # the provider workspace; existing manual roles are never overwritten.
        member = await self.session.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == provider.workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
        if member is None:
            role = self._mapped_role(provider.config or {}, groups)
            self.session.add(
                WorkspaceMember(
                    workspace_id=provider.workspace_id,
                    user_id=user.id,
                    role=role,
                )
            )
            await self.session.flush()
            logger.info(
                "sso_membership_provisioned",
                provider_id=provider.id,
                user_id=user.id,
                role=role,
            )
        return user
