# Collaborative AI Agent for Software Development

**Wenzhou-Kean University · CIS Capstone · Group 2 · Modeling and Design**

**Yiwen Zhang 1195186 · Xiaoqian Zhang 1365436 · Zibo Qiao 1364003**

This capstone explores how AI agents can support successive stages of software development by handing off structured, reviewable work. Group 2 focused on the **Design Agent** and used a **Traceability Management System** as its case study. The Design Agent turns functional requirements and software models into a specification that reviewers can inspect and a Coding Agent can use. The traceability application represents requirements, models, code, and tests as artifacts and records the relationships and evidence that connect them.

## Why traceability matters

When a requirement changes, a team needs to know which design elements, source files, and tests depend on it. A relationship such as “this test verifies this requirement” is easier to review when the team can inspect the linked artifacts, check the relationship against a rule, and see who recorded its rationale. The project applies the same idea to the development workflow itself by retaining the connection from a requirement to the design decisions, service operations, and test obligations that follow from it.

## From requirements to an implementation handoff

```mermaid
flowchart LR
    A["Source documents"] --> B["Requirements Agent"]
    B --> C["Reviewed functional requirements"]
    C --> E["Design Agent"]
    D["Class, use case, and ER models"] --> E
    E --> F["Design specification"]
    F --> G["Automated checks and human review"]
    G -->|Corrections| E
    G -->|Reviewed handoff| H["Coding stage"]
```

The upstream workflow audits the structure of the instructor’s DOCX and prepares requirement candidates for review. The Design Agent uses the scoped functional requirements together with class, use case, and entity–relationship models. Structured model data supplies the details consumed by the agent. Diagram views support human inspection. [Requirements and modeling workflow](traceability-crewai/README.md)

The design is handed off in a structured format for downstream tools and a readable report for reviewers. Automated checks inspect contract consistency and requirement mappings. Human review resolves questions about what the source actually requires, such as whether a field is required, what values it may contain, or how the service should handle invalid input. The project records model-generated material, deterministic outputs, and author corrections so reviewers can trace the origin of a decision. [Design Agent guide](traceability-crewai/DESIGN_AGENT.md)

The final DW-04 report contains five design deliverables.

| Deliverable | What it specifies |
| --- | --- |
| Component architecture | Presentation, application, domain, and persistence responsibilities, with typed requests, responses, and error conditions. |
| Data dictionary | Field types, formats, required and nullable values, subtype-specific fields, and mappings from service messages to database columns. |
| Detailed use cases | Inputs, outputs, normal flows, alternate and error flows, and the rules applied at each step. |
| Database design | Tables, primary and foreign keys, relationship tables, constraints, and executable SQLite DDL for isolated design verification. |
| User interface design | Seven wireframes covering eight use cases. Artifact creation and categorization share a screen with fields that depend on the selected category. |

## How the traceability application is designed

| Concept | Role in the system |
| --- | --- |
| **Artifact** | A typed item such as a requirement, architecture model, source file, or test case. It has a stable identity and can carry category-specific metadata, such as a code language or test type. |
| **Version** | An artifact revision with creator and timestamp information and an optional change comment. |
| **Traceability link** | A directed relationship with a source artifact, a target artifact, a kind such as `IMPLEMENTS` or `VERIFIES`, and a status such as `PROPOSED`, `VALID`, or `BROKEN`. |
| **Traceability rule** | Defines which link kinds and artifact types are allowed when a link is validated. |
| **Trace evidence** | Records the rationale or notes for a link together with creator and timestamp information. |
| **Stakeholder** | Represents a project participant who can be associated with requirements or credited for recording evidence and creating versions. |

The **presentation design** specifies what users enter and how results or errors are shown. The **application service** coordinates input checks, domain logic, and storage transactions. The **domain layer** contains typed artifacts, links, rules, and evidence. The **persistence layer** maps those records to a relational schema through a SQL Server repository adapter. For example, when the application creates an artifact, it stores the artifact, applicable subtype data, and its initial version in a single transaction. [Application service](deliverable/traceability_app/application_service.py) · [Domain classes](deliverable/traceability_app/domain/) · [Storage adapter](deliverable/traceability_app/storage.py) · [Schema contract](deliverable/traceability_app/schema_contract.json)

