"""Invoke the installed Papyrus exporter from an unattended Windows session."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
from time import monotonic
from uuid import uuid4
from xml.etree import ElementTree as ET


PLUGIN_JAR = "org.wku.traceability.papyrus.exporter_1.0.0.jar"
IMAGES = {
    "class": "class_diagram_papyrus.png",
    "use_case": "use_case_diagram_papyrus.png",
}


def _png_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Papyrus did not produce a PNG: {path}")
    width, height = struct.unpack(">II", header[16:24])
    if width < 300 or height < 300 or path.stat().st_size < 5000:
        raise ValueError(f"Papyrus image is unexpectedly small: {path}")
    return width, height


def export_papyrus_images(
    project_dir: str | Path,
    output_dir: str | Path,
    papyrus_dir: str | Path,
    *,
    handoff_sha256: str,
    timeout_seconds: int = 240,
) -> dict:
    project = Path(project_dir).resolve()
    output = Path(output_dir).resolve()
    papyrus = Path(papyrus_dir).resolve()
    executable = papyrus / "papyrus-desktopc.exe"
    plugin = papyrus / "dropins" / PLUGIN_JAR
    if not executable.is_file() or not plugin.is_file():
        raise FileNotFoundError("Papyrus Desktop or the exporter plugin is not installed")
    model_hashes = {}
    for extension in ("uml", "notation", "di"):
        path = project / f"Traceability.{extension}"
        model_hashes[extension] = sha256(path.read_bytes()).hexdigest()
        try:
            ET.parse(path)
        except ET.ParseError as error:
            raise ValueError(f"Malformed Papyrus model file {path}: {error}") from error
    notation = ET.parse(project / "Traceability.notation").getroot()
    diagrams = [item.get("type") for item in notation if item.tag.endswith("}Diagram")]
    if diagrams.count("PapyrusUMLClassDiagram") != 1 or diagrams.count("UseCase") != 1:
        raise ValueError(f"Expected one Papyrus class diagram and one use case diagram, got {diagrams}")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Papyrus export output must be empty: {output}")
    token = uuid4().hex
    scratch = output.parent / "papyrus_export_runs" / token
    images_dir = scratch / "images"
    status_path = scratch / "status.json"
    scratch.mkdir(parents=True)
    started = monotonic()
    process = subprocess.run(
        [str(executable), "-nosplash", "-clean", "-data", str(scratch / "workspace"),
         "-application", "org.wku.traceability.papyrus.exporter.export",
         "--project", str(project), "--output", str(images_dir), "--status", str(status_path)],
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    (scratch / "papyrus_stdout.txt").write_text(process.stdout, encoding="utf-8")
    (scratch / "papyrus_stderr.txt").write_text(process.stderr, encoding="utf-8")
    if not status_path.is_file():
        raise RuntimeError(
            f"Papyrus exited {process.returncode} without an exporter status file; "
            f"stderr: {process.stderr[-3000:]}"
        )
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if process.returncode != 0 or status.get("status") != "ok":
        raise RuntimeError(
            f"Papyrus export failed (exit {process.returncode}): "
            f"{status.get('error') or process.stderr[-3000:]}"
        )
    image_info = {}
    for extension, expected_hash in model_hashes.items():
        if sha256((project / f"Traceability.{extension}").read_bytes()).hexdigest() != expected_hash:
            raise RuntimeError(f"Papyrus model changed during export: {extension}")
    for name, filename in IMAGES.items():
        path = images_dir / filename
        dimensions = _png_dimensions(path)
        image_info[name] = {
            "file": filename,
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "dimensions_px": list(dimensions),
            "bytes": path.stat().st_size,
        }
    output.mkdir(parents=True, exist_ok=True)
    for filename in IMAGES.values():
        shutil.copy2(images_dir / filename, output / filename)
    result = {
        "status": "PASS_PAPYRUS_NATIVE_EXPORT",
        "tool": "Papyrus Desktop 7.1 ExportAllDiagramsEngine via Eclipse -application entry",
        "handoff_sha256": handoff_sha256,
        "model_sha256": model_hashes,
        "images": image_info,
        "duration_seconds": round(monotonic() - started, 3),
        "run_token": token,
    }
    (output / "papyrus_export_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result
