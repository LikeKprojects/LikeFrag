from __future__ import annotations

import csv
import json
import os
import platform
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

import psutil

from . import cache
from .core import Snapshot, KIND_LABELS
from .version import APP_NAME, __version__


def reports_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME / "reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_csv() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME / "history.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class History:
    """Пишет строку метрик в CSV, чтобы можно было смотреть динамику."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else default_csv()
        self._ensure()

    def _ensure(self) -> None:
        if self.path.exists():
            return
        with self.path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(["время", "цель_запущена", "cpu_цели_%", "ram_цели_МБ", "score", "cpu_системы_%", "ram_системы_%"])

    def write(self, snap: Snapshot) -> None:
        with self.path.open("a", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow([
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snap.ts)),
                "да" if snap.running else "нет",
                f"{snap.cpu_total:.2f}",
                f"{snap.ram_mb:.1f}",
                snap.load_score,
                f"{snap.system_cpu:.1f}",
                f"{snap.system_ram_percent:.1f}",
            ])

    def tail(self, rows: int = 200) -> List[dict]:
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh, delimiter=";")
            data = list(reader)
        return data[-rows:]


@dataclass
class Baseline:
    label: str
    cpu: List[float] = field(default_factory=list)
    ram: List[float] = field(default_factory=list)
    score: List[int] = field(default_factory=list)

    def add(self, snap: Snapshot) -> None:
        self.cpu.append(snap.cpu_total)
        self.ram.append(snap.ram_mb)
        self.score.append(snap.load_score)

    @property
    def ready(self) -> bool:
        return len(self.cpu) >= 2

    def avg(self) -> Dict[str, float]:
        if not self.cpu:
            return {"cpu": 0.0, "ram": 0.0, "score": 0.0}
        return {
            "cpu": sum(self.cpu) / len(self.cpu),
            "ram": sum(self.ram) / len(self.ram),
            "score": sum(self.score) / len(self.score),
        }


def compare(before: Dict[str, float], after: Dict[str, float]) -> Dict[str, float]:
    out = {}
    for key in ("cpu", "ram", "score"):
        b = before.get(key, 0.0) or 0.0
        a = after.get(key, 0.0) or 0.0
        out[f"{key}_before"] = b
        out[f"{key}_after"] = a
        out[f"{key}_delta"] = a - b
        out[f"{key}_percent"] = (a - b) / b * 100.0 if b else 0.0
    return out


def summary_text(snap: Snapshot) -> str:
    lines = [
        f"{APP_NAME} {__version__} — отчёт {time.strftime('%d.%m.%Y %H:%M:%S')}",
        "",
        f"Цель: {', '.join(snap.targets) if snap.targets else 'не запущена'}",
        f"Процессов цели: {len(snap.procs)}",
        f"CPU цели: {snap.cpu_total:.2f}% от всей машины ({snap.ncpu} потоков CPU)",
        f"Память цели: {snap.ram_mb:.0f} МБ ({snap.ram_percent:.2f}% ОЗУ)",
        f"Индекс нагрузки: {snap.load_score}/100",
        f"Система: CPU {snap.system_cpu:.1f}%, ОЗУ {snap.used_ram_gb:.1f}/{snap.total_ram_gb:.1f} ГБ ({snap.system_ram_percent:.0f}%)",
        "",
        "Процессы цели:",
    ]
    for p in snap.procs:
        lines.append(
            f"  {p.pid:>6}  {p.name:<18} {KIND_LABELS.get(p.kind, p.kind):<12} "
            f"{p.cpu:6.1f}% CPU  {p.mem_mb:8.0f} МБ  потоков {p.threads:<3} "
            f"сокетов {p.conns}  {cache.human_size(p.mem_mb * 1024 * 1024)}"
        )
    lines.append("")
    lines.append("Кэш Discord:")
    total = 0
    for row in cache.cache_rows():
        total += row["size"]
        lines.append(f"  {row['label']:<26} {row['size_human']:>10}  {row['files']} файлов")
    lines.append(f"  Итого кэша: {cache.human_size(total)}")
    lines.append("")
    lines.append(describe_system())
    return "\n".join(lines)


def describe_system() -> str:
    vm = psutil.virtual_memory()
    try:
        freq = psutil.cpu_freq()
        ghz = f"{freq.max / 1000:.2f} ГГц" if freq else "н/д"
    except Exception:
        ghz = "н/д"
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return "\n".join([
        "Система:",
        f"  ОС: {platform.system()} {platform.release()} ({platform.version()})",
        f"  CPU: {platform.processor() or 'н/д'}, {psutil.cpu_count(logical=True)} логических, {ghz}",
        f"  ОЗУ: {vm.total / 1024**3:.1f} ГБ, свободно {vm.available / 1024**3:.1f} ГБ",
        f"  Диск {os.environ.get('SystemDrive', 'C:')}: свободно {disk.free / 1024**3:.1f} из {disk.total / 1024**3:.1f} ГБ",
        f"  Python: {platform.python_version()}, psutil: {psutil.__version__}",
    ])


def describe_cache() -> str:
    rows = cache.cache_rows()
    if not rows:
        return "Кэш Discord: не найден"
    total = sum(r["size"] for r in rows)
    body = "\n".join(f"  {r['label']}: {r['size_human']} ({r['files']} файлов)" for r in rows)
    return f"Кэш Discord (всего {cache.human_size(total)}):\n{body}"


def save_report(snap: Snapshot) -> Dict[str, str]:
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    base = reports_dir()
    txt = base / f"likefrag-{stamp}.txt"
    js = base / f"likefrag-{stamp}.json"
    txt.write_text(summary_text(snap), encoding="utf-8")
    js.write_text(json.dumps(snap.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return {"txt": str(txt), "json": str(js)}
