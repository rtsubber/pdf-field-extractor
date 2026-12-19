#!/usr/bin/env python3
"""
Run the parsing test suite with the network switched off.

This is the strong version of the offline promise. tests/test_offline.py checks
that importing the package opens no socket. This script makes every outbound
connection attempt raise, then runs the whole suite inside that trap. If any test
ever grows a model call or an HTTP request, the failure is immediate and names
the address it tried to reach.

Run:  .venv/bin/python tests/run_offline.py
"""

from __future__ import annotations

import runpy
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def deny(*args, **kwargs):
    raise AssertionError(f"network access attempted in an offline test run: {args!r}")


socket.socket.connect = deny
socket.socket.connect_ex = deny
socket.create_connection = deny
socket.getaddrinfo = deny

print("network disabled for this run\n")

runpy.run_path(str(ROOT / "tests" / "test_parsing.py"), run_name="__main__")
