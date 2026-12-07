# CrewAI Local Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy and verify an isolated CrewAI 1.15.21 scaffold for the Traceability Framework project.

**Architecture:** A small `traceability_crew` package builds an environment-configured Ollama LLM, one non-delegating placeholder agent, one smoke task, and a sequential Crew. Object construction stays offline; a separate optional test probes the local Ollama endpoint and skips cleanly when unavailable.

**Tech Stack:** Python 3.13.14, uv, CrewAI 1.15.21 with tools and LiteLLM extras, python-dotenv, python-docx, Pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-09-14-crewai-local-deployment-design.md`

## Global Constraints

- Use CrewAI exactly `1.15.21`; no prerelease builds.
- Use Python `>=3.10,<3.14` and the selected `D:\Python\Python31314\python.exe`.
- Keep all runtime dependencies in the project-local `.venv`; do not install CrewAI globally.
- Use only an Ollama local endpoint; never fall back to OpenAI, DeepSeek API, OpenRouter, or another cloud provider.
- Do not add secrets or implement DOCX parsing and formal requirements generation.
- Do not commit or push because the workspace is not a Git repository and the user did not authorize repository creation.

---

### Task 1: Reproducible project metadata and environment

**Files:**
- Create: `pyproject.toml`
- Create: `.python-version`
- Create: `.gitignore`
- Create: `.env.example`
- Create: `README.md`
- Generate: `uv.lock`

**Interfaces:**
- Consumes: CPython 3.13.14 and user-level `uv`
- Produces: a locked project-local environment and package import path

- [x] **Step 1: Install `uv` at user level if absent**

Use the official installer without administrator privileges, then record `uv --version` and the resolved executable.

- [x] **Step 2: Declare the project**

Set `requires-python = ">=3.10,<3.14"`, pin `crewai[tools,litellm]==1.15.21`, include `python-docx`, `python-dotenv`, and `pydantic`, and add pytest as a development dependency. Configure a `src` package layout and pytest test paths.

- [x] **Step 3: Lock and synchronize**

Run `uv lock --python D:\Python\Python31314\python.exe`, then `uv sync --frozen --python D:\Python\Python31314\python.exe`. Expected: `uv.lock` and `.venv` exist with no global CrewAI installation.

### Task 2: Offline Crew configuration via TDD

**Files:**
- Create: `tests/test_deployment.py`
- Create: `src/traceability_crew/__init__.py`
- Create: `src/traceability_crew/config.py`
- Create: `src/traceability_crew/crew.py`

**Interfaces:**
- Consumes: `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL`
- Produces: `LocalLLMSettings.from_env()`, `create_requirement_agent(settings=None)`, `create_smoke_task(agent)`, and `create_crew(settings=None)`

- [x] **Step 1: Write failing configuration and construction tests**

Tests must remove common cloud credential variables, assert the local defaults, construct an Agent whose role is `Requirement Agent` and whose delegation is disabled, bind a Task, and assert the Crew process is sequential.

- [x] **Step 2: Verify RED**

Run `uv run pytest tests/test_deployment.py -v`. Expected: collection fails because `traceability_crew` does not yet exist.

- [x] **Step 3: Implement minimal package**

Create a frozen settings dataclass. Build `crewai.LLM(model=settings.model, base_url=settings.base_url)`, inject it into `Agent`, bind the placeholder `Task`, and return `Crew(..., process=Process.sequential, verbose=False)`.

- [x] **Step 4: Verify GREEN**

Run `uv run pytest tests/test_deployment.py -v`. Expected: all deployment construction tests pass without Ollama or cloud credentials.

### Task 3: Optional local Ollama test

**Files:**
- Create: `src/traceability_crew/ollama_smoke.py`
- Create: `tests/test_ollama_smoke.py`

**Interfaces:**
- Consumes: `LocalLLMSettings`, Ollama `/api/version` and `/api/tags`
- Produces: `inspect_ollama(settings)` returning endpoint, service version, installed model tags and digests; explicit `run_crewai_smoke(settings)` for local inference

- [x] **Step 1: Write the unavailable-service test and live skip test**

Assert that an unreachable endpoint produces a structured unavailable result. Mark the live CrewAI kickoff test skipped unless the endpoint responds and a DeepSeek model tag is installed.

- [x] **Step 2: Verify RED**

Run `uv run pytest tests/test_ollama_smoke.py -v`. Expected: collection fails because `traceability_crew.ollama_smoke` is missing.

- [x] **Step 3: Implement bounded local probing and inference**

Use standard-library HTTP calls with finite timeouts. Match the configured model tag or another installed tag containing `deepseek`; never rewrite the provider to a cloud model. Return diagnostic metadata and run `create_crew(settings).kickoff()` only from the explicit smoke function.

- [x] **Step 4: Verify GREEN**

Run `uv run pytest tests/test_ollama_smoke.py -v`. Expected: offline probe test passes and live inference test skips when Ollama is unavailable.

### Task 4: Final verification and report

**Files:**
- Complete: `README.md`
- Create: `CREWAI_DEPLOYMENT_REPORT.md`

**Interfaces:**
- Consumes: exact command outputs and test results from Tasks 1-3
- Produces: reproducible operator instructions and evidence-backed final deployment status

- [x] **Step 1: Run verification commands**

Run package version detection, CrewAI imports, `crewai --version`, `crewai --help`, object construction, `pytest -v`, lock validation, and `uv sync --frozen`.

- [x] **Step 2: Perform a clean-environment reproduction**

Create a disposable project-local verification environment from `uv.lock`, import the package and CrewAI there, then remove only that verified disposable environment. Record the exact result.

- [x] **Step 3: Write evidence and usage documentation**

Document selected paths and versions, commands, files, pass/fail/skip counts, Ollama status, warnings, reproduction commands, pending DOCX phase, and exactly one approved final status.

- [x] **Step 4: Run final verification**

Re-run `uv sync --frozen`, `uv run pytest -v`, CLI checks, an offline object-construction command, and confirm `uv.lock`, `.env.example`, `README.md`, `src`, and `tests` exist.
