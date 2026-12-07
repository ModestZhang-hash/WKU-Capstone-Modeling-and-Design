"""python -m traceability_sql_agent delegates to the offline-only CLI."""

from .cli import main

raise SystemExit(main())
