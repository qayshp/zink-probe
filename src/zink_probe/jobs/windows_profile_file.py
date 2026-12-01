"""Create a Windows printer profile with a private DACL before writing any data."""

import ctypes as C
import os

from .windows_native import _function


def open_private_windows(path):
    import msvcrt
    from ctypes import wintypes as W

    filename = os.path.abspath(path)
    if ":" in os.path.splitdrive(filename)[1] or filename.startswith("\\\\.\\"):
        raise ValueError("Choose a regular file for the printer profile")

    class SecurityAttributes(C.Structure):
        _fields_ = [("size", W.DWORD), ("descriptor", C.c_void_p), ("inherit", W.BOOL)]

    kernel = C.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
    advapi = C.WinDLL("advapi32.dll", use_last_error=True, winmode=0x800)
    create_file = _function(
        kernel,
        "CreateFileW",
        W.HANDLE,
        W.LPCWSTR,
        W.DWORD,
        W.DWORD,
        C.POINTER(SecurityAttributes),
        W.DWORD,
        W.DWORD,
        W.HANDLE,
    )
    volume_info = _function(
        kernel,
        "GetVolumeInformationByHandleW",
        W.BOOL,
        W.HANDLE,
        W.LPWSTR,
        W.DWORD,
        W.LPDWORD,
        W.LPDWORD,
        W.LPDWORD,
        W.LPWSTR,
        W.DWORD,
    )
    close_handle = _function(kernel, "CloseHandle", W.BOOL, W.HANDLE)
    local_free = _function(kernel, "LocalFree", C.c_void_p, C.c_void_p)
    convert_descriptor = _function(
        advapi,
        "ConvertStringSecurityDescriptorToSecurityDescriptorW",
        W.BOOL,
        W.LPCWSTR,
        W.DWORD,
        C.POINTER(C.c_void_p),
        W.LPDWORD,
    )
    descriptor = C.c_void_p()
    # A protected DACL grants access to the owner and Local System. It does not
    # inherit a permissive ACL from the user's chosen output directory.
    if not convert_descriptor(
        "D:P(A;;FA;;;OW)(A;;FA;;;SY)", 1, C.byref(descriptor), None
    ):
        raise C.WinError(C.get_last_error())
    try:
        attributes = SecurityAttributes(C.sizeof(SecurityAttributes), descriptor, 0)
        handle = create_file(
            filename, 0x40000000, 0, C.byref(attributes), 1, 0x80, None
        )  # GENERIC_WRITE, CREATE_NEW, FILE_ATTRIBUTE_NORMAL
        if handle == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())
    finally:
        local_free(descriptor)

    try:
        flags = W.DWORD()
        if not volume_info(handle, None, 0, None, None, C.byref(flags), None, 0):
            raise C.WinError(C.get_last_error())
        if not flags.value & 0x8:  # FILE_PERSISTENT_ACLS
            raise OSError(
                "Save the printer profile on a volume that supports private ACLs"
            )
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
    except BaseException:
        close_handle(handle)
        path.unlink(missing_ok=True)
        raise
