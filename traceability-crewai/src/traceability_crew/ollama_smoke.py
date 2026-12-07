"""Explicit, local-only Ollama inspection and CrewAI smoke execution."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from traceability_crew.config import LocalLLMSettings
from traceability_crew.crew import create_crew


@dataclass(frozen=True, slots=True)
class OllamaStatus:
    endpoint: str
    available: bool
    service_version: str | None = None
    models: tuple[str, ...] = ()
    model_digests: tuple[tuple[str, str], ...] = ()
    selected_model: str | None = None
    selected_digest: str | None = None
    context_length: int | None = None
    error: str | None = None


def _read_json(
    url: str,
    *,
    timeout_seconds: float,
    payload: dict[str, str] | None = None,
) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET",
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        parsed = json.load(response)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected a JSON object from {url}")
    return parsed


def _configured_tag(settings: LocalLLMSettings) -> str:
    return settings.model.removeprefix("ollama/")


def _context_length(
    endpoint: str,
    model: str,
    timeout_seconds: float,
) -> int | None:
    try:
        details = _read_json(
            f"{endpoint}/api/show",
            timeout_seconds=timeout_seconds,
            payload={"model": model},
        )
    except (HTTPError, URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError):
        return None

    model_info = details.get("model_info", {})
    if not isinstance(model_info, dict):
        return None
    for key, value in model_info.items():
        if key.endswith(".context_length") and isinstance(value, int):
            return value
    return None


def inspect_ollama(
    settings: LocalLLMSettings,
    timeout_seconds: float = 2.0,
) -> OllamaStatus:
    """Inspect the configured local Ollama endpoint without invoking a model."""

    endpoint = settings.base_url.rstrip("/")
    try:
        version_payload = _read_json(
            f"{endpoint}/api/version",
            timeout_seconds=timeout_seconds,
        )
        tags_payload = _read_json(
            f"{endpoint}/api/tags",
            timeout_seconds=timeout_seconds,
        )
    except (HTTPError, URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        return OllamaStatus(
            endpoint=endpoint,
            available=False,
            error=f"{type(exc).__name__}: {exc}",
        )

    raw_models = tags_payload.get("models", [])
    records = [item for item in raw_models if isinstance(item, dict)]
    pairs = tuple(
        (str(item.get("name") or item.get("model")), str(item.get("digest") or ""))
        for item in records
        if item.get("name") or item.get("model")
    )
    names = tuple(name for name, _ in pairs)
    wanted = _configured_tag(settings)
    selected = wanted if wanted in names else next(
        (name for name in names if "deepseek" in name.lower()),
        None,
    )
    digests = dict(pairs)
    return OllamaStatus(
        endpoint=endpoint,
        available=True,
        service_version=str(version_payload.get("version") or "unknown"),
        models=names,
        model_digests=pairs,
        selected_model=selected,
        selected_digest=digests.get(selected) if selected else None,
        context_length=(
            _context_length(endpoint, selected, timeout_seconds)
            if selected
            else None
        ),
    )


def run_crewai_smoke(settings: LocalLLMSettings):
    """Run the placeholder Crew against the explicitly configured local model."""

    return create_crew(settings).kickoff()
