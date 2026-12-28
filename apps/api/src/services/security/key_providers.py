"""CMEK key-provider interface and implementations (Enterprise 3.2).

A key provider wraps/unwraps per-workspace 32-byte data encryption keys
(DEKs) using a key-encryption key (KEK) that never leaves the provider:

* ``LocalKeyProvider`` uses a 32-byte master key from ``CMEK_LOCAL_MASTER_KEY``
  and AES-256-GCM wrapping.
* ``InMemoryKeyProvider`` deterministically derives KEKs from a seed for tests.
* ``AwsKmsKeyProvider`` and ``GcpCloudKmsKeyProvider`` are configuration-gated
  adapters; they fail closed with a clear error when the optional SDK or key
  configuration is unavailable. No live cloud calls run in tests.
"""

import base64
import hashlib
import importlib.util
import os
from typing import Optional, Protocol, runtime_checkable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SUPPORTED_PROVIDERS = ("local", "aws_kms", "gcp_kms")


class KeyProviderError(RuntimeError):
    """Raised when a provider is unavailable or wrapping/unwrapping fails."""


@runtime_checkable
class KeyProvider(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def wrap_dek(self, plaintext_dek: bytes, key_id: str) -> str: ...

    def unwrap_dek(self, wrapped_dek: str, key_id: str) -> bytes: ...


def _decode_master_key(raw: Optional[str]) -> tuple[Optional[bytes], Optional[str]]:
    if raw is None or not raw.strip():
        return None, "CMEK local provider requires CMEK_LOCAL_MASTER_KEY."
    value = raw.strip()
    if len(value) == 64:
        try:
            return bytes.fromhex(value), None
        except ValueError:
            pass
    padded = value + "=" * (-len(value) % 4)
    try:
        decoded = base64.b64decode(padded, altchars=b"-_", validate=True)
        if len(decoded) == 32:
            return decoded, None
    except Exception:
        pass
    return None, (
        "CMEK_LOCAL_MASTER_KEY must encode exactly 32 bytes "
        "as base64/base64url or 64-character hex."
    )


class LocalKeyProvider:
    """AES-256-GCM KEK wrapper backed by ``CMEK_LOCAL_MASTER_KEY``."""

    name = "local"

    def __init__(self, master_key: Optional[str]):
        self._key, self._config_error = _decode_master_key(master_key)

    def is_available(self) -> bool:
        return self._key is not None

    def configuration_error(self) -> Optional[str]:
        return self._config_error

    def _require_key(self) -> bytes:
        if self._key is None:
            raise KeyProviderError(
                self._config_error or "CMEK local provider is not configured."
            )
        return self._key

    def wrap_dek(self, plaintext_dek: bytes, key_id: str) -> str:
        key = self._require_key()
        if not key_id:
            raise KeyProviderError("CMEK key identifier is required for local wrapping.")
        if len(plaintext_dek) != 32:
            raise KeyProviderError("Data encryption key must be exactly 32 bytes.")
        nonce = os.urandom(12)
        aad = f"cmek-wrap:{key_id}".encode("utf-8")
        ciphertext = AESGCM(key).encrypt(nonce, plaintext_dek, aad)
        return "local:v1:" + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def unwrap_dek(self, wrapped_dek: str, key_id: str) -> bytes:
        key = self._require_key()
        if not wrapped_dek.startswith("local:v1:"):
            raise KeyProviderError("Invalid wrapped data encryption key format.")
        try:
            payload = base64.urlsafe_b64decode(wrapped_dek[len("local:v1:") :].encode("ascii"))
            nonce, ciphertext = payload[:12], payload[12:]
            if len(nonce) != 12 or len(ciphertext) < 16:
                raise ValueError("truncated payload")
            aad = f"cmek-wrap:{key_id}".encode("utf-8")
            return AESGCM(key).decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise KeyProviderError(
                "Failed to unwrap data encryption key; check the master key and key identifier."
            ) from exc
        except Exception as exc:
            raise KeyProviderError("Invalid wrapped data encryption key payload.") from exc


class InMemoryKeyProvider:
    """Deterministic in-memory provider for tests; no external dependencies."""

    name = "memory"

    def __init__(self, seed: str = "graphmind-test-kms"):
        self._seed = seed
        self._keks: dict[str, bytes] = {}

    def is_available(self) -> bool:
        return True

    def _kek_for(self, key_id: str) -> bytes:
        if key_id not in self._keks:
            digest = hashlib.sha256(f"{self._seed}:{key_id}".encode("utf-8")).digest()
            self._keks[key_id] = digest
        return self._keks[key_id]

    def wrap_dek(self, plaintext_dek: bytes, key_id: str) -> str:
        if not key_id:
            raise KeyProviderError("CMEK key identifier is required.")
        if len(plaintext_dek) != 32:
            raise KeyProviderError("Data encryption key must be exactly 32 bytes.")
        nonce = os.urandom(12)
        aad = f"cmek-wrap:{key_id}".encode("utf-8")
        ciphertext = AESGCM(self._kek_for(key_id)).encrypt(nonce, plaintext_dek, aad)
        return "memory:v1:" + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def unwrap_dek(self, wrapped_dek: str, key_id: str) -> bytes:
        if not wrapped_dek.startswith("memory:v1:"):
            raise KeyProviderError("Invalid wrapped data encryption key format.")
        try:
            payload = base64.urlsafe_b64decode(wrapped_dek[len("memory:v1:") :].encode("ascii"))
            nonce, ciphertext = payload[:12], payload[12:]
            if len(nonce) != 12 or len(ciphertext) < 16:
                raise ValueError("truncated payload")
            aad = f"cmek-wrap:{key_id}".encode("utf-8")
            return AESGCM(self._kek_for(key_id)).decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise KeyProviderError(
                "Failed to unwrap data encryption key; check the key provider and identifier."
            ) from exc
        except Exception as exc:
            raise KeyProviderError("Invalid wrapped data encryption key payload.") from exc


class AwsKmsKeyProvider:
    """AWS KMS adapter. Fails closed when boto3 or key configuration is absent."""

    name = "aws_kms"

    def __init__(self, key_id: Optional[str], region: Optional[str]):
        self._key_id = (key_id or "").strip() or None
        self._region = (region or "").strip() or None

    def is_available(self) -> bool:
        if not self._key_id or not self._region:
            return False
        return importlib.util.find_spec("boto3") is not None

    def _client_error(self) -> Optional[str]:
        if not self._key_id:
            return "AWS KMS provider requires CMEK_AWS_KMS_KEY_ID or an explicit key identifier."
        if not self._region:
            return "AWS KMS provider requires CMEK_AWS_REGION."
        if importlib.util.find_spec("boto3") is None:
            return (
                "AWS KMS provider requires the optional boto3 SDK and AWS credentials; "
                "live cloud KMS calls are not enabled in this runtime."
            )
        return None

    def _client(self) -> object:
        error = self._client_error()
        if error:
            raise KeyProviderError(error)
        try:
            import boto3
        except Exception as exc:
            raise KeyProviderError(
                "AWS KMS provider requires the optional boto3 SDK."
            ) from exc
        return boto3.client("kms", region_name=self._region)

    def wrap_dek(self, plaintext_dek: bytes, key_id: str) -> str:
        target_key = key_id or self._key_id
        if not target_key:
            raise KeyProviderError("AWS KMS key identifier is required.")
        if len(plaintext_dek) != 32:
            raise KeyProviderError("Data encryption key must be exactly 32 bytes.")
        client = self._client()
        try:
            response = client.encrypt(KeyId=target_key, Plaintext=plaintext_dek)  # type: ignore[attr-defined]
            blob = response["CiphertextBlob"]
            if isinstance(blob, str):
                return blob
            return base64.b64encode(bytes(blob)).decode("ascii")
        except KeyProviderError:
            raise
        except Exception as exc:
            raise KeyProviderError("AWS KMS failed to wrap the data encryption key.") from exc

    def unwrap_dek(self, wrapped_dek: str, key_id: str) -> bytes:
        target_key = key_id or self._key_id
        if not target_key:
            raise KeyProviderError("AWS KMS key identifier is required.")
        client = self._client()
        try:
            blob = base64.b64decode(wrapped_dek.encode("ascii"), validate=True)
            response = client.decrypt(CiphertextBlob=blob, KeyId=target_key)  # type: ignore[attr-defined]
            return bytes(response["Plaintext"])
        except KeyProviderError:
            raise
        except Exception as exc:
            raise KeyProviderError("AWS KMS failed to unwrap the data encryption key.") from exc


class GcpCloudKmsKeyProvider:
    """GCP Cloud KMS adapter. Fails closed when the optional SDK is absent."""

    name = "gcp_kms"

    def __init__(self, key_name: Optional[str]):
        self._key_name = (key_name or "").strip() or None

    def is_available(self) -> bool:
        if not self._key_name:
            return False
        try:
            return importlib.util.find_spec("google.cloud.kms") is not None
        except ModuleNotFoundError:
            return False

    def _client_error(self) -> Optional[str]:
        if not self._key_name:
            return (
                "GCP Cloud KMS provider requires CMEK_GCP_KMS_KEY_NAME or an explicit "
                "crypto key resource name."
            )
        if not self.is_available():
            return (
                "GCP Cloud KMS provider requires the optional google-cloud-kms SDK and "
                "credentials; live cloud KMS calls are not enabled in this runtime."
            )
        return None

    def _client(self) -> object:
        error = self._client_error()
        if error:
            raise KeyProviderError(error)
        try:
            from google.cloud import kms
        except Exception as exc:
            raise KeyProviderError(
                "GCP Cloud KMS provider requires the optional google-cloud-kms SDK."
            ) from exc
        return kms.KeyManagementServiceClient()

    def wrap_dek(self, plaintext_dek: bytes, key_id: str) -> str:
        target_key = key_id or self._key_name
        if not target_key:
            raise KeyProviderError("GCP Cloud KMS key name is required.")
        if len(plaintext_dek) != 32:
            raise KeyProviderError("Data encryption key must be exactly 32 bytes.")
        client = self._client()
        try:
            response = client.encrypt(request={"name": target_key, "plaintext": plaintext_dek})  # type: ignore[attr-defined]
            return base64.b64encode(bytes(response.ciphertext)).decode("ascii")
        except KeyProviderError:
            raise
        except Exception as exc:
            raise KeyProviderError("GCP Cloud KMS failed to wrap the data encryption key.") from exc

    def unwrap_dek(self, wrapped_dek: str, key_id: str) -> bytes:
        target_key = key_id or self._key_name
        if not target_key:
            raise KeyProviderError("GCP Cloud KMS key name is required.")
        client = self._client()
        try:
            ciphertext = base64.b64decode(wrapped_dek.encode("ascii"), validate=True)
            response = client.decrypt(request={"name": target_key, "ciphertext": ciphertext})  # type: ignore[attr-defined]
            return bytes(response.plaintext)
        except KeyProviderError:
            raise
        except Exception as exc:
            raise KeyProviderError("GCP Cloud KMS failed to unwrap the data encryption key.") from exc


def build_key_provider(provider_name: str, settings: object) -> KeyProvider:
    """Build the configured key provider for ``provider_name``."""
    if provider_name == "local":
        return LocalKeyProvider(getattr(settings, "CMEK_LOCAL_MASTER_KEY", None))
    if provider_name == "aws_kms":
        return AwsKmsKeyProvider(
            getattr(settings, "CMEK_AWS_KMS_KEY_ID", None),
            getattr(settings, "CMEK_AWS_REGION", None),
        )
    if provider_name == "gcp_kms":
        return GcpCloudKmsKeyProvider(getattr(settings, "CMEK_GCP_KMS_KEY_NAME", None))
    raise KeyProviderError(
        f"Unsupported CMEK key provider '{provider_name}'. "
        f"Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
    )
