"""An attempt-owned Windows job kills its media tool when the Worker exits."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from types import TracebackType


class _BasicLimits(ct.Structure):
    _fields_ = [
        ("ProcessTime", ct.c_longlong),
        ("JobTime", ct.c_longlong),
        ("Flags", wt.DWORD),
        ("MinWorkingSet", ct.c_size_t),
        ("MaxWorkingSet", ct.c_size_t),
        ("ActiveProcessLimit", wt.DWORD),
        ("Affinity", ct.c_size_t),
        ("Priority", wt.DWORD),
        ("SchedulingClass", wt.DWORD),
    ]


class _ExtendedLimits(ct.Structure):
    _fields_ = [
        ("Basic", _BasicLimits),
        ("IoCounters", ct.c_ulonglong * 6),
        ("ProcessMemory", ct.c_size_t),
        ("JobMemory", ct.c_size_t),
        ("PeakProcessMemory", ct.c_size_t),
        ("PeakJobMemory", ct.c_size_t),
    ]


class WindowsJob:
    def __init__(self) -> None:
        dll = ct.WinDLL("kernel32", use_last_error=True)
        dll.CreateJobObjectW.argtypes = [ct.c_void_p, wt.LPCWSTR]
        dll.CreateJobObjectW.restype = wt.HANDLE
        dll.SetInformationJobObject.argtypes = [wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD]
        dll.SetInformationJobObject.restype = wt.BOOL
        dll.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        dll.OpenProcess.restype = wt.HANDLE
        dll.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
        dll.AssignProcessToJobObject.restype = wt.BOOL
        dll.CloseHandle.argtypes = [wt.HANDLE]
        dll.CloseHandle.restype = wt.BOOL
        self._dll = dll
        self._handle = dll.CreateJobObjectW(None, None)
        if not self._handle:
            raise ct.WinError(ct.get_last_error())
        limits = _ExtendedLimits()
        limits.Basic.Flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not dll.SetInformationJobObject(self._handle, 9, ct.byref(limits), ct.sizeof(limits)):
            error = ct.WinError(ct.get_last_error())
            self.close()
            raise error

    def attach(self, pid: int) -> None:
        process = self._dll.OpenProcess(0x0101, False, pid)  # SET_QUOTA | TERMINATE
        if not process:
            raise ct.WinError(ct.get_last_error())
        try:
            if not self._dll.AssignProcessToJobObject(self._handle, process):
                raise ct.WinError(ct.get_last_error())
        finally:
            self._dll.CloseHandle(process)

    def close(self) -> None:
        if self._handle:
            self._dll.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> WindowsJob:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
