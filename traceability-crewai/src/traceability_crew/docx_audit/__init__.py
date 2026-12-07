"""Deterministic DOCX audit package."""

from traceability_crew.docx_audit.extractor import extract_document


def run_audit(*args, **kwargs):
    """Load the orchestration layer lazily so module CLI execution stays clean."""

    from traceability_crew.docx_audit.runner import run_audit as _run_audit

    return _run_audit(*args, **kwargs)


__all__ = ["extract_document", "run_audit"]
