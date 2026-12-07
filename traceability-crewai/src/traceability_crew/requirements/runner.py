"""Command-line entry point for local batched requirements generation."""

from __future__ import annotations

import argparse
from pathlib import Path

from traceability_crew.requirements.agent import generate_batch_with_local_agent
from traceability_crew.requirements.pipeline import run_generation


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_docx", type=Path)
    parser.add_argument("source_manifest", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--character-budget", type=int, default=4000)
    parser.add_argument("--max-batches", type=int)
    args = parser.parse_args()
    result = run_generation(
        source_docx=args.source_docx,
        source_manifest=args.source_manifest,
        output_dir=args.output_dir,
        generate_batch=generate_batch_with_local_agent,
        character_budget=args.character_budget,
        max_batches=args.max_batches,
    )
    print(result.model_dump_json(indent=2))
    return 0 if result.failed_batch_count == 0 and result.requirement_count > 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
