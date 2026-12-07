"""CrewAI Requirement Agent backed exclusively by the configured local Ollama model."""

from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from traceability_crew.assignment3.ollama_llm import LocalOllamaLLM
from traceability_crew.config import LocalLLMSettings
from traceability_crew.requirements.input_builder import InputBatch


def create_generation_agent(settings: LocalLLMSettings | None = None) -> Agent:
    selected = settings or LocalLLMSettings.from_env()
    local_llm = LocalOllamaLLM(selected, max_tokens=16384)
    return Agent(
        role="Autonomous Software Requirements Analyst",
        goal=(
            "Analyze Instructor-provided traceability model material and independently "
            "derive useful candidate software requirements grounded in that material."
        ),
        backstory=(
            "You are evaluating what an AI requirements analyst can infer from classes, "
            "data, tables, components, and relationships. Exercise professional judgment "
            "without mechanically turning every field into a requirement."
        ),
        llm=local_llm,
        allow_delegation=False,
        verbose=False,
        max_iter=3,
    )


def build_generation_task(agent: Agent, batch: InputBatch) -> Task:
    description = f"""
Analyze the ordered source records below as one excerpt from the Instructor's Traceability model.
Generate candidate software requirements for the traceability-oriented system implied by the
material. Use your own requirements-analysis judgment. Capture important capabilities,
behaviors, data management needs, link semantics, constraints, and quality expectations that
the excerpt supports or reasonably suggests. Do not generate one requirement mechanically for
every class attribute. Stay relevant to the supplied material.

Write requirements in English. Prefer clear, atomic, testable statements using "shall" where
natural. You may make reasonable structural inferences. If an item depends on a substantial
assumption, mention it in the optional assumptions or review_note field rather than suppressing
the requirement.

Return a JSON object with a `requirements` array. Each item needs only `requirement_text`.
Every requirement MUST have `source_references` listing one or more supplied source_id
values supporting it. Optional fields are `requirement_type`, `rationale`,
`evidence_classification`, `assumptions`, `confidence`, and `review_note`. When practical,
reference the source_id values that informed an item. Do not include commentary outside the
JSON object and do not repeat requirements within the batch.

Source records for {batch.batch_id}:
{batch.prompt_compact()}
""".strip()
    return Task(
        description=description,
        expected_output="A JSON object containing an English requirements array.",
        agent=agent,
    )


def generate_batch_with_local_agent(
    batch: InputBatch,
    settings: LocalLLMSettings | None = None,
) -> str:
    agent = create_generation_agent(settings)
    task = build_generation_task(agent, batch)
    result = Crew(
        agents=[agent],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    ).kickoff()
    raw = getattr(result, "raw", None)
    return str(raw if raw is not None else result)
