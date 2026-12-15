import json
import re
from typing import Any, Dict, Optional

from config import get_settings

settings = get_settings()


def resolve_api_key(provider_name: str, custom_key: Optional[str] = None) -> Optional[str]:
    if custom_key and custom_key.strip():
        return custom_key.strip()
    name = provider_name.lower().strip()
    if name in ("gemini", "google"):
        key = settings.GEMINI_API_KEY or settings.GOOGLE_API_KEY
        return str(key) if key else None
    if name == "openai":
        key = settings.OPENAI_API_KEY
        return str(key) if key else None
    if name in ("anthropic", "claude"):
        key = settings.ANTHROPIC_API_KEY
        return str(key) if key else None
    if name == "deepseek":
        key = settings.DEEPSEEK_API_KEY
        return str(key) if key else None
    if name == "ollama":
        return "ollama"
    return None


def resolve_generation_settings(request: Any) -> tuple[str, str, Optional[str], Optional[str]]:
    provider = request.provider or settings.DEFAULT_PROVIDER
    model = request.model or settings.DEFAULT_MODEL
    api_key = resolve_api_key(provider, request.api_key)
    base_url = request.base_url or (
        settings.OLLAMA_BASE_URL if provider == "ollama" else None
    )
    return provider, model, api_key, base_url


def parse_json_object(raw_text: str) -> Dict[str, Any]:
    """Extract a strict JSON object from model output, repairing common glitches."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"```$", "", cleaned).strip()

    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError("No JSON object found in model output")

    json_str = cleaned[start_idx : end_idx + 1]
    attempts = [json_str]
    repaired = re.sub(r"\}\s*\{", "}, {", json_str)
    repaired = re.sub(r",\s*([\]}])", r"\1", repaired)
    if repaired != json_str:
        attempts.append(repaired)

    last_error: Exception | None = None
    for candidate in attempts:
        try:
            parsed = json.loads(candidate, strict=False)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
        if isinstance(parsed, dict):
            return parsed
        last_error = ValueError("Model output JSON must be an object")
    raise ValueError(f"Invalid JSON in model output: {last_error}")