### Tracing a requirement to code and a test

Suppose a requirement says that artifact names must be non-empty. The team can record a source-code artifact with an `IMPLEMENTS` link to that requirement and a test artifact with a `VERIFIES` link to the same requirement.

1. **Create the links.** Each link receives its own ID and defaults to `PROPOSED` when the caller omits the status. Parallel links may share the same source, target, and kind while carrying distinct IDs.
2. **Validate a link.** The service loads the link and selected rule. The rule checks whether it permits the link kind and covers both artifact types. The service saves `VALID` or `BROKEN` and returns the outcome as `is_valid`. An unknown link or rule ID raises an `INVALID_REFERENCE` error.
3. **Record the evidence.** A team member can attach a rationale explaining which test checks that a blank name is rejected. The evidence belongs to the individual link and records who added it and when.

A `VALID` status records the result of the configured traceability rule. The test result comes from running the test itself. [Link validation in the application service](deliverable/traceability_app/application_service.py) · [Traceability rule](deliverable/traceability_app/domain/traceability_rule.py) · [Trace evidence](deliverable/traceability_app/domain/trace_evidence.py)

## Design baseline, implementation, and verification

- **DW-04 revision r002** specifies eight use cases covering artifact creation and categorization, link management and validation, stakeholder association, evidence recording, version management, and rule definition. Its matrix marks 31 of 33 functional requirements as designed and two as partial. The partial items concern stakeholder management (`REQ-023`) and evidence modification attribution (`REQ-040`).
- **The delivered Python package** reflects an extended coding scope with 12 use cases and 11 service operations. Artifact creation and categorization share one operation. The four added use cases cover stakeholder creation, querying, and updating, and editing an evidence record’s rationale and notes while keeping its original creator, timestamp, and link. [Application package](deliverable/traceability_app/)
- **Verification** in DW-04 covers design contracts and isolated SQLite schema behavior. The repository also includes offline tests for design contracts, application behavior, and SQL adapter interactions with test doubles. The wireframes and HTTP behavior belong to the interface specification. Live SQL Server execution of the delivered adapter and end-to-end UI and HTTP behavior require separate verification. [Design tests](traceability-crewai/tests/design/) · [Application and adapter tests](traceability-crewai/tests/coding/)

## Reading guide

| Resource | Start here for |
| --- | --- |
| [Project poster (PDF)](deliverable/Group2_Capstone_Poster_Modeling_and_Design.pdf) | A one-page overview of the problem, workflow, and contribution. |
| [Narrated presentation (MP4)](deliverable/Capstone_Modeling_and_Design_Demo.mp4) | A walkthrough of the modeling and design work. |
| [Presentation slides (PowerPoint)](deliverable/Collaborative_AI_Agent_for_Software_Development_Outline_Revised.pptx) | Diagrams and supporting material from the presentation. |
| [Capstone thesis (Word)](deliverable/Group2_Design_Agent_Thesis_Revised_20261122_v19.docx) | The research background, agent methodology, human review, and results. |
| [Final Design Work, DW-04 r002 (Word)](outputs/01a1bf76-6149-7f73-8329-1de1897e31a2/DW04_Final_Design_Package_20261112_r002/DW04_Design_Work_Revision_20261112_r002.docx) | The full design specification, including the **Validate Trace Links** use case, UI wireframes, SQL, and the requirement traceability matrix. |
| [Design Agent source](traceability-crewai/src/traceability_crew/design/) | The agent workflow, handoff contracts, validation, and output rendering. |
| [Agent environment guide](traceability-crewai/README.md) | Python and uv setup, plus the local CrewAI and Ollama workflow. |

## Explore the source locally

From the repository root, a supported Python interpreter can import the delivered application service without connecting to a database.

```bash
python -B -c "from deliverable.traceability_app import TraceabilityApplicationService; print(TraceabilityApplicationService.__name__)"
```

The agent package declares Python 3.10–3.13 and uses `uv.lock` to pin dependencies. The end-to-end agent workflow and some tests also require local inputs or generated artifacts from earlier runs. Use the setup guide to identify those inputs before reproducing a particular stage. [Python project configuration](traceability-crewai/pyproject.toml) · [Agent environment guide](traceability-crewai/README.md)
