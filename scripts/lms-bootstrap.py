"""Install the bundled LMS bridge on first use, then run it in this process."""

import fcntl
import os
import pwd
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def use_service_identity():
    # piCorePlayer starts LMS as root, then changes only effective IDs.
    # Python disables the user site when real and effective IDs differ.
    if os.getgid() == 0 and os.getegid() != 0:
        os.setregid(os.getegid(), os.getegid())
    if os.getuid() == 0 and os.geteuid() != 0:
        os.setreuid(os.geteuid(), os.geteuid())
    os.environ["HOME"] = pwd.getpwuid(os.geteuid()).pw_dir


def install(root):
    if sys.version_info < (3, 10):
        raise SystemExit("Qobuz Connect requires Python 3.10+ and pip")
    version = ET.parse(root.parent / "install.xml").findtext("version")
    target = root / f"lib-{version}-{sys.implementation.cache_tag}"
    with (root / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not target.exists():
            print(
                "Installing Qobuz Connect bridge and dependencies...", file=sys.stderr, flush=True
            )
            with tempfile.TemporaryDirectory(dir=root) as work:
                stage = Path(work) / "lib"
                # Never pass player credentials to pip or build subprocesses.
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith(("QOBUZ", "LMS_", "PYTHON"))
                }
                subprocess.run(
                    [
                        sys.executable,
                        "-E",
                        "-m",
                        "pip",
                        "install",
                        "--no-input",
                        "--disable-pip-version-check",
                        "--no-cache-dir",
                        "--target",
                        str(stage),
                        str(root / "source"),
                        "protobuf>=6.33.3",
                    ],
                    stdout=sys.stderr,
                    cwd=work,
                    env=env,
                    check=True,
                )
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-c",
                        "import sys; sys.path.insert(0, sys.argv[1]); import bridge.__main__",
                        str(stage),
                    ],
                    env=env,
                    check=True,
                )
                stage.rename(target)
    return target


if __name__ == "__main__":
    use_service_identity()
    root = Path(__file__).resolve().parent
    with (root / "setup.log").open("a") as log:
        saved = os.dup(2)
        try:
            os.dup2(log.fileno(), 2)
            target = install(root)
        except Exception as exc:
            print(f"Setup failed ({type(exc).__name__})", file=log)
            raise
        finally:
            os.dup2(saved, 2)
            os.close(saved)
    if sys.argv[1:] == ["--prepare"]:
        print('{"ready":true}')
        raise SystemExit(0)
    sys.path.insert(0, str(target))
    runpy.run_module("bridge", run_name="__main__", alter_sys=True)
