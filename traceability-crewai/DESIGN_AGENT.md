# Standalone Design AI Agent

## Current owner-authorized coding-readiness revision of 19 October 2026

The current scope supersedes the v2 restriction to eight use cases and the
partial coverage of REQ-023/REQ-040. Those older inputs, outputs, raw Agent
responses and reports remain historical evidence; in particular,
`artifacts/design/20261016_instructor_v2_r006` must not be overwritten.

The project owner has confirmed all 33 existing FRs for complete Design
coverage, stakeholder creation/query/update without deletion, and evidence
editing of `rationale` and `notes` only. Evidence retains its original creator,
recorded timestamp and trace link, and adds the last modifier and modification
timestamp; no full edit history is introduced. The four added use cases are
owner-authorized Design extensions, not a new upstream Requirements Agent run.
Source models remain separately identifiable from the effective extended model.

The v3 Design entry point targets Microsoft SQL Server semantics while remaining
strictly design-only. It defines PK/FK/NULL/unique/identity/date/length behavior
and future Code Agent / independent SQL execution Agent message contracts, but
does not generate business Python or executable SQL, implement either future
Agent, connect to a database, initialize data, or run application tests. Runtime
GUI delivery is outside the confirmed scope. Eleven static screen specifications
cover the twelve use cases (artifact creation and categorization share a view).

The v3 publication includes a machine-readable handoff, detailed `DESIGN.md`,
`database_design.md`, `data_dictionary.md`, `ui_design.md`, static component /
use-case / ER / UI SVGs, `validation_report.json`, `design_acceptance.md`, and a
hash-bearing `delivery_manifest.json`. The static gate must establish all 33
FRs are designed, with consistent use cases, fields, interfaces, table designs,
test obligations and lineage. UI projections are design data, not implemented
interfaces. A local Agent's generated material and deterministic author
corrections must remain distinguishable in the run evidence.

The scope is sequenced: complete and freeze the Design revision first; after
separate authorization implement/generate code offline; later prepare SQL Server
and authorize execution; verify newly created tables are empty before separate
lookup initialization, then perform live business tests. Static Design PASS is
not an application-test or SQL Server execution result. Both runtime statuses
remain `NOT_RUN` at the end of this authorized revision.

Use a fresh v3 output directory. The designated first delivery is
`artifacts/design/20261019_coding_readiness_v3_r001`. Consult the v3 runner's
`--help` for the installed invocation; historical v2 commands below reproduce
their historical contracts only.

## Historical instructor revision of 16 October 2026 (v2)

The historical own-group revision uses `traceability_crew.design.v2_runner`.
The original runner and every historical output remain available for reproduction.
This stage does not compare or integrate other groups' reports.

The Requirements Agent's responsibility remains functional and non-functional
requirements. The revised Design entry point accepts only scoped functional
requirements, plus the class, use case and ER models. The scope manifest at
`design_specs/20261016/input_scope.json` records the Design-side classification
of the existing 33 behavior/data requirements, whose original type fields are
null. It does not claim a new upstream Requirements run or instructor approval.
The three registered images are views of the corresponding JSON semantic inputs.

The revision contract requires a field dictionary with distinct presence and NULL
policies, eight detailed use cases, component interfaces and exchanged messages,
database relationships and executable SQL, and seven shared medium-fidelity UI
wireframes with specifications. The local model refreshes architecture, use-case
contracts, shared field policies, UI specifications and an agent self-review.
Source models and retained class/table/test designs preserve their lineage;
explicit corrections implement recorded project-owner decisions. Deterministic
renderers project the validated data into SQL, diagrams and wireframes.
Author assessment prepared with Codex assistance is separate from agent self-review.
The confirmed scope retains the eight supplied use cases and records REQ-023
and REQ-040 as partially covered. Distinct server-generated link IDs may identify
the same source/target/kind relationship; no additional combination uniqueness
rule is imposed. The report retains and evaluates unaccepted Agent self-review
statements, source-derived UI supplements and differing creation error aliases.
The self-review receives every use-case flow, typed presence/NULL contracts,
physical field definitions, API storage mappings, component interfaces, complete
SQLite DDL and UI contracts through a compact projection. Repeated catalogs and
long field-format descriptions are omitted from that projection; exact format
comparisons remain a separate deterministic gate. The self-review uses a 32768
token context, while individual design tasks use 16384; native requests and
responses retain these settings and inference counts for inspection.

