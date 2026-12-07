import pytest


def test_unreachable_ollama_returns_structured_unavailable_result() -> None:
    from traceability_crew.config import LocalLLMSettings
    from traceability_crew.ollama_smoke import inspect_ollama

    settings = LocalLLMSettings(
        base_url="http://127.0.0.1:1",
        model="ollama/deepseek-r1:8b",
    )

    result = inspect_ollama(settings, timeout_seconds=0.2)

    assert result.available is False
    assert result.endpoint == "http://127.0.0.1:1"
    assert result.models == ()
    assert result.error


def test_live_crewai_to_ollama_smoke_when_deepseek_is_available() -> None:
    from traceability_crew.config import LocalLLMSettings
    from traceability_crew.ollama_smoke import inspect_ollama, run_crewai_smoke

    settings = LocalLLMSettings.from_env()
    status = inspect_ollama(settings)
    if not status.available:
        pytest.skip("Ollama service is unavailable")
    if status.selected_model is None:
        pytest.skip("No compatible local DeepSeek model is installed")

    result = run_crewai_smoke(settings.with_model(status.selected_model))

    assert str(result).strip()
