"""Диспетчер процессов: полный список, действия, журнал закрытых."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, asdict
from typing import Deque, Dict, List, Optional

import psutil

from .core import priority_label


@dataclass
class ProcRow:
    pid: int
    name: str
    cpu: float = 0.0
    mem_mb: float = 0.0
    threads: int = 0
    status: str = ""
    priority: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ClosedEvent:
    pid: int
    name: str
    ts: float

    def to_dict(self) -> dict:
        d = asdict(self)
        d["time"] = time.strftime("%H:%M:%S", time.localtime(self.ts))
        return d


class TaskManager:
    """Полный список процессов системы + журнал закрытых процессов."""

    def __init__(self, ncpu: Optional[int] = None, journal_size: int = 100):
        self.ncpu = ncpu or (psutil.cpu_count(logical=True) or 1)
        self._known: Dict[int, psutil.Process] = {}
        self._last_names: Dict[int, str] = {}
        self.closed: Deque[ClosedEvent] = deque(maxlen=journal_size)
        self._lock = threading.Lock()
        psutil.cpu_percent(None)
        # прогрев: один проход, чтобы у CPU-счётчиков был базовый отсчёт
        for p in psutil.process_iter(["pid"]):
            try:
                self._known[p.info["pid"]] = p
            except Exception:
                continue

    def _safe(self, fn, default=None):
        try:
            return fn()
        except Exception:
            return default

    def poll(self) -> List[ProcRow]:
        rows: List[ProcRow] = []
        alive: Dict[int, str] = {}
        for p in psutil.process_iter(["pid", "name"]):
            pid = p.info.get("pid")
            name = p.info.get("name") or ""
            if pid is None or pid <= 0:
                continue
            alive[pid] = name
            proc = self._known.get(pid)
            if proc is None:
                try:
                    proc = psutil.Process(pid)
                except psutil.Error:
                    continue
                self._known[pid] = proc
            cpu = self._safe(lambda: proc.cpu_percent(None), 0.0) or 0.0
            mem = self._safe(lambda: proc.memory_info().rss / (1024 * 1024), 0.0) or 0.0
            threads = self._safe(proc.num_threads, 0) or 0
            status = self._safe(proc.status, "") or ""
            nice = self._safe(proc.nice, 0) or 0
            rows.append(ProcRow(pid=pid, name=name,
                                cpu=float(cpu) / max(self.ncpu, 1),
                                mem_mb=float(mem), threads=int(threads),
                                status=str(status), priority=priority_label(int(nice))))
        rows.sort(key=lambda r: (r.cpu, r.mem_mb), reverse=True)
        self._update_journal(alive)
        return rows

    def _update_journal(self, alive: Dict[int, str]) -> None:
        with self._lock:
            for pid, name in list(self._last_names.items()):
                if pid not in alive and not any(c.pid == pid and c.name == name for c in self.closed):
                    self.closed.appendleft(ClosedEvent(pid=pid, name=name, ts=time.time()))
            self._last_names = dict(alive)
            # удаляем хвосты, которых уже нет
            self._known = {pid: p for pid, p in self._known.items() if pid in alive}

    def closed_list(self) -> List[dict]:
        with self._lock:
            return [c.to_dict() for c in list(self.closed)]

    def pause(self, pid: int) -> str:
        return self._action(pid, "suspend", "приостановлен")

    def resume(self, pid: int) -> str:
        return self._action(pid, "resume", "возобновлён")

    def kill(self, pid: int) -> str:
        return self._action(pid, "kill", "завершён")

    def _action(self, pid: int, mode: str, label: str) -> str:
        proc = self._known.pop(pid, None) or self._get(pid)
        if proc is None:
            return "процесс не найден"
        name = self._safe(proc.name, "") or ""
        try:
            if mode == "kill":
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                return f"{name}: {label}"
            if mode == "pause":
                proc.suspend()
                return f"{name}: {label}"
            if mode == "resume":
                proc.resume()
                return f"{name}: {label}"
        except psutil.NoSuchProcess:
            return f"{name}: процесс уже закрыт"
        except psutil.AccessDenied:
            return f"{name}: нет прав"
        except Exception as exc:  # noqa: BLE001
            return f"{name}: ошибка ({exc})"
        return f"{name}: {label}"

    def _get(self, pid: int):
        try:
            return psutil.Process(pid)
        except psutil.Error:
            return None
