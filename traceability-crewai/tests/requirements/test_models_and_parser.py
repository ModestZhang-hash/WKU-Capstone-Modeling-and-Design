import json


def test_minimal_requirement_draft_only_requires_text() -> None:
    from traceability_crew.requirements.models import RequirementDraft

    draft = RequirementDraft(requirement_text="The system shall store traceability artifacts.")

    assert draft.requirement_text.startswith("The system shall")
    assert draft.source_references == []
    assert draft.evidence_classification == "UNCLASSIFIED"


def test_parser_accepts_fenced_json_and_loose_field_names() -> None:
    from traceability_crew.requirements.parser import parse_agent_output

    raw = """```json
    {"requirements": [
      {"statement": "The system shall create traceability links.",
       "source_ids": ["src_abc"], "evidence_classification": "directly_supported"},
      "The system shall identify broken links."
    ]}
    ```"""

    drafts = parse_agent_output(raw)

    assert [draft.requirement_text for draft in drafts] == [
        "The system shall create traceability links.",
        "The system shall identify broken links.",
    ]
    assert drafts[0].source_references == ["src_abc"]
    assert drafts[0].evidence_classification == "DIRECTLY_SUPPORTED"
    assert drafts[1].evidence_classification == "UNCLASSIFIED"


def test_parser_salvages_plain_requirement_bullets() -> None:
    from traceability_crew.requirements.parser import parse_agent_output

    raw = "- The system shall retain artifact versions.\n- The system shall record trace evidence."

    assert len(parse_agent_output(raw)) == 2


def test_requirement_models_allow_additional_agent_fields() -> None:
    from traceability_crew.requirements.models import RequirementDraft

    draft = RequirementDraft.model_validate(
        {"requirement_text": "The system shall store stakeholders.", "agent_category": "domain"}
    )

    assert draft.model_extra == {"agent_category": "domain"}


def test_parser_salvages_complete_requirement_fields_from_truncated_json() -> None:
    from traceability_crew.requirements.parser import parse_agent_output

    raw = '''{"requirements":[
      {"requirement_text":"The system shall retain valid links."},
      {"requirement_text":"The system shall record evidence."},
      {"requirement_text":"The system shall remain'''

    drafts = parse_agent_output(raw)

    assert [item.requirement_text for item in drafts] == [
        "The system shall retain valid links.",
        "The system shall record evidence.",
    ]
