"""The PDF worker's isolation on Linux: what the filter refuses, and what the parent hides.

Each attempt runs in a process of its own, because a filter can never be taken off again. The
hosted API runs on Linux; on Windows both functions do nothing (see ``isolation``).
"""

import errno
import os
import subprocess
import sys

import pytest

from app.parsers import isolation

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="seccomp exists only on Linux")

FILTERED = """
import os, socket, subprocess
from app.parsers.isolation import block_network_and_programs
block_network_and_programs()
try:
    {attempt}
except OSError as error:
    print(error.errno)
else:
    print("allowed")
"""

# A child that no longer shares its parent's environment tries to read it through /proc.
PARENT = """
import os, subprocess, sys
from app.parsers.isolation import hide_process_memory
{hide}
child = "import os\\ntry:\\n  data = open(f'/proc/{{os.getppid()}}/environ', 'rb').read()"
child += "\\n  print('leaked' if b'worker-must-not-see' in data else 'clean')"
child += "\\nexcept OSError as error:\\n  print(error.errno)"
subprocess.run([sys.executable, "-I", "-c", child], env={{}}, check=True)
"""


def _printed_by(script: str) -> str:
    result = subprocess.run(  # noqa: S603 - our own script
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "FSA_TEST_SECRET": "worker-must-not-see"},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@linux_only
@pytest.mark.parametrize(
    "attempt",
    [
        "socket.socket()",
        "socket.socketpair()",
        "os.execv('/bin/true', ['true'])",
        "subprocess.run(['/bin/true'])",
    ],
)
def test_the_filter_refuses(attempt: str) -> None:
    assert _printed_by(FILTERED.format(attempt=attempt)) == str(errno.EPERM)


@linux_only
def test_the_filter_leaves_files_and_threads_alone() -> None:
    attempt = (
        "import threading; t = threading.Thread(target=open, args=('/etc/passwd',));"
        " t.start(); t.join(); open('/etc/passwd').close()"
    )
    assert _printed_by(FILTERED.format(attempt=attempt)) == "allowed"


@linux_only
def test_a_child_cannot_read_its_parents_environment() -> None:
    # Without the call it can, so the second line proves the first is no accident.
    assert _printed_by(PARENT.format(hide="hide_process_memory()")) == str(errno.EACCES)
    assert _printed_by(PARENT.format(hide="")) == "leaked"


@linux_only
@pytest.mark.parametrize("step", ["block_network_and_programs", "hide_process_memory"])
def test_a_protection_that_cannot_be_applied_raises(
    monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    monkeypatch.setattr(isolation, "_prctl", lambda *_args: -1)
    with pytest.raises(OSError):
        getattr(isolation, step)()


@linux_only
def test_another_processor_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The filter names x86-64 system calls: on another machine it would block the wrong ones."""
    monkeypatch.setattr(isolation, "_machine", lambda: "aarch64")
    with pytest.raises(OSError):
        isolation.block_network_and_programs()


@pytest.mark.skipif(sys.platform != "win32", reason="the no-ops are for Windows")
def test_on_windows_both_do_nothing() -> None:
    isolation.block_network_and_programs()
    isolation.hide_process_memory()
