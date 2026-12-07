"""CrewAI LLM adapter for the locally deployed Ollama DeepSeek model."""

from __future__ import annotations

import json
from typing import Any
from urllib.request import Request, urlopen

from crewai import BaseLLM

from traceability_crew.config import LocalLLMSettings


class LocalOllamaLLM(BaseLLM):
    """Keep CrewAI agents local and surface Ollama content/errors explicitly."""

    def __init__(self, settings: LocalLLMSettings, *, max_tokens: int = 16384, json_mode: bool = False):
        super().__init__(
            model=settings.model,
            base_url=settings.base_url,
            temperature=0.1,
            max_tokens=max_tokens,
            llm_type="ollama_native",
        )
        self.json_mode = json_mode

    def call(
        self,
        messages: str | list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        callbacks: list[Any] | None = None,
        available_functions: dict[str, Any] | None = None,
        from_task: Any = None,
        from_agent: Any = None,
        response_model: Any = None,
    ) -> str:
        if tools:
            raise ValueError("This adapter handles analysis calls; external tool calls use audited wrappers")
        if isinstance(messages, str):
            request_messages = [{"role": "user", "content": messages}]
        else:
            request_messages = [
                {
                    "role": str(message.get("role", "user")),
                    "content": str(message.get("content", "")),
                }
                for message in messages
            ]
        payload = {
            "model": self.model.removeprefix("ollama/"),
            "messages": request_messages,
            "stream": False,
            "think": False,
            "options": {"temperature": self.temperature or 0.1, "num_predict": self.max_tokens},
        }
        if self.json_mode:
            payload["format"] = "json"
        endpoint = f"{str(self.base_url).rstrip('/')}/api/chat"
        request = Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=900) as response:
            result = json.load(response)
        content = str(result.get("message", {}).get("content") or "").strip()
        if not content:
            thinking = str(result.get("message", {}).get("thinking") or "")
            raise RuntimeError(
                "Ollama returned no final answer "
                f"(thinking chars={len(thinking)}, done_reason={result.get('done_reason')})"
            )
        return content
