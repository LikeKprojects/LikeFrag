from __future__ import annotations

import os
import time
from dataclasses import dataclass, asdict
from collections import deque
from typing import Dict, Iterable, List, Optional

import psutil

WITH_CONNECTIONS = True


def _safe(fn, default=None):
    try:
        return fn()
    except (psutil.Error, OSError, ValueError):
        return default


def is_target_name(name: str, filters: Iterable[str]) -> bool:
    """Discord.exe, DiscordPTB.exe, DiscordCanary.exe, ..."""
    if not name:
        return False
    low = name.lower()
    if not low.endswith(".exe"):
        return False
    return any(f in low for f in filters)


def classify(proc: psutil.Process) -> str:
    cmd = _safe(proc.cmdline, []) or []
    joined = " ".join(cmd).lower()
    if "--type=renderer" in joined:
        return "renderer"
    if "--type=gpu-process" in joined:
        return "gpu"
    if "--type=utility" in joined:
        if "audio" in joined or "voice" in joined:
            return "voice"
        return "utility"
    if "--type=crashpad-handler" in joined:
        return "crashpad"
    if not joined:
        return "main"
    return "main"


KIND_LABELS = {
    "main": "основной",
    "renderer": "рендер",
    "gpu": "графика",
    "utility": "служебный",
    "voice": "голос/аудио",
    "crashpad": "краш-хендлер",
    "process": "процесс",
}

PRIORITY_NAMES = {}


def _priority_names() -> Dict[int, str]:
    if PRIORITY_NAMES:
        return PRIORITY_NAMES
    mapping = {
        "IDLE_PRIORITY_CLASS": "Idle",
        "BELOW_NORMAL_PRIORITY_CLASS": "Below normal",
        "NORMAL_PRIORITY_CLASS": "Normal",
        "ABOVE_NORMAL_PRIORITY_CLASS": "Above normal",
        "HIGH_PRIORITY_CLASS": "High",
        "REALTIME_PRIORITY_CLASS": "Realtime",
    }
    for attr, label in mapping.items():
        value = getattr(psutil, attr, None)
        if value is not None:
            PRIORITY_NAMES[int(value)] = label
    return PRIORITY_NAMES


def priority_label(value: int) -> str:
    return _priority_names().get(int(value), str(value))


@dataclass
class ProcInfo:
    pid: int
    name: str
    kind: str
    cpu: float = 0.0
    mem_mb: float = 0.0
    threads: int = 0
    conns: int = -1
    priority: int = 0
    status: str = ""
    uptime_s: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["kind_label"] = KIND_LABELS.get(self.kind, self.kind)
        d["priority_label"] = priority_label(self.priority)
        return d


@dataclass
class Snapshot:
    ts: float
    running: bool
    system_cpu: float
    system_ram_percent: float
    total_ram_gb: float
    used_ram_gb: float
    procs: List[ProcInfo]
    targets: List[str]
    ncpu: int
    process_count: int
    top: List[ProcInfo]

    @property
    def cpu_total(self) -> float:
        """% от всей машины, а не от одного ядра."""
        if not self.ncpu:
            return 0.0
        return sum(p.cpu for p in self.procs) / self.ncpu

    @property
    def ram_mb(self) -> float:
        return sum(p.mem_mb for p in self.procs)

    @property
    def ram_percent(self) -> float:
        if not self.total_ram_gb:
            return 0.0
        return self.ram_mb / (self.total_ram_gb * 1024) * 100.0

    @property
    def load_score(self) -> int:
        """0..100: сколько машины реально съедает Discord/цель."""
        score = self.cpu_total + self.ram_percent
        return max(0, min(100, int(round(score))))

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "running": self.running,
            "system_cpu": round(self.system_cpu, 1),
            "system_ram_percent": round(self.system_ram_percent, 1),
            "total_ram_gb": round(self.total_ram_gb, 1),
            "used_ram_gb": round(self.used_ram_gb, 1),
            "ncpu": self.ncpu,
            "process_count": self.process_count,
            "targets": self.targets,
            "cpu_total": round(self.cpu_total, 2),
            "ram_mb": round(self.ram_mb, 1),
            "ram_percent": round(self.ram_percent, 2),
            "load_score": self.load_score,
            "procs": [p.to_dict() for p in self.procs],
            "top": [p.to_dict() for p in self.top],
        }


