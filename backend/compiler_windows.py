"""Windows 编译器进程组。每次探测或体检独占一个匿名 Job Object。"""
from __future__ import annotations

import ctypes as ct
from contextlib import contextmanager
from ctypes import wintypes as wt
from typing import Iterator

CREATE_SUSPENDED = 0x00000004
_TH32CS_SNAPTHREAD = 0x00000004
_THREAD_SUSPEND_RESUME = 0x0002
_THREAD_QUERY_LIMITED_INFORMATION = 0x0800
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


class _ThreadEntry(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("usage", wt.DWORD), ("thread_id", wt.DWORD),
        ("owner_pid", wt.DWORD), ("base_priority", wt.LONG),
        ("delta_priority", wt.LONG), ("flags", wt.DWORD),
    ]


class _BasicLimits(ct.Structure):
    _fields_ = [
        ("process_time", ct.c_int64), ("job_time", ct.c_int64), ("flags", wt.DWORD),
        ("min_working_set", ct.c_size_t), ("max_working_set", ct.c_size_t),
        ("process_limit", wt.DWORD), ("affinity", ct.c_size_t),
        ("priority", wt.DWORD), ("scheduling_class", wt.DWORD),
    ]


class _ExtendedLimits(ct.Structure):
    _fields_ = [
        ("basic", _BasicLimits), ("io_counters", ct.c_uint64 * 6),
        ("process_memory", ct.c_size_t), ("job_memory", ct.c_size_t),
        ("peak_process_memory", ct.c_size_t), ("peak_job_memory", ct.c_size_t),
    ]


_kernel32 = ct.WinDLL("kernel32", use_last_error=True)


def _api(name, result, *args):
    func = getattr(_kernel32, name)
    func.argtypes, func.restype = args, result
    return func


_create_job = _api("CreateJobObjectW", wt.HANDLE, wt.LPVOID, wt.LPCWSTR)
_set_info = _api("SetInformationJobObject", wt.BOOL, wt.HANDLE, wt.INT, wt.LPVOID, wt.DWORD)
_assign = _api("AssignProcessToJobObject", wt.BOOL, wt.HANDLE, wt.HANDLE)
_open_process = _api("OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_snapshot = _api("CreateToolhelp32Snapshot", wt.HANDLE, wt.DWORD, wt.DWORD)
_first = _api("Thread32First", wt.BOOL, wt.HANDLE, ct.POINTER(_ThreadEntry))
_next = _api("Thread32Next", wt.BOOL, wt.HANDLE, ct.POINTER(_ThreadEntry))
_open_thread = _api("OpenThread", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_owner = _api("GetProcessIdOfThread", wt.DWORD, wt.HANDLE)
_resume = _api("ResumeThread", wt.DWORD, wt.HANDLE)
_close = _api("CloseHandle", wt.BOOL, wt.HANDLE)


@contextmanager
def _handle(value: int | None) -> Iterator[int]:
    if not value or value == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        yield value
    finally:
        _close(value)


def _resume_primary_thread(pid: int) -> None:
    # Popen 创建后已关闭初始线程句柄。只恢复本次挂起启动、尚未执行用户代码的编译器。
    with _handle(_snapshot(_TH32CS_SNAPTHREAD, 0)) as snapshot:
        entry = _ThreadEntry(size=ct.sizeof(_ThreadEntry))
        found = _first(snapshot, ct.byref(entry))
        while found:
            if entry.owner_pid == pid:
                access = _THREAD_SUSPEND_RESUME | _THREAD_QUERY_LIMITED_INFORMATION
                with _handle(_open_thread(access, False, entry.thread_id)) as thread:
                    if _owner(thread) != pid or _resume(thread) != 1:
                        raise OSError("无法恢复本次编译器的初始线程")
                    return
            entry.size = ct.sizeof(entry)
            found = _next(snapshot, ct.byref(entry))
    raise OSError("未找到本次编译器的初始线程")


@contextmanager
def compiler_job(pid: int) -> Iterator[None]:
    """入组后才恢复启动，避免短命包装进程在入组前派生子进程。"""
    with _handle(_create_job(None, None)) as job:
        limits = _ExtendedLimits()
        limits.basic.flags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _set_info(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ct.byref(limits), ct.sizeof(limits)):
            raise ct.WinError(ct.get_last_error())
        with _handle(_open_process(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)) as process:
            if not _assign(job, process):
                raise ct.WinError(ct.get_last_error())
        _resume_primary_thread(pid)
        yield  # 正常返回、超时、异常退出都会关闭组句柄，回收仍在运行的后代。
