"""Build the source installer, LMS ZIP, catalogues and release notes."""

from datetime import datetime, timedelta
import gzip
import hashlib
import io
from pathlib import Path
import re
import shutil
import tarfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "Plugins/QobuzConnect"
metadata = ET.parse(PLUGIN / "install.xml")
VERSION = metadata.findtext("version")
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

# Keep the LMS runtime independent of the SSH installer's env.conf.
package = OUTPUT / f"QobuzConnect-v{VERSION}.zip"


# Vary the ZIP timestamp across versions to invalidate cached LMS templates.
major, minor, patch = map(int, VERSION.split("."))
RELEASE_TIME = (
    datetime(2026, 1, 1) + timedelta(days=365 * major, hours=minor, seconds=2 * patch)
).timetuple()[:6]


def plugin_entry(relative):
    entry = zipfile.ZipInfo(relative, RELEASE_TIME)
    entry.external_attr = 0o100644 << 16
    return entry


with zipfile.ZipFile(package, "w") as bundle:
    for name in files:
        if name.startswith("Plugins/QobuzConnect/"):
            relative = name.removeprefix("Plugins/QobuzConnect/")
        elif name in ("LICENSE", "CREDITS.md"):
            relative = name
        else:
            continue
        bundle.writestr(plugin_entry(relative), (ROOT / name).read_bytes())
    bundle.writestr(
        plugin_entry("runtime/bootstrap.py"), (ROOT / "scripts/lms-bootstrap.py").read_bytes()
    )
    for name in files:
        if name.startswith(("bridge/", "qobuz_proxy/")) or name in (
            "pyproject.toml",
            "README.md",
            "LICENSE",
            "CREDITS.md",
        ):
            bundle.writestr(plugin_entry(f"runtime/source/{name}"), (ROOT / name).read_bytes())

base = "https://github.com/fabrus69/qobuz-connect-lms"
repo = ET.Element("extensions")
details = ET.SubElement(repo, "details")
plugin = ET.SubElement(
    ET.SubElement(repo, "plugins"),
    "plugin",
    name=PLUGIN.name,
    version=VERSION,
    target="unix",
    minTarget=metadata.findtext("targetApplication/minVersion"),
    maxTarget=metadata.findtext("targetApplication/maxVersion"),
    sha=hashlib.sha1(package.read_bytes()).hexdigest(),
    url=f"{base}/releases/download/v{VERSION}/{package.name}",
    category="musicservices",
    creator=metadata.findtext("creator"),
)
for lang, title, description in (
    (
        "IT",
        "Repository Qobuz Connect",
        "Bridge incluso. Richiede Python 3.10+, pip e accesso a Internet.",
    ),
    (
        "EN",
        "Qobuz Connect Repository",
        "Bridge included. Requires Python 3.10+, pip and internet access.",
    ),
):
    ET.SubElement(details, "title", lang=lang).text = title
    ET.SubElement(plugin, "title", lang=lang).text = "Qobuz Connect"
    ET.SubElement(plugin, "desc", lang=lang).text = description
ET.indent(repo, space="    ")
(ROOT / "repo.xml").write_bytes(ET.tostring(repo, encoding="utf-8", xml_declaration=True) + b"\n")
print(f"{package}\nSHA-1 {plugin.get('sha')} (repo.xml)")

# For private repositories, serve both files on the LMS host over loopback.
plugin.set("url", f"http://127.0.0.1:8766/{package.name}")
(OUTPUT / "repo-local.xml").write_bytes(
    ET.tostring(repo, encoding="utf-8", xml_declaration=True) + b"\n"
)
(OUTPUT / f"{package.name}.sha256").write_text(
    f"{hashlib.sha256(package.read_bytes()).hexdigest()}  {package.name}\n"
)