class Monitor:
    """Собирает метрики по цели (по умолчанию Discord) и по системе."""

    def __init__(self, filters: Optional[List[str]] = None, interval: float = 2.0):
        self.filters = [f.lower() for f in (filters or ["discord"])]
        self.interval = interval
        self._known: Dict[int, psutil.Process] = {}
        self.history: deque = deque(maxlen=180)
        self.history_ts: deque = deque(maxlen=180)
        self.ncpu = os.cpu_count() or 1
        self.last: Optional[Snapshot] = None
        self._vm = psutil.virtual_memory()
        # первый вызов cpu_percent всегда 0.0 — прогреваем счётчики
        psutil.cpu_percent(None)

    # ---------- sampling ----------

    def _proc(self, pid: int) -> Optional[psutil.Process]:
        p = self._known.get(pid)
        if p is not None:
            return p
        try:
            p = psutil.Process(pid)
        except psutil.Error:
            return None
        self._known[pid] = p
        return p

    def _collect(self, p: psutil.Process, with_conns: bool) -> Optional[ProcInfo]:
        try:
            name = p.name()
        except psutil.Error:
            return None
        cpu = _safe(lambda: p.cpu_percent(None), 0.0) or 0.0
        mem = _safe(lambda: p.memory_info().rss, 0) or 0
        threads = _safe(p.num_threads, 0) or 0
        prio = _safe(p.nice, 0) or 0
        status = _safe(p.status, "") or ""
        conns = -1
        if with_conns:
            try:
                conns = len(p.net_connections(kind="inet"))
            except AttributeError:
                try:
                    conns = len(p.connections(kind="inet"))
                except (psutil.Error, OSError):
                    conns = -1
            except (psutil.Error, OSError):
                conns = -1
        return ProcInfo(
            pid=p.pid,
            name=name,
            kind=classify(p),
            cpu=float(cpu),
            mem_mb=mem / (1024 * 1024),
            threads=int(threads),
            conns=conns,
            priority=int(prio),
            status=status,
            uptime_s=int(max(0, time.time() - (p.create_time() if _safe(p.create_time) else time.time()))),
        )

    def sample(self, with_conns: bool = True) -> Snapshot:
        vm = psutil.virtual_memory()
        sys_cpu = psutil.cpu_percent(None)
        procs: List[ProcInfo] = []
        targets: List[str] = []
        top_raw: List[ProcInfo] = []
        alive = set()

        for p in psutil.process_iter(["pid", "name"]):
            pid = p.info.get("pid")
            name = p.info.get("name") or ""
            if pid is None:
                continue
            alive.add(pid)
            proc = self._proc(pid)
            if proc is None:
                continue
            if is_target_name(name, self.filters):
                info = self._collect(proc, with_conns)
                if info is not None:
                    procs.append(info)
                    if info.name not in targets:
                        targets.append(info.name)
                continue
            if name.lower() in ("system idle process", "idle"):
                continue
            try:
                cpu = proc.cpu_percent(None) or 0.0
                mem = proc.memory_info().rss / (1024 * 1024)
            except (psutil.Error, OSError):
                continue
            if cpu <= 0.0 and mem <= 0.0:
                continue
            top_raw.append(ProcInfo(pid=pid, name=name, kind="process", cpu=float(cpu) / self.ncpu, mem_mb=float(mem)))

        for pid in list(self._known):
            if pid not in alive:
                self._known.pop(pid, None)

        top_raw.sort(key=lambda x: (x.cpu, x.mem_mb), reverse=True)
        top = top_raw[:10]

        procs.sort(key=lambda x: (x.cpu, x.mem_mb), reverse=True)
        snap = Snapshot(
            ts=time.time(),
            running=bool(procs),
            system_cpu=float(sys_cpu or 0.0),
            system_ram_percent=float(vm.percent),
            total_ram_gb=vm.total / (1024 ** 3),
            used_ram_gb=(vm.total - vm.available) / (1024 ** 3),
            procs=procs,
            targets=targets,
            ncpu=self.ncpu,
            process_count=len(alive),
            top=top,
        )
        self.last = snap
        self.history.append(snap.load_score)
        self.history_ts.append(snap.ts)
        return snap


def selftest(iterations: int = 2, out_path: Optional[str] = None) -> int:
    """Проверка логики без GUI: печатает и пишет отчёт в файл."""
    mon = Monitor(interval=0.5)
    lines: List[str] = []
    ok = True
    for i in range(iterations):
        snap = mon.sample()
        lines.append(
            f"шаг {i + 1}: система cpu={snap.system_cpu:.1f}% ram={snap.system_ram_percent:.1f}% "
            f"процессов={snap.process_count}"
        )
        lines.append(
            f"  цель: running={snap.running} имён={snap.targets} процессов={len(snap.procs)} "
            f"cpu_машины={snap.cpu_total:.2f}% ram={snap.ram_mb:.0f}MB ({snap.ram_percent:.2f}%) "
            f"score={snap.load_score}"
        )
        for p in snap.procs[:6]:
            lines.append(
                f"    pid={p.pid} {p.name} [{p.kind}] cpu={p.cpu:.1f}% ram={p.mem_mb:.0f}MB "
                f"threads={p.threads} conns={p.conns} prio={priority_label(p.priority)}"
            )
        if snap.ncpu <= 0 or snap.total_ram_gb <= 0:
            ok = False
        time.sleep(0.6)

    from . import cache, tuner, report  # локальный импорт, чтобы selftest был быстрым

    lines.append(report.describe_cache())
    lines.append(tuner.describe_targets())
    lines.append(report.describe_system())
    lines.append("OK" if ok else "FAIL")
    text = "\n".join(lines)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0 if ok else 1
