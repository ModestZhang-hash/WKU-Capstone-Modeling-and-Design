"""Local Modeling AI Agent interpretation of use cases from the full handoff."""

from __future__ import annotations

import json
from pathlib import Path

from crewai import Agent, Crew, Process, Task
from pydantic import BaseModel, Field

from traceability_crew.assignment3.ollama_llm import LocalOllamaLLM
from traceability_crew.assignment3.schema_agent import _parse_json
from traceability_crew.config import LocalLLMSettings


class Actor(BaseModel):
    name: str
    evidence: str = "inferred"


class UseCase(BaseModel):
    name: str
    actors: list[str]
    requirement_ids: list[str] = Field(default_factory=list)
    evidence: str = "inferred"


class UseCaseOutput(BaseModel):
    system_name: str
    actors: list[Actor]
    use_cases: list[UseCase]
    modelling_notes: list[str] = Field(default_factory=list)


def create_modeling_agent(settings: LocalLLMSettings | None = None) -> Agent:
    selected = settings or LocalLLMSettings.from_env()
    return Agent(
        role="Modeling AI Agent",
        goal=(
            "Transform the complete Requirement AI Agent handoff into UML use cases, "
            "class and database model files, then invoke external modelling tools."
        ),
        backstory=(
            "You model a traceability management system. Ground model elements in "
            "received requirements, classes, and tables; mark inferred user actions."
        ),
        llm=LocalOllamaLLM(selected, max_tokens=16384, json_mode=True),
        allow_delegation=False,
        max_iter=2,
        verbose=False,
    )


