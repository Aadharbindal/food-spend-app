"""Throwaway trial server: made-up data only, no secret, no database.

`/` shows the results of the checks that run once at the start:
- the project's own isolation tests, on this host's kernel;
- how long the largest synthetic invoice takes in the real sandboxed worker;
- whether the hosts named in TRIAL_HOSTS (host:port, comma separated) can be reached.

`/headers` shows a caller the forwarding headers of their own request, to learn which entry is
the real client. Nothing about a request is stored or logged.
"""

import json
import os
import platform
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.parsers.sandbox import SandboxLimits, parse_pdf_sandboxed

FORWARDING = ("x-forwarded-for", "cf-connecting-ip", "true-client-ip", "x-real-ip", "forwarded")
STARTED = time.monotonic()
results: dict[str, object] = {"state": "running", "kernel": platform.release()}


def parse_times() -> list[str]:
    pdf = Path("zomato_unicode_names.pdf").read_bytes()
    lines: list[str] = []
    for _ in range(3):
        began = time.monotonic()
        outcome = parse_pdf_sandboxed(pdf, SandboxLimits(timeout_s=120))
        lines.append(f"{outcome.status} {outcome.error_code} {time.monotonic() - began:.1f} s")
    return lines


def reach(target: str) -> str:
    host, _, port = target.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=10):
            return "reached"
    except OSError as error:
        return type(error).__name__


def run_checks() -> None:
    try:
        results["parses"] = parse_times()
        targets = [t for t in os.environ.get("TRIAL_HOSTS", "").split(",") if t]
        results["hosts"] = {target: reach(target) for target in targets}
        command = [sys.executable, "-m", "pytest", "-q", "-c", os.devnull, "--rootdir=."]
        command += ["--noconftest", "-p", "no:cacheprovider", "test_isolation.py"]
        tests = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
        results["isolation tests"] = tests.stdout.splitlines()[-25:]
        results["state"] = "done"
    except Exception as error:  # the page must say what went wrong
        results["state"] = f"failed: {type(error).__name__}: {error}"
    results["checks took"] = f"{time.monotonic() - STARTED:.0f} s"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/headers":
            body = {name: self.headers.get_all(name) for name in FORWARDING}
        else:
            body = dict(results)
        data = json.dumps(body, indent=2).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        """Keeps callers' addresses out of the host's logs."""


threading.Thread(target=run_checks, daemon=True).start()
address = ("0.0.0.0", int(os.environ.get("PORT", "8080")))  # noqa: S104 - in a container
ThreadingHTTPServer(address, Handler).serve_forever()
