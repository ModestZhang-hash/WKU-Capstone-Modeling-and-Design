# CrewAI Local Deployment Design

## Goal

Create a minimal, reproducible CrewAI 1.15.21 project that loads a single placeholder Requirement Agent and sequential smoke-test task without cloud credentials, while preparing—but not requiring—an Ollama-hosted DeepSeek model.

## Environment decision

- Project directory: `D:\WKU_CIS\Capstone\traceability-crewai`
- Interpreter: `D:\Python\Python31314\python.exe` (CPython 3.13.14, AMD64)
- Dependency manager: user-level `uv` when installation succeeds; otherwise a project-local `.venv` and pip fallback
- Runtime isolation: `.venv` inside the project
- Dependency baseline: `crewai[tools,litellm]==1.15.21`, `python-docx`, `python-dotenv`, and `pydantic`

Python 3.13.14 is inside CrewAI's supported `>=3.10,<3.14` range and is directly executable. The detected Microsoft Store Python 3.11 launcher target is inaccessible, so it is not selected.

## Architecture

The package `traceability_crew` exposes three small boundaries: environment-backed local-model settings, constructors for the placeholder Agent and Task, and a factory that creates a sequential Crew. Construction must be offline and must not call an LLM. A separate optional smoke module probes Ollama and performs a CrewAI kickoff only when a compatible local DeepSeek model is already installed.

No document parsing or requirements-generation business logic is included. The future `Traceability new model.docx` workflow remains outside this deployment phase.

## Configuration and data flow

`.env.example` documents an Ollama endpoint and configurable model tag. At runtime, `LocalLLMSettings.from_env()` reads `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL`, supplies local-only defaults, and constructs a CrewAI `LLM` provider configured for Ollama. `create_requirement_agent()` injects that LLM into a non-delegating placeholder agent. `create_smoke_task()` binds a deterministic smoke prompt to the agent, and `create_crew()` assembles the pair using `Process.sequential`.

Loading configuration and constructing objects does not contact Ollama. Only the explicit optional smoke command may perform network activity, and it targets the configured local endpoint.

## Error handling

Missing environment values fall back to the documented local defaults. The optional Ollama probe reports an unavailable service or absent DeepSeek model as a skipped integration, not a failed CrewAI deployment. Dependency or import failures remain hard deployment failures and are recorded exactly in the deployment report.

## Verification

Pytest checks the pinned installed CrewAI version, required imports, local settings without cloud credentials, Requirement Agent construction, Task binding, sequential Crew construction, and optional Ollama reachability. The Ollama test is skipped when the local service or a DeepSeek model is unavailable. Independent command-line checks verify package metadata, imports, CrewAI CLI help/version output, lock-file presence, and a fresh `uv sync --frozen` reproduction.

## Scope exclusions

This deployment does not parse DOCX files, generate requirements or reports, create additional agents, add a UI/database, evaluate traceability, contact cloud model providers, or perform production deployment.
