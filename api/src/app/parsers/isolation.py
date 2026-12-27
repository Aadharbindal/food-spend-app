"""Cuts the PDF worker off from the network, from other programs and from its parent's secrets.

A PDF is untrusted, and a bug in the PDF library could let one run code in the worker. The
worker gets no secret (``sandbox``), so what is left to protect is what it could reach:

- ``block_network_and_programs`` (the worker, before it reads the PDF) installs a seccomp filter
  that answers EPERM to opening a socket, starting a program and looking into another process. A
  filter can be neither removed nor loosened, and threads and files keep working.
- ``hide_process_memory`` (the parent, before it starts a worker) makes the parent
  "non-dumpable", so a process of the same user cannot read ``/proc/<pid>/environ`` or its
  memory, which hold the keys.

Both raise ``OSError`` when they cannot be applied, and no PDF is parsed then. On Windows, where
nothing is hosted, both do nothing: the worker's Job Object already forbids child processes.
"""

from __future__ import annotations

import sys

__all__ = ["block_network_and_programs", "hide_process_memory"]

if sys.platform == "win32":  # pragma: skip-on-posix

    def block_network_and_programs() -> None:
        """Nothing to do on Windows (module docstring)."""

    def hide_process_memory() -> None:
        """Nothing to do on Windows (module docstring)."""

else:  # pragma: skip-on-Windows_NT
    import ctypes
    import os
    import platform
    from typing import Final

    # linux/prctl.h
    _PR_SET_DUMPABLE: Final = 4
    _PR_SET_SECCOMP: Final = 22
    _PR_SET_NO_NEW_PRIVS: Final = 38
    _SECCOMP_MODE_FILTER: Final = 2

    # linux/filter.h: load a word of the call, jump on equal, jump on greater or equal, return.
    _LOAD: Final = 0x20
    _JUMP_EQUAL: Final = 0x15
    _JUMP_GREATER_OR_EQUAL: Final = 0x35
    _RETURN: Final = 0x06
    # Offsets in struct seccomp_data (linux/seccomp.h).
    _CALL_NUMBER: Final = 0
    _ARCHITECTURE: Final = 4

    _KILL_PROCESS: Final = 0x8000_0000
    _ALLOW: Final = 0x7FFF_0000
    _REFUSE_EPERM: Final = 0x0005_0000 | 1

    _AUDIT_ARCH_X86_64: Final = 0xC000_003E
    # x32 calls carry this bit and would pass a filter on the plain numbers.
    _X32_CALL_BIT: Final = 0x4000_0000

    # x86-64 call numbers (asm/unistd_64.h). io_uring could open sockets without `socket`.
    _REFUSED_CALLS: Final = {
        "socket": 41,
        "connect": 42,
        "socketpair": 53,
        "execve": 59,
        "ptrace": 101,
        "mount": 165,
        "unshare": 272,
        "setns": 308,
        "process_vm_readv": 310,
        "process_vm_writev": 311,
        "bpf": 321,
        "execveat": 322,
        "io_uring_setup": 425,
        "pidfd_getfd": 438,
    }

    class _Instruction(ctypes.Structure):
        """struct sock_filter"""

        _fields_ = (
            ("code", ctypes.c_uint16),
            ("jump_true", ctypes.c_uint8),
            ("jump_false", ctypes.c_uint8),
            ("value", ctypes.c_uint32),
        )

    class _Program(ctypes.Structure):
        """struct sock_fprog"""

        _fields_ = (
            ("length", ctypes.c_uint16),
            ("instructions", ctypes.POINTER(_Instruction)),
        )

    def _machine() -> str:
        return platform.machine()

    def _prctl(option: int, *args: int) -> int:
        """prctl(2): 0, or -1 with errno set. Its arguments are always four unsigned longs."""
        libc = ctypes.CDLL(None, use_errno=True)
        padded = (*args, 0, 0, 0, 0)[:4]
        return int(libc.prctl(option, *(ctypes.c_ulong(arg) for arg in padded)))

    def _apply(option: int, *args: int) -> None:
        if _prctl(option, *args) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))

    def _filter() -> list[_Instruction]:
        """Another architecture kills the process; a refused or x32 call answers EPERM; any
        other call is allowed. A jump counts the instructions it skips."""
        refused = list(_REFUSED_CALLS.values())
        checks = [
            # From check i, over the later checks and the "allow", to the "refuse".
            _Instruction(_JUMP_EQUAL, len(refused) - i, 0, number)
            for i, number in enumerate(refused)
        ]
        return [
            _Instruction(_LOAD, 0, 0, _ARCHITECTURE),
            _Instruction(_JUMP_EQUAL, 1, 0, _AUDIT_ARCH_X86_64),
            _Instruction(_RETURN, 0, 0, _KILL_PROCESS),
            _Instruction(_LOAD, 0, 0, _CALL_NUMBER),
            _Instruction(_JUMP_GREATER_OR_EQUAL, len(refused) + 1, 0, _X32_CALL_BIT),
            *checks,
            _Instruction(_RETURN, 0, 0, _ALLOW),
            _Instruction(_RETURN, 0, 0, _REFUSE_EPERM),
        ]

    def block_network_and_programs() -> None:
        """Installs the filter on this process for good (module docstring)."""
        if _machine() != "x86_64":
            raise OSError("the worker's filter is written for x86-64 Linux only")
        instructions = _filter()
        array = (_Instruction * len(instructions))(*instructions)
        program = _Program(len(instructions), array)
        # Required to install a filter without being root.
        _apply(_PR_SET_NO_NEW_PRIVS, 1)
        _apply(_PR_SET_SECCOMP, _SECCOMP_MODE_FILTER, ctypes.addressof(program))

    def hide_process_memory() -> None:
        """Makes this process non-dumpable (module docstring). A program it starts is not."""
        _apply(_PR_SET_DUMPABLE, 0)
