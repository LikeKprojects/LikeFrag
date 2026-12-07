from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

TARGETS: List[Tuple[str, str]] = [
    ("Discord", "discord"),
    ("Discord PTB", "discordptb"),
    ("Discord Canary", "discordcanary"),
    ("Discord Development", "discorddevelopment"),
]

CACHE_SUBDIRS = [
    "Cache",
    "Code Cache",
    "GPUCache",
    "DawnCache",
    "ShaderCache",
    os.path.join("Crashpad", "reports"),
    "logs",
]


@dataclass
class CacheEntry:
    label: str
    path: str
    size: int = 0
    files: int = 0
    exists: bool = False


def _appdata() -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base)
    return Path.home() / "AppData" / "Roaming"


def discord_roots() -> List[Tuple[str, Path]]:
    root = _appdata()
    out: List[Tuple[str, Path]] = []
    for label, folder in TARGETS:
        p = root / folder
        if p.is_dir():
            out.append((label, p))
    return out


def scan(roots: List[Tuple[str, Path]] | None = None) -> List[CacheEntry]:
    roots = roots if roots is not None else discord_roots()
    entries: List[CacheEntry] = []
    for label, base in roots:
        for sub in CACHE_SUBDIRS:
            path = base / sub
            if not path.is_dir():
                continue
            size, files = dir_size(path)
            entries.append(CacheEntry(label=f"{label} / {Path(sub).name}", path=str(path), size=size, files=files, exists=True))
    entries.sort(key=lambda e: e.size, reverse=True)
    return entries


def dir_size(path: Path | str, limit_files: int = 200000) -> Tuple[int, int]:
    total = 0
    count = 0
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for item in it:
                    try:
                        if item.is_dir(follow_symlinks=False):
                            stack.append(item.path)
                        elif item.is_file(follow_symlinks=False):
                            total += item.stat(follow_symlinks=False).st_size
                            count += 1
                            if count >= limit_files:
                                return total, count
                    except OSError:
                        continue
        except OSError:
            continue
    return total, count


def clean(entries: List[CacheEntry], dry_run: bool = False) -> Dict[str, int]:
    """Удаляет содержимое папок кэша, сами папки оставляет. Занятые файлы пропускает."""
    freed = 0
    removed = 0
    failed = 0
    for entry in entries:
        path = Path(entry.path)
        if not path.is_dir():
            continue
        for item in path.iterdir():
            try:
                if item.is_dir():
                    size, _ = dir_size(item, limit_files=50000)
                    if not dry_run:
                        shutil.rmtree(item, ignore_errors=False)
                    freed += size
                    removed += 1
                else:
                    size = item.stat().st_size
                    if not dry_run:
                        item.unlink()
                    freed += size
                    removed += 1
            except (OSError, shutil.Error):
                failed += 1
    return {"freed": freed, "removed": removed, "failed": failed}


def human_size(num: float) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if abs(num) < 1024.0 or unit == "ГБ":
            return f"{num:.0f} {unit}" if unit == "Б" else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} ГБ"


def cache_rows() -> List[dict]:
    return [
        {"label": e.label, "path": e.path, "size": e.size, "files": e.files, "size_human": human_size(e.size)}
        for e in scan()
    ]
