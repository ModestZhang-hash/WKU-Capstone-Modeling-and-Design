"""Environment-backed settings for the local Ollama model."""

from __future__ import annotations

from dataclasses import dataclass
import os

from dotenv import load_dotenv


DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "ollama/deepseek-r1:8b"


def _ollama_model_name(model: str) -> str:
    model = model.strip()
    return model if model.startswith("ollama/") else f"ollama/{model}"


@dataclass(frozen=True, slots=True)
class LocalLLMSettings:
    """Configuration that always targets an Ollama model."""

    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_url", self.base_url.rstrip("/"))
        object.__setattr__(self, "model", _ollama_model_name(self.model))

    @classmethod
    def from_env(cls) -> "LocalLLMSettings":
        load_dotenv()
        return cls(
            base_url=os.getenv("LOCAL_LLM_BASE_URL", DEFAULT_BASE_URL),
            model=os.getenv("LOCAL_LLM_MODEL", DEFAULT_MODEL),
        )

    def with_model(self, model: str) -> "LocalLLMSettings":
        return type(self)(base_url=self.base_url, model=model)
