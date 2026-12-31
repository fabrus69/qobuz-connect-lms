"""Build the source installer and standalone release notes without using Git."""

import gzip
import hashlib
import io
from pathlib import Path
import re
import shutil
import tarfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "Plugins/QobuzConnect"
VERSION = ET.parse(PLUGIN / "install.xml").findtext("version")
if not VERSION or not re.fullmatch(r"\d+\.\d+\.\d+", VERSION):
    raise ValueError("Invalid plugin version in install.xml")
NAME = f"qobuz-connect-lms-{VERSION}"
OUTPUT = ROOT / "dist"
archive = OUTPUT / f"{NAME}.tar.gz"
manifest = ROOT / "scripts/release-files.txt"
files = manifest.read_text().splitlines()
if files != sorted(set(files)):
    raise ValueError("Keep the release manifest sorted and free of duplicates")
for required in (
    "LICENSE",
    "CREDITS.md",
    "README.md",
    "RELEASE.md",
    "RELEASE.it.md",
    "install.sh",
    "scripts/build-release.py",
    "scripts/release-files.txt",
):
    if required not in files:
        raise ValueError(f"Missing from release manifest: {required}")
for note in ("README.md", "RELEASE.md", "RELEASE.it.md"):
    if archive.name not in (ROOT / note).read_text():
        raise ValueError(f"Update the archive name in {note}")

# Only reviewed paths are eligible. Local settings, caches and Git metadata
# stay out even if a developer adds files under the plugin directory.
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
    for name in files:
        path = ROOT / name
        if (
            not path.is_file()
            or path.resolve() != path
            or not path.is_relative_to(ROOT)
            or name != path.relative_to(ROOT).as_posix()
            or any(p.startswith(".") for p in path.parts[len(ROOT.parts) :] if name != ".gitignore")
            or path.name in ("env.conf", "credentials.json")
        ):
            raise ValueError(f"Unexpected release file: {name}")
        info = tarfile.TarInfo(f"{NAME}/{name}")
        info.mode = (
            0o755 if name in {"install.sh", "uninstall.sh", "install-raspberry.py"} else 0o644
        )
        info.size = path.stat().st_size
        with path.open("rb") as source:
            tar.addfile(info, source)

# Fix the gzip timestamp and omit the host path for repeatable builds.
OUTPUT.mkdir(exist_ok=True)
with gzip.GzipFile(filename="", mode="wb", fileobj=(out := io.BytesIO()), mtime=0) as gz:
    gz.write(buf.getvalue())
data = out.getvalue()
archive.write_bytes(data)
digest = hashlib.sha256(data).hexdigest()
(OUTPUT / f"{archive.name}.sha256").write_text(f"{digest}  {archive.name}\n")
for note in ("RELEASE.md", "RELEASE.it.md"):
    shutil.copyfile(ROOT / note, OUTPUT / note)
print(f"{archive} ({len(files)} files)\nSHA-256 {digest}")
