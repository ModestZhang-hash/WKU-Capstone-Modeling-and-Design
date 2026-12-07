"""Single-attempt continuation after formal review of the permission-probe stop."""
import argparse
from pathlib import Path
import sys


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project / "src"))
    from traceability_localdb_runtime.resume import resume
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--authorization", required=True, type=Path)
    args = parser.parse_args()
    return resume(project, args.output, args.authorization)


if __name__ == "__main__":
    raise SystemExit(main())
