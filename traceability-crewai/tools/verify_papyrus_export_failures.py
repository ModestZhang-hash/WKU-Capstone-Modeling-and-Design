"""Exercise exporter input failures without starting Papyrus Desktop."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
from xml.etree.ElementTree import ParseError

from traceability_crew.assignment3.papyrus_export import export_papyrus_images


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "artifacts" / "assignment3" / "20260926_r003" / "modeling" / "papyrus_project"
PAPYRUS = PROJECT.parent / ".codex_tmp" / "papyrus_desktop" / "Papyrus"


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="papyrus_failure_", dir=PROJECT / "artifacts") as temporary:
        root = Path(temporary).resolve()
        assert root.is_relative_to((PROJECT / "artifacts").resolve())
        for case in ("malformed_xml", "missing_use_case", "missing_file"):
            model = root / case / "model"
            model.mkdir(parents=True)
            for suffix in ("uml", "notation", "di"):
                shutil.copy2(SOURCE / f"Traceability.{suffix}", model / f"Traceability.{suffix}")
            notation = model / "Traceability.notation"
            if case == "malformed_xml":
                notation.write_text("<broken>", encoding="utf-8")
            elif case == "missing_use_case":
                text = notation.read_text(encoding="utf-8")
                assert 'type="UseCase"' in text
                notation.write_text(text.replace('type="UseCase"', 'type="NoUseCase"'), encoding="utf-8")
            else:
                (model / "Traceability.di").unlink()
            try:
                export_papyrus_images(model, root / case / "output", PAPYRUS, handoff_sha256="failure_test")
            except (ValueError, FileNotFoundError, ParseError):
                print(f"PASS {case}")
            else:
                raise AssertionError(f"Unexpected export success: {case}")


if __name__ == "__main__":
    main()
