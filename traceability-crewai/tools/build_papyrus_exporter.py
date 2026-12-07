"""Build and install the local Papyrus application with its bundled Java 21."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess


PROJECT = Path(__file__).resolve().parents[1]
PLUGIN = PROJECT / "papyrus_exporter"
SYMBOLIC_NAME = "org.wku.traceability.papyrus.exporter_1.0.0.jar"


def build(papyrus: Path) -> Path:
    plugins = papyrus / "plugins"
    jres = sorted(plugins.glob("org.eclipse.justj.openjdk.hotspot.jre.full.win32.x86_64_21*/jre/bin"))
    if len(jres) != 1:
        raise RuntimeError("Expected one bundled Papyrus Java 21 runtime")
    if not (plugins / "org.eclipse.papyrus.infra.gmfdiag.export_7.1.0.202511140857.jar").is_file():
        raise RuntimeError("This exporter is pinned to the installed Papyrus Desktop 7.1.0")
    classes = PLUGIN / "build" / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    sources = sorted((PLUGIN / "src").rglob("*.java"))
    subprocess.run(
        [str(jres[0] / "javac.exe"), "-proc:none", "-encoding", "UTF-8",
         "-classpath", str(plugins / "*"), "-d", str(classes), *map(str, sources)], check=True,
    )
    jar_path = PLUGIN / "build" / SYMBOLIC_NAME
    subprocess.run(
        [str(jres[0] / "jar.exe"), "cfm", str(jar_path),
         str(PLUGIN / "META-INF" / "MANIFEST.MF"), "-C", str(classes), ".",
         "-C", str(PLUGIN), "plugin.xml"], check=True,
    )
    destination = papyrus / "dropins" / SYMBOLIC_NAME
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(jar_path, destination)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("papyrus", type=Path, help="Papyrus Desktop installation folder")
    args = parser.parse_args()
    print(build(args.papyrus.resolve()))


if __name__ == "__main__":
    main()
