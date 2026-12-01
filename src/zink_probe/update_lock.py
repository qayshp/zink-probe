"""Coordinate CLI commands and installs within one opted-in virtual environment."""

import os
from contextlib import contextmanager


@contextmanager
def environment_lock(directory, *, exclusive):
    # Keep the lock inode stable, even when the user disables scheduled updates.
    with (directory / "cli.lock").open("ab") as handle:
        if os.name == "nt":
            with _windows_lock(handle, exclusive) as acquired:
                yield acquired
            return
        import fcntl

        flags = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        try:
            fcntl.flock(handle.fileno(), flags | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True  # Closing the handle releases this lock.


@contextmanager
def _windows_lock(handle, exclusive):
    import ctypes as C
    import msvcrt
    from ctypes import wintypes as W

    class Overlapped(C.Structure):
        _fields_ = [
            ("internal", C.c_size_t),
            ("internal_high", C.c_size_t),
            ("offset", W.DWORD),
            ("offset_high", W.DWORD),
            ("event", W.HANDLE),
        ]

    kernel = C.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
    lock = kernel.LockFileEx
    lock.argtypes = [
        W.HANDLE,
        W.DWORD,
        W.DWORD,
        W.DWORD,
        W.DWORD,
        C.POINTER(Overlapped),
    ]
    lock.restype = W.BOOL
    unlock = kernel.UnlockFileEx
    unlock.argtypes = [W.HANDLE, W.DWORD, W.DWORD, W.DWORD, C.POINTER(Overlapped)]
    unlock.restype = W.BOOL
    file_handle = msvcrt.get_osfhandle(handle.fileno())
    position = Overlapped()
    flags = 3 if exclusive else 1  # Fail immediately, optionally take exclusive access.
    if not lock(file_handle, flags, 0, 1, 0, C.byref(position)):
        error = C.get_last_error()
        if error != 33:  # ERROR_LOCK_VIOLATION
            raise C.WinError(error)
        yield False
        return
    try:
        yield True
    finally:
        unlock(file_handle, 0, 1, 0, C.byref(position))
