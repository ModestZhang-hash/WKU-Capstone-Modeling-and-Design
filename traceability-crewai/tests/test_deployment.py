from importlib.metadata import version

from crewai import Agent, Crew, LLM, Process, Task


CLOUD_CREDENTIALS = (
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
)


def test_crewai_approved_version_and_required_imports() -> None:
    assert version("crewai") == "1.15.21"
    assert all(item is not None for item in (Agent, Crew, LLM, Process, Task))


def test_settings_default_to_local_ollama(monkeypatch) -> None:
    monkeypatch.delenv("LOCAL_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_LLM_MODEL", raising=False)

    from traceability_crew.config import LocalLLMSettings

    settings = LocalLLMSettings.from_env()

    assert settings.base_url == "http://localhost:11434"
    assert settings.model == "ollama/deepseek-r1:8b"


def test_requirement_agent_is_constructed_without_delegation() -> None:
    from traceability_crew.crew import create_requirement_agent

    agent = create_requirement_agent()

    assert agent.role == "Requirement Agent"
    assert agent.allow_delegation is False
    assert agent.llm.provider == "ollama"
    assert agent.llm.model == "deepseek-r1:8b"
    assert agent.llm.base_url == "http://localhost:11434/v1"


def test_smoke_task_is_bound_to_requirement_agent() -> None:
    from traceability_crew.crew import create_requirement_agent, create_smoke_task

    agent = create_requirement_agent()
    task = create_smoke_task(agent)

    assert task.agent is agent
    assert "deployment" in task.description.lower()


def test_crew_uses_sequential_process() -> None:
    from traceability_crew.crew import create_crew

    crew = create_crew()

    assert crew.process is Process.sequential
    assert len(crew.agents) == 1
    assert len(crew.tasks) == 1


def test_configuration_loads_without_cloud_credentials(monkeypatch) -> None:
    for name in CLOUD_CREDENTIALS:
        monkeypatch.delenv(name, raising=False)

    from traceability_crew.crew import create_crew

    crew = create_crew()

    assert crew.agents[0].llm.provider == "ollama"
    assert crew.agents[0].llm.base_url.startswith("http://localhost:11434")
