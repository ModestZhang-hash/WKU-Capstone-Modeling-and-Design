"""One explicitly authorized read-only catalog diagnosis or acceptance attempt."""
import argparse
from pathlib import Path
import sys


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project / "src"))
    from traceability_localdb_runtime.catalog_workflow import inspect_catalog
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("diagnose", "verify"), required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--authorization", required=True, type=Path)
    args = parser.parse_args()
    return inspect_catalog(project, args.output, args.authorization, mode=args.mode)


if __name__ == "__main__":
    raise SystemExit(main())
