# Domain layer

This directory contains 18 explicit designed types, one type per source file.

- `artifact.py`: abstract Artifact base with identity, descriptive fields and versions.
- `requirement_artifact.py`, `model_artifact.py`, `code_artifact.py`, `test_artifact.py`, `hardware_artifact.py`, `document_artifact.py`: specialized Artifact classes and their metadata.
- `generic_artifact.py`: generic categories defined by the accepted design.
- `artifact_factory.py`: category-to-object construction.
- `stakeholder.py`, `version.py`: stakeholder and version entities.
- `traceability_link.py`, `trace_evidence.py`, `traceability_rule.py`: link state, evidence editing and link-rule validation.
- `structured_timestamp.py`: Gregorian component validation and clock conversion.
- `artifact_type.py`, `trace_link_kind.py`, `trace_status.py`: true Enum definitions with fixed members.
- `__init__.py`: exports only.

Subclass-specific methods are declared in their class; inherited Artifact methods remain at the base class. There are no UI or HTTP handlers in this layer.
