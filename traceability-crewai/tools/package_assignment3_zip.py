"""Create and verify the submission ZIP without changing its contents."""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "submission" / "assignment3"
TARGET = PROJECT / "submission" / "assignment3_submission.zip"


def main() -> None:
    manifest = json.loads((SOURCE / "FILE_MANIFEST.json").read_text(encoding="utf-8"))
    expected = {entry["file"]: entry for entry in manifest["files"]}
    actual = {path.relative_to(SOURCE).as_posix(): path for path in SOURCE.rglob("*") if path.is_file()}
    if set(actual) != set(expected) | {"FILE_MANIFEST.json"}:
        raise ValueError("Submission directory differs from FILE_MANIFEST.json")
    for relative, entry in expected.items():
        data = actual[relative].read_bytes()
        if len(data) != entry["bytes"] or sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Manifest mismatch: {relative}")

    with tempfile.NamedTemporaryFile(prefix=".assignment3-", suffix=".zip", dir=TARGET.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for relative, path in sorted(actual.items()):
                info = ZipInfo(f"assignment3/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise ValueError("ZIP CRC validation failed")
            archive_names = set(archive.namelist())
            if archive_names != {f"assignment3/{relative}" for relative in actual}:
                raise ValueError("ZIP entries differ from submission directory")
            for relative, path in actual.items():
                if sha256(archive.read(f"assignment3/{relative}")).digest() != sha256(path.read_bytes()).digest():
                    raise ValueError(f"ZIP content mismatch: {relative}")
        os.replace(temporary, TARGET)
    finally:
        if temporary.exists():
            temporary.unlink()
    print(json.dumps({
        "zip": str(TARGET), "files": len(actual), "bytes": TARGET.stat().st_size,
        "sha256": sha256(TARGET.read_bytes()).hexdigest(),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
