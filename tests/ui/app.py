"""Start NoteDiscovery from a Docker image with one sample note.

Used by the UI tests (conftest.py) and by the axe scan (axe_scan.py), so both
check the app in the same state: an empty vault with "Biologia - kolokwium".
"""

import contextlib
import json
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_IMAGE = "notediscovery-qa-testing-notediscovery:latest"
NOTE_NAME = "Biologia - kolokwium"
NOTE_FILE = Path(__file__).parent / "fixtures" / f"{NOTE_NAME}.md"


class AppUnavailable(RuntimeError):
    """Docker or the image is missing, so the app cannot be started."""


def _docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


@contextlib.contextmanager
def running_app(image=DEFAULT_IMAGE):
    """Run the image on a free local port and yield its URL; stop it afterwards."""
    if not shutil.which("docker") or _docker("image", "inspect", image).returncode != 0:
        raise AppUnavailable(f"Docker image {image} is not available")

    run = _docker("run", "-d", "--rm", "-p", "127.0.0.1::8000", image)
    if run.returncode != 0:
        raise AppUnavailable(f"cannot start {image}: {run.stderr.strip()}")
    container = run.stdout.strip()
    try:
        port = _docker("port", container, "8000/tcp").stdout.split(":")[-1].strip()
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 60
        while True:
            try:
                urllib.request.urlopen(url + "/health", timeout=2)
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"{image} did not become healthy")
                time.sleep(0.5)

        req = urllib.request.Request(
            f"{url}/api/notes/{urllib.parse.quote(NOTE_FILE.name)}",
            data=json.dumps({"content": NOTE_FILE.read_text(encoding="utf-8")}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
        yield url
    finally:
        _docker("stop", container)
