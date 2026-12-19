#!/usr/bin/env python3
"""
Tests for the promise that makes this repo safe to run anywhere: it talks only
to a local model server and never to a remote endpoint.

A PDF full of bank statements is the kind of input people are right to be
nervous about. If a URL in this library ever points somewhere other than
loopback, a document would leave the machine it was opened on. These checks
fail loudly in that case.

Run:  .venv/bin/python tests/test_offline.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extractor  # noqa: E402  (path set above)

LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def check_default_is_loopback() -> None:
    host = urlparse(extractor.DEFAULT_BASE_URL).hostname
    print(f"  DEFAULT_BASE_URL     {extractor.DEFAULT_BASE_URL}")
    print(f"  host                 {host}")
    assert host in LOOPBACK, f"default base URL points off-box: {host}"
    print("  -> loopback\n")


def check_no_remote_urls_in_source() -> None:
    """Any absolute http(s) URL in the package must be loopback."""
    offenders = []
    scanned = 0
    for path in sorted(ROOT.rglob("*.py")):
        if ".venv" in path.parts or "__pycache__" in path.parts:
            continue
        scanned += 1
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            for url in re.findall(r"https?://[^\s\"'`)]+", line):
                host = urlparse(url).hostname
                if host not in LOOPBACK:
                    offenders.append(f"{path.name}:{lineno}: {url}")

    print(f"  absolute URLs scanned  {scanned} source files")
    if offenders:
        for o in offenders:
            print(f"    REMOTE: {o}")
    assert not offenders, f"{len(offenders)} non-loopback URL(s) found in source"
    print("  -> every URL is loopback\n")


def check_import_opens_no_socket() -> None:
    """Import the package with a socket spy installed; it must make no calls."""
    script = f"""
import socket, sys
attempts = []
real_connect = socket.socket.connect
def spy(self, address):
    attempts.append(address)
    return real_connect(self, address)
socket.socket.connect = spy
sys.path.insert(0, {str(ROOT)!r})
import extractor
print(attempts)
"""

    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    attempts = result.stdout.strip().splitlines()[-1]
    print(f"  connect() attempts    {attempts}")
    assert attempts == "[]", f"importing the package opened sockets: {attempts}"
    print("  -> import is silent\n")


def check_no_secrets_in_requirements() -> None:
    """Nothing in the dependency list should be a telemetry or analytics SDK."""
    banned = ("analytics", "telemetry", "sentry", "posthog", "mixpanel", "segment")
    lines = (ROOT / "requirements.txt").read_text().splitlines()
    for line in lines:
        name = line.strip().lower()
        for word in banned:
            if word in name:
                raise AssertionError(f"requirement looks like telemetry: {line!r}")
    count = len([ln for ln in lines if ln.strip() and not ln.startswith("#")])
    print(f"  requirements          {count} pinned entries, none telemetry\n")


if __name__ == "__main__":
    print("--- the library talks only to a local model server ---")
    check_default_is_loopback()
    check_no_remote_urls_in_source()
    check_import_opens_no_socket()
    check_no_secrets_in_requirements()
    print("PASS")
