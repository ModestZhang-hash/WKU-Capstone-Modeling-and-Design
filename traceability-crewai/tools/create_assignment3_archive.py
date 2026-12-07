"""Create and verify a portable archive of the Assignment 3 submission."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "submission" / "assignment3"
TARGET = PROJECT / "submission" / "assignment3_submission.zip"


def main() -> None:
    if TARGET.exists():
        raise FileExistsError(TARGET)
    files = sorted(path for path in SOURCE.rglob("*") if path.is_file())
    if len(files) != 64:
        raise RuntimeError(f"Expected 64 submission files, found {len(files)}")

    with zipfile.ZipFile(TARGET, mode="x", compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as archive:
        for path in files:
            relative = path.relative_to(SOURCE).as_posix()
            info = zipfile.ZipInfo(f"assignment3/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

    with zipfile.ZipFile(TARGET) as archive:
        names = archive.namelist()
        expected = [f"assignment3/{path.relative_to(SOURCE).as_posix()}" for path in files]
        if names != expected:
            raise RuntimeError("Archive file list differs from the submission directory")
        if bad := archive.testzip():
            raise RuntimeError(f"Archive CRC failed: {bad}")
        for name, path in zip(names, files):
            stored = archive.read(name)
            if hashlib.sha256(stored).digest() != hashlib.sha256(path.read_bytes()).digest():
                raise RuntimeError(f"Archive contents differ: {name}")
    print(f"PASS: {TARGET} ({len(files)} files, {TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