def run_use_case_generation(message: dict, output_dir: str | Path) -> UseCaseOutput:
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "raw_use_case_agent.txt"
    if raw_path.is_file():
        raw = raw_path.read_text(encoding="utf-8")
    else:
        requirements = [
            {"id": item["requirement_id"], "text": item["requirement_text"]}
            for item in message["requirements"]
        ]
        classes = [
            {
                "name": item["name"],
                "operations": [operation["name"] for operation in item.get("operations", [])],
            }
            for item in message["classes"]
        ]
        tables = [
            {"name": item["name"]}
            for item in message["tables"]
        ]
        source = json.dumps(
            {"requirements": requirements, "classes": classes, "tables": tables},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        agent = create_modeling_agent()
        task = Task(
            description=(
                "You have received the complete Requirements, Classes, and Tables message "
                "from the Requirement AI Agent through the automated channel. Derive a "
                "USE CASE model for the system described. Use actors representing external "
                "human roles; do not turn classes or tables directly into actors or use cases. "
                "Choose concrete user goals supported by the requirements. List source "
                "requirement IDs for each use case. Mark a use case or actor as `inferred` "
                "where user interaction is not explicit. Return only JSON shaped as: "
                "{\"system_name\":\"...\",\"actors\":[{\"name\":\"...\",\"evidence\":\"direct|inferred\"}],"
                "\"use_cases\":[{\"name\":\"...\",\"actors\":[\"...\"],"
                "\"requirement_ids\":[\"REQ-001\"],\"evidence\":\"direct|inferred\"}],"
                "\"modelling_notes\":[\"...\"]}. "
                "Keep 5-12 meaningful use cases, consolidate duplicates, and do not invent "
                "capabilities absent from the handoff. Requirements are AI candidates: "
                "where a requirement contradicts the class or table model, do not use it "
                "to justify a use case; explain the discrepancy in modelling_notes.\n\n"
                + source
            ),
            expected_output="A JSON use case model grounded in the handoff.",
            agent=agent,
        )
        result = Crew(agents=[agent], tasks=[task], process=Process.sequential).kickoff()
        raw = str(getattr(result, "raw", None) or result)
        raw_path.write_text(raw, encoding="utf-8")
    output_model = UseCaseOutput.model_validate(_parse_json(raw))
    (output / "use_cases_agent_unreviewed.json").write_text(
        output_model.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    corrections: list[dict[str, object]] = []
    table_by_name = {table["name"]: table for table in message["tables"]}
    link_columns = {column["name"] for column in table_by_name["traceability_link"]["columns"]}
    mismatch_ids: list[str] = []
    for requirement in message["requirements"]:
        text = requirement["requirement_text"].lower()
        if (
            "traceability links to traceability rules" in text
            and "rule_id" not in link_columns
        ) or (
            "parent-child hierarchy for traceability links" in text
            and not any("parent" in name for name in link_columns)
        ):
            mismatch_ids.append(requirement["requirement_id"])
    if mismatch_ids:
        for use_case in output_model.use_cases:
            use_case.requirement_ids = [
                requirement_id for requirement_id in use_case.requirement_ids
                if requirement_id not in mismatch_ids
            ]
        output_model.modelling_notes = [
            note for note in output_model.modelling_notes
            if "no contradictions" not in note.lower()
        ]
        output_model.modelling_notes.append(
            f"Candidate requirements {', '.join(mismatch_ids)} contradict the source table relationships and were excluded as use-case evidence."
        )
        corrections.append({"action": "excluded_source_mismatches", "requirement_ids": mismatch_ids})
    # The instructor model names no external human role. Its data definitions
    # support these goals, but an interactive System User remains an inference.
    for actor in output_model.actors:
        if actor.evidence != "inferred":
            corrections.append({"element": actor.name, "field": "evidence", "from": actor.evidence, "to": "inferred"})
            actor.evidence = "inferred"
    for use_case in output_model.use_cases:
        if use_case.evidence != "inferred":
            corrections.append({"element": use_case.name, "field": "evidence", "from": use_case.evidence, "to": "inferred"})
            use_case.evidence = "inferred"
    metadata_goals = {
        "Set Artifact Priority", "Set Modeling Tool", "Set Code Language",
        "Set Test Type", "Set Hardware Part Number",
    }
    selected = [use_case for use_case in output_model.use_cases if use_case.name in metadata_goals]
    if len(selected) >= 3:
        combined = UseCase(
            name="Configure Artifact Metadata",
            actors=list(dict.fromkeys(actor for use_case in selected for actor in use_case.actors)),
            requirement_ids=list(dict.fromkeys(req for use_case in selected for req in use_case.requirement_ids)),
            evidence="inferred",
        )
        first = min(output_model.use_cases.index(use_case) for use_case in selected)
        output_model.use_cases = [use_case for use_case in output_model.use_cases if use_case not in selected]
        output_model.use_cases.insert(first, combined)
        corrections.append({"element": combined.name, "action": "consolidated_attribute_setters", "from": sorted(use_case.name for use_case in selected)})
    has_creation_guidance = bool(message.get("supplemental_guidance")) and any(
        item.get("name") == "ArtifactFactory" and any(
            operation.get("name") == "create" for operation in item.get("operations", [])
        ) for item in message["classes"]
    )
    if has_creation_guidance and not any(case.name == "Create Artifact" for case in output_model.use_cases):
        if not output_model.actors:
            output_model.actors.append(Actor(name="System User", evidence="inferred"))
        output_model.use_cases.insert(0, UseCase(
            name="Create Artifact",
            actors=[output_model.actors[0].name],
            requirement_ids=[],
            evidence="inferred",
        ))
        output_model.modelling_notes.append(
            "Create Artifact is inferred from separately attributed instructor guidance and ArtifactFactory.create; it is not a DOCX requirement."
        )
        corrections.append({
            "element": "Create Artifact", "action": "added_from_supplemental_guidance",
            "guidance_reference": message["supplemental_guidance"]["id"],
        })
    output_model.modelling_notes = [
        note for note in output_model.modelling_notes
        if "all use cases are marked as 'direct'" not in note.lower()
    ]
    output_model.modelling_notes.append(
        "Interaction goals and actor roles are inferred from data and requirement semantics; the instructor model does not state a user workflow."
    )
    known_actors = {actor.name for actor in output_model.actors}
    known_requirements = {item["requirement_id"] for item in message["requirements"]}
    for use_case in output_model.use_cases:
        if not set(use_case.actors).issubset(known_actors):
            raise ValueError(f"Use case has unknown actor: {use_case.name}")
        if not set(use_case.requirement_ids).issubset(known_requirements):
            raise ValueError(f"Use case has unknown requirement ID: {use_case.name}")
    (output / "use_cases.json").write_text(
        output_model.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (output / "use_case_review_corrections.json").write_text(
        json.dumps(corrections, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return output_model
