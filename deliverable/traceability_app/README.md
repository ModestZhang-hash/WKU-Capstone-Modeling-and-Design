# Application package responsibilities

| Module | Responsibility |
|---|---|
| `application_service.py` | TraceabilityApplicationService; 11 business operations mapped to 12 use cases |
| `common.py` | DomainError and the five-operation Repository Protocol |
| `storage.py` | Connection configuration and concrete SQL Server repository adapter |
| `schema_contract.json` | Physical schema metadata; data, not Python implementation |
| `domain/` | Artifact hierarchy, Stakeholder, Version, trace links/evidence/rules, timestamps, factory and enums |
| `__init__.py` | Package exports |

Use the [complete class/method index](../../docs/CLASS_AND_METHOD_INDEX.md) to navigate from a design class to its implementation.
