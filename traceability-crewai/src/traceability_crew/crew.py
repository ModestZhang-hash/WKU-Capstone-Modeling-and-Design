"""Minimal CrewAI object construction for deployment verification."""

from __future__ import annotations

from crewai import Agent, Crew, LLM, Process, Task

from traceability_crew.config import LocalLLMSettings


def create_requirement_agent(
    settings: LocalLLMSettings | None = None,
) -> Agent:
    """Build the placeholder Requirement Agent without contacting the LLM."""

    selected = settings or LocalLLMSettings.from_env()
    local_llm = LLM(model=selected.model, base_url=selected.base_url)
    return Agent(
        role="Requirement Agent",
        goal="Confirm that the local CrewAI deployment can load its configuration.",
        backstory=(
            "A placeholder agent for deployment verification. Requirements "
            "generation is intentionally deferred to a later phase."
        ),
        llm=local_llm,
        allow_delegation=False,
        verbose=False,
    )


def create_smoke_task(agent: Agent) -> Task:
    """Build the placeholder task used only for deployment smoke testing."""

    return Task(
        description=(
            "Reply with a short confirmation that the local CrewAI deployment "
            "smoke test is operational."
        ),
        expected_output="A short local deployment confirmation.",
        agent=agent,
    )


def create_crew(settings: LocalLLMSettings | None = None) -> Crew:
    """Create the one-agent sequential Crew without running it."""

    agent = create_requirement_agent(settings)
    task = create_smoke_task(agent)
    return Crew(
        agents=[agent],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    )
