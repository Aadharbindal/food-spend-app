"""Cuts the PDF worker off from the network, from other programs and from its parent's secrets.

A PDF is untrusted, and a bug in the PDF library could let one run code in the worker. The
worker gets no secret (``sandbox``), so what is left to protect is what it could reach:

- ``block_network_and_programs`` (the worker, before it reads the PDF) installs a seccomp filter
  that answers EPERM to opening a socket, starting a program or a child process, leaving the
  process group the parent kills at the timeout, sending a signal, and looking into another
  process or changing its limits or priority. A filter can be neither removed nor loosened, and
  threads and files keep working.
- ``hide_process_memory`` makes a process "non-dumpable", so another process of the same user
  cannot read its environment, memory or open files through ``/proc``. The parent calls it
  before it starts a worker, because it holds the keys; each worker calls it before it reads its
  PDF, because another worker may be parsing someone else's.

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
    import errno
    import os
    import platform
    from typing import Final

    # linux/prctl.h
    _PR_SET_DUMPABLE: Final = 4
    _PR_SET_SECCOMP: Final = 22
    _PR_SET_NO_NEW_PRIVS: Final = 38
    _SECCOMP_MODE_FILTER: Final = 2

    # linux/filter.h: load a word of the call, jump on a comparison with it, return.
    _LOAD: Final = 0x20
    _JUMP_EQUAL: Final = 0x15
    _JUMP_GREATER_OR_EQUAL: Final = 0x35
    _JUMP_IF_SET: Final = 0x45
    _RETURN: Final = 0x06
    # Offsets in struct seccomp_data (linux/seccomp.h).
    _CALL_NUMBER: Final = 0
    _ARCHITECTURE: Final = 4
    _FIRST_ARGUMENT: Final = 16  # its low 32 bits
    _SECOND_ARGUMENT: Final = 24  # its low 32 bits

    _KILL_PROCESS: Final = 0x8000_0000
    _ALLOW: Final = 0x7FFF_0000
    _REFUSE: Final = 0x0005_0000  # with the errno to answer in the low bits

    _AUDIT_ARCH_X86_64: Final = 0xC000_003E
    # x32 calls carry this bit and would pass a filter on the plain numbers.
    _X32_CALL_BIT: Final = 0x4000_0000

    # x86-64 call numbers (asm/unistd_64.h). io_uring could open sockets without `socket`. A
    # child, or a session or group of its own, would outlive the parent's kill at the timeout. A
    # signal, or a lower limit or priority, could stop or starve the API, which runs as the same
    # user.
    _REFUSED_CALLS: Final = {
        "socket": 41,
        "connect": 42,
        "socketpair": 53,
        "fork": 57,
        "vfork": 58,
        "execve": 59,
        "kill": 62,
        "ptrace": 101,
        "setpgid": 109,
        "setsid": 112,
        "rt_sigqueueinfo": 129,
        "setpriority": 141,
        "sched_setparam": 142,
        "sched_setscheduler": 144,
        "mount": 165,
        "tkill": 200,
        "sched_setaffinity": 203,
        "tgkill": 234,
        "ioprio_set": 251,
        "unshare": 272,
        "rt_tgsigqueueinfo": 297,
        "prlimit64": 302,
        "setns": 308,
        "process_vm_readv": 310,
        "process_vm_writev": 311,
        "sched_setattr": 314,
        "bpf": 321,
        "execveat": 322,
        "pidfd_send_signal": 424,
        "io_uring_setup": 425,
        "pidfd_getfd": 438,
    }
    # Threads are made with these too, so they are not refused outright (``_filter``).
    _CLONE: Final = 56
    _CLONE3: Final = 435
    _CLONE_THREAD: Final = 0x0001_0000  # linux/sched.h
    # Files need it, but these two name a process the kernel then signals (linux/fcntl.h).
    _FCNTL: Final = 72
    _F_SETOWN: Final = 8
    _F_SETOWN_EX: Final = 15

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
        """Another architecture kills the process. A refused or x32 call answers EPERM, and so do
        ``clone`` for anything but a thread and ``fcntl`` when it names a process to signal.
        ``clone3`` answers ENOSYS, because its flags are behind a pointer no filter can read; libc
        then uses ``clone``. Any other call is allowed. A jump counts the instructions it skips."""
        refused = list(_REFUSED_CALLS.values())
        count = len(refused)
        return [
            _Instruction(_LOAD, 0, 0, _ARCHITECTURE),
            _Instruction(_JUMP_EQUAL, 1, 0, _AUDIT_ARCH_X86_64),
            _Instruction(_RETURN, 0, 0, _KILL_PROCESS),
            _Instruction(_LOAD, 0, 0, _CALL_NUMBER),
            _Instruction(_JUMP_GREATER_OR_EQUAL, count + 9, 0, _X32_CALL_BIT),  # to EPERM
            _Instruction(_JUMP_EQUAL, count + 9, 0, _CLONE3),  # to ENOSYS
            *(
                _Instruction(_JUMP_EQUAL, count - i + 7, 0, number)  # to EPERM
                for i, number in enumerate(refused)
            ),
            _Instruction(_JUMP_EQUAL, 0, 2, _CLONE),  # any other call: to the fcntl check
            _Instruction(_LOAD, 0, 0, _FIRST_ARGUMENT),
            _Instruction(_JUMP_IF_SET, 4, 5, _CLONE_THREAD),  # to ALLOW, not a thread: to EPERM
            _Instruction(_JUMP_EQUAL, 0, 3, _FCNTL),  # any other call: to ALLOW
            _Instruction(_LOAD, 0, 0, _SECOND_ARGUMENT),
            _Instruction(_JUMP_EQUAL, 2, 0, _F_SETOWN),  # to EPERM
            _Instruction(_JUMP_EQUAL, 1, 0, _F_SETOWN_EX),  # to EPERM, else to ALLOW
            _Instruction(_RETURN, 0, 0, _ALLOW),
            _Instruction(_RETURN, 0, 0, _REFUSE | errno.EPERM),
            _Instruction(_RETURN, 0, 0, _REFUSE | errno.ENOSYS),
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
