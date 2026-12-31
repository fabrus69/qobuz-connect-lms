#!/usr/bin/env python3
"""Deploy this checkout to an existing Qobuz Connect installation on piCorePlayer."""

import argparse
import io
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
BRIDGE = Path("/opt/qobuz-bridge")
TCE = Path("/mnt/mmcblk0p2/tce")
PLUGIN = TCE / "slimserver/Cache/Plugins/QobuzConnect"
SERVICE = "/usr/local/etc/init.d/slimserver"


def package():
    files = [
        Path(__file__).resolve(),
        ROOT / "pyproject.toml",
        ROOT / "CREDITS.md",
        ROOT / "LICENSE",
    ]
    for folder in ("bridge", "qobuz_proxy", "Plugins/QobuzConnect"):
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or path.is_symlink() or path.name.startswith("."):
                continue
            if path.suffix in {".py", ".pm", ".typed", ".html", ".js", ".css", ".xml", ".txt"}:
                files.append(path)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tar:
        for path in files:
            tar.add(path, arcname=str(path.relative_to(ROOT)), recursive=False)
    return buf.getvalue()


def bridge_pid():
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = path.read_bytes().split(b"\0")
        except OSError:
            continue
        if len(args) > 1 and args[1] == bytes(BRIDGE / "__main__.py"):
            return int(path.parent.name)
    return None


def restart(full, previous):
    if full:
        subprocess.run(["sudo", "-n", SERVICE, "start"], check=True)
    elif previous and bridge_pid() == previous:
        os.kill(previous, signal.SIGTERM)
    for _ in range(65):
        time.sleep(1)
        pid = bridge_pid()
        if not pid or pid == previous:
            continue
        try:
            for endpoint in ("display", "connect"):
                url = f"http://127.0.0.1:8690/streamcore/get-{endpoint}-info"
                with urllib.request.urlopen(url, timeout=2) as reply:
                    if reply.status != 200:
                        raise OSError("Discovery unavailable")
            with socket.create_connection(("127.0.0.1", 7121), timeout=2):
                pass
            print(f"Bridge attivo (PID {pid}), discovery e proxy disponibili.")
            return
        except OSError:
            continue
    raise RuntimeError("Il nuovo bridge non risponde")


def persist():
    result = subprocess.run(["pcp", "bu"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        # Tiny Core treats even tar's leading-slash warning as a backup failure.
        warning = Path("/tmp/backup_status").read_text().strip()
        if warning != "tar: removing leading '/' from member names":
            raise RuntimeError(f"pcp bu: {warning}")
        print("Avviso pcp bu sui percorsi assoluti. Verifico direttamente mydata.tgz.")
    expected = {
        str(p.relative_to("/")): p
        for p in BRIDGE.rglob("*")
        if p.is_file() and p.suffix != ".pyc" and not p.name.startswith("._")
    }
    count = len(expected)
    archive = TCE / "mydata.tgz"
    subprocess.run(["gzip", "-t", archive], check=True)
    with tarfile.open(archive, "r|gz") as tar:
        for entry in tar:
            path = expected.pop(entry.name, None)
            if path and tar.extractfile(entry).read() != path.read_bytes():
                raise RuntimeError(f"Backup diverso per {path}")
    if expected:
        raise RuntimeError(f"File mancante nel backup: {next(iter(expected))}")
    print(f"Persistenza verificata per {count} file.")


def deploy():
    pid = bridge_pid()
    if not pid or not (PLUGIN / "env.conf").is_file():
        raise RuntimeError("Richiesta installazione piCorePlayer con bridge attivo")
    subprocess.run(["sudo", "-n", "true"], check=True)
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)[1]
    if not (BRIDGE / "lib" / f"qobuz_proxy-{version}.dist-info").is_dir():
        raise RuntimeError("Versione del motore diversa: usare install.sh per le dipendenze")
    src = ROOT / "Plugins/QobuzConnect"
    for notice in ("CREDITS.md", "LICENSE"):
        shutil.copy2(ROOT / notice, src / notice)
    changes = [
        p.relative_to(src)
        for p in src.rglob("*")
        if p.is_file()
        and (
            not (PLUGIN / p.relative_to(src)).exists()
            or p.read_bytes() != (PLUGIN / p.relative_to(src)).read_bytes()
        )
    ]
    new = ROOT / "new"
    shutil.copytree(BRIDGE, new, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "._*"))
    for name in ("bridge", "qobuz_proxy"):
        dest = new / "lib" / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(ROOT / name, dest)
    for path in (ROOT / "bridge").glob("*.py"):
        shutil.copy2(path, new / path.name)
    (new / "__main__.py").chmod(0o755)
    subprocess.run(
        [sys.executable, "__main__.py", "--help"],
        cwd=new,
        check=True,
        env={**os.environ, "PYTHONPATH": str(new / "lib")},
        stdout=subprocess.DEVNULL,
    )
    backup = TCE / time.strftime("qobuz-backup-%Y%m%d-%H%M%S")
    backup.mkdir(mode=0o700)
    archive = backup / "previous.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        for path in (BRIDGE, PLUGIN):
            tar.add(path, arcname=str(path.relative_to("/")))
    subprocess.run(["gzip", "-t", archive], check=True)
    print(f"Backup verificato: {archive}")
    old = ROOT / "old"
    if changes:
        print("Plugin Perl modificato: riavvio LMS.")
        subprocess.run(["sudo", "-n", SERVICE, "stop"], check=True)
    else:
        print("Plugin invariato: riavvio solo il bridge.")
    try:
        BRIDGE.rename(old)
        new.rename(BRIDGE)
        for rel in changes:
            (PLUGIN / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, PLUGIN / rel)
        restart(bool(changes), pid)
    except BaseException:
        print("Attivazione fallita, ripristino la versione precedente.")
        if changes:
            subprocess.run(["sudo", "-n", SERVICE, "stop"], check=True)
            with tarfile.open(archive) as tar:
                for rel in changes:
                    dest = PLUGIN / rel
                    try:
                        data = tar.extractfile(str(dest.relative_to("/")))
                    except KeyError:
                        dest.unlink(missing_ok=True)
                    else:
                        dest.write_bytes(data.read())
        if old.exists():
            if BRIDGE.exists():
                BRIDGE.rename(ROOT / "failed")
            old.rename(BRIDGE)
        restart(bool(changes), bridge_pid())
        raise
    persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    local_target = ROOT / ".raspberry-target"
    default = (
        local_target.read_text().strip() if local_target.is_file() else "tc@picoreplayer.local"
    )
    parser.add_argument("target", nargs="?", default=default)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", args.target):
        parser.error("Usare utente@host")
    remote = """set -eu
work=$(mktemp -d /tmp/qobuz-install.XXXXXX)
trap 'rm -rf "$work"' EXIT
cd "$work"
tar xzf -
python3 -u install-raspberry.py --remote
"""
    subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=8",
            args.target,
            remote,
        ],
        input=package(),
        check=True,
    )


if __name__ == "__main__":
    if (
        sys.argv[1:] == ["--remote"]
        and ROOT.parent == Path("/tmp")
        and ROOT.name.startswith("qobuz-install.")
    ):
        deploy()
    else:
        main()
