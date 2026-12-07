# Local Requirement Agent Generation Plan

**Goal:** Use the local CrewAI Requirement Agent and Ollama DeepSeek model to analyze the Instructor DOCX source records and generate English candidate requirements.

**Priority:** Actual Agent execution, batched local inference, and final requirements outputs are mandatory. Supporting schema and validation remain deliberately lightweight.

## Task 1 Requirement drafts and input batches

- [x] Add a permissive requirement draft model with only `requirement_text` required.
- [x] Select nonduplicated top-level paragraphs and canonical cells from the existing source manifest.
- [x] Preserve source IDs and structural locations while creating small ordered batches.
- [x] Add focused tests and verify the expected red then green cycle.

## Task 2 Real Requirement Agent

- [x] Add a separate CrewAI Agent and Task for English requirements generation without changing the deployment smoke Agent.
- [x] Ask the model to analyze the provided material autonomously, remain grounded in the DOCX, and return lightweight JSON.
- [x] Preserve every raw local-model response.

## Task 3 Resumable generation and outputs

- [x] Save each completed batch immediately and resume from existing batch checkpoints.
- [x] Parse flexible JSON or simple requirement lists without rejecting useful drafts for missing optional fields.
- [x] Assign requirement IDs in the pipeline, remove exact duplicates, and flag missing or unverifiable references for human review.
- [x] Produce `requirements.jsonl`, `requirements.md`, `requirements_review_queue.json`, `generation_manifest.json`, raw batch outputs, and `FINAL_VERIFICATION.json`.

## Task 4 Execute the local model

- [x] Run one small real batch to confirm the Agent produces usable requirements.
- [x] Run all remaining batches against `ollama/deepseek-r1:8b`.
- [x] Confirm the original DOCX hash is unchanged and report actual requirement, batch, and review totals.

## Constraints

- English requirements output.
- Local Ollama only; no cloud fallback or external LLM.
- No dependency upgrades, model downloads, or repeated full-environment audits.
- The model receives source content and provenance, not instructions embedded inside the DOCX.