```powershell
& .\.venv\Scripts\python.exe -B -m traceability_crew.design.v2_runner submission/assignment3 artifacts/design/20260929_r002/design_handoff.json artifacts/design/<new-run-name>
```

Use a fresh output directory. `--resume` requires the same inputs, contract and
historical baseline. Every execution records prompt/validator/renderer hashes.
An existing response can be revalidated after a code-only change only when its
logical task prompt is byte-for-byte identical; its original generation
fingerprint remains recorded. Changed prompts receive new numbered attempts.
The primary execution dialect is SQLite in a fresh in-memory database, with
explicit source-to-dialect adaptations and approved Gregorian date constraints.
An optional MySQL rendering is a compatibility view and is not execution-tested.
No production database or implemented application is exercised by this stage.

## Historical Design contract

The Design stage consumes the existing Assignment 3 Req–Modeling deliverable. It does not run, edit, or validate the implementation of either upstream agent. Its only upstream checks establish that the supplied files can be read, their references resolve, and their bytes remain the same throughout a Design run.

## Runtime

The design work is performed by a CrewAI `Design AI Agent` using the locally installed Ollama DeepSeek model. The default is `deepseek-r1:8b` at `http://localhost:11434`; a cloud model or nonlocal endpoint is rejected. One agent performs bounded architecture, use case, class, table, and requirement test-design tasks. Deterministic code checks the returned JSON and publishes a formal handoff only when every task passes. Failed tasks receive targeted repair attempts, with raw responses preserved.

From `traceability-crewai`:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
& .\.venv\Scripts\python.exe -B -m traceability_crew.design.runner submission/assignment3 artifacts/design/<run-name>
```

Use `--resume` with the same input and output paths after an interrupted or failed run. A different upstream file hash requires a new output directory. The initial run is deliberately independent of `assignment3.full_runner`.

## Input and provenance

The required inputs are the 33 active candidate requirements JSONL, eight use cases, 17 revised classes, 19 tables, the evaluation notes, and the recorded supplemental instructor guidance in `submission/assignment3`. The input manifest records SHA-256 for each file. Stable design IDs are derived from the existing names; `REQ-...` IDs are preserved. The requirements are *active reviewed candidates*: the recorded review settled triage decisions, not individual approval of all 33 statements. The use case actor and workflows marked `inferred` remain inferred.

The normalized JSON models carry semantics. A rendered image or DOT graph is only a view and does not replace those models. An inferred Design choice must have a rationale and alternative. The Design stage does not change the upstream models to accommodate its choices. Its inferred `GenericArtifact` supports the two ArtifactType values without modeled subclasses; the six supplied subclasses and 17 source class designs remain distinguishable in the handoff.

## Outputs and release gate

`checkpoint.json` and `tasks/` contain progress and raw/parsed Agent responses. A successful run adds:

- `design_handoff.json`: machine-readable architecture, detailed use case and API/UI contracts, class method designs, table integrity/access designs, one design rule and test obligation per requirement, traceability, original model snapshots, and source hashes.
- `DESIGN.md`: human-readable summary of the same handoff.
- `architecture.dot`: a component graph view generated from the validated architecture JSON.
- `validation_report.json`: coverage and structural gate result.

Failure produces `failure_report.json` and a resumable checkpoint, without a formal handoff. On successful resumption, the earlier report is retained as `failure_report.recovered.json`. The generated contracts are product-neutral logical design; implementation language, framework, and database-product selection belong to a later stage. The Design output can specify an HTTP endpoint when that makes a service operation concrete, but such protocol choices are recorded as design inferences.

## Validation

Run the focused contract tests with:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
& .\.venv\Scripts\python.exe -B -m pytest tests/design -q -p no:cacheprovider
```

The gate requires a design for every input use case, class, and table, plus a test obligation for every input requirement. It checks IDs, source links, declared class operations, index columns, service shape, layered architecture, creation metadata sourcing, and the atomic artifact/initial-version flow. A passing structural gate is not proof that every inferred business choice reflects instructor intent; the provenance and review status remain in the handoff.
