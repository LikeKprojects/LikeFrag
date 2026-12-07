from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

import psutil

from .core import Snapshot, priority_label

PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_POWER_THROTTLING = 4
POWER_THROTTLING_CURRENT_VERSION = 1
POWER_THROTTLING_EXECUTION_SPEED = 0x1

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _PowerThrottlingState(ctypes.Structure):
    _fields_ = [
        ("Version", wt.ULONG),
        ("ControlMask", wt.ULONG),
        ("StateMask", wt.ULONG),
    ]


_ORIGINAL: Dict[int, Tuple[int, Optional[bool]]] = {}

_BELOW_NORMAL = getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
_NORMAL = getattr(psutil, "NORMAL_PRIORITY_CLASS", 0x00000020)


@dataclass
class ActionResult:
    pid: int
    name: str
    ok: bool
    detail: str


def _open(pid: int, access: int) -> Optional[int]:
    handle = kernel32.OpenProcess(access, False, pid)
    return handle or None


def _close(handle: int) -> None:
    try:
        kernel32.CloseHandle(handle)
    except Exception:
        pass


def set_efficiency_mode(pid: int, enable: bool) -> Tuple[bool, str]:
    """Windows 11/10 EcoQoS: снижает частоту CPU для процесса."""
    handle = _open(pid, PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        return False, f"нет доступа (код {ctypes.get_last_error()})"
    try:
        state = _PowerThrottlingState()
        state.Version = POWER_THROTTLING_CURRENT_VERSION
        state.ControlMask = POWER_THROTTLING_EXECUTION_SPEED
        state.StateMask = POWER_THROTTLING_EXECUTION_SPEED if enable else 0
        fn = kernel32.SetProcessInformation
        fn.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        ok = fn(handle, PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state))
        if ok:
            return True, "эко-режим включён" if enable else "эко-режим выключен"
        return False, f"отказ системы (код {ctypes.get_last_error()})"
    finally:
        _close(handle)


def efficiency_mode_enabled(pid: int) -> Optional[bool]:
    handle = _open(pid, PROCESS_QUERY_LIMITED_INFORMATION)
    if not handle:
        return None
    try:
        state = _PowerThrottlingState()
        size = wt.DWORD(ctypes.sizeof(state))
        fn = kernel32.GetProcessInformation
        fn.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        ok = fn(handle, PROCESS_POWER_THROTTLING, ctypes.byref(state), wt.DWORD(ctypes.sizeof(state)))
        if not ok:
            return None
        return bool(state.StateMask & POWER_THROTTLING_EXECUTION_SPEED)
    finally:
        _close(handle)


def set_priority(pid: int, value: int) -> Tuple[bool, str]:
    try:
        proc = psutil.Process(pid)
        proc.nice(value)
        return True, f"приоритет: {priority_label(value)}"
    except psutil.NoSuchProcess:
        return False, "процесс закрылся"
    except psutil.AccessDenied:
        return False, "нет прав (нужен запуск от того же пользователя)"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _apply(snap: Snapshot, pids: Optional[Iterable[int]], priority: int,
           eco: Optional[bool], label: str) -> List[ActionResult]:
    wanted = set(pids) if pids is not None else None
    results: List[ActionResult] = []
    for proc in snap.procs:
        if wanted is not None and proc.pid not in wanted:
            continue
        detail: List[str] = []
        ok = True
        if priority is not None:
            good, msg = set_priority(proc.pid, priority)
            ok = ok and good
            detail.append(msg)
        if eco is not None:
            good, msg = set_efficiency_mode(proc.pid, eco)
            if not good:
                ok = False
            detail.append(msg)
        results.append(ActionResult(proc.pid, proc.name, ok, "; ".join(detail) or label))
    if not results:
        results.append(ActionResult(0, "—", False, "целевые процессы не найдены"))
    return results


def optimize(snap: Snapshot, aggressive: bool = False) -> List[ActionResult]:
    """Снижает приоритет зрячим процессам Discord и включает эко-режим."""
    heavy = [p for p in snap.procs if p.kind in ("renderer", "gpu", "utility", "crashpad")]
    if aggressive:
        heavy = [p for p in snap.procs if p.kind != "voice"]
    if not heavy:
        return [ActionResult(0, "—", False, "нет процессов, которые стоит трогать")]
    for p in heavy:
        _ORIGINAL.setdefault(p.pid, (p.priority, efficiency_mode_enabled(p.pid)))
    return _apply(snap, [p.pid for p in heavy], _BELOW_NORMAL, True, "оптимизировано")


def undo(snap: Snapshot) -> List[ActionResult]:
    results: List[ActionResult] = []
    for proc in snap.procs:
        original = _ORIGINAL.pop(proc.pid, (_NORMAL, False))
        prio, eco = original
        detail: List[str] = []
        ok = True
        good, msg = set_priority(proc.pid, prio)
        ok = ok and good
        detail.append(msg)
        good, msg = set_efficiency_mode(proc.pid, bool(eco))
        if not good and eco is not None:
            ok = False
        detail.append(msg)
        results.append(ActionResult(proc.pid, proc.name, ok, "; ".join(detail)))
    _ORIGINAL.clear()
    if not results:
        results.append(ActionResult(0, "—", False, "целевые процессы не найдены"))
    return results


def describe_targets() -> str:
    rows = []
    for p in psutil.process_iter(["pid", "name", "nice"]):
        name = p.info.get("name") or ""
        if not name.lower().startswith("discord") or not name.lower().endswith(".exe"):
            continue
        prio = p.info.get("nice") or 0
        eco = efficiency_mode_enabled(p.info["pid"])
        eco_label = "вкл" if eco else ("выкл" if eco is False else "н/д")
        rows.append(f"  pid={p.info['pid']} {name} приоритет={priority_label(prio)} эко={eco_label}")
    if not rows:
        return "Discord: не запущен"
    return "Discord процессы:\n" + "\n".join(rows)
