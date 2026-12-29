from __future__ import annotations

import json
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from . import cache, report, taskmgr, tuner, web
from .core import Monitor, KIND_LABELS, priority_label
from .taskmgr import TaskManager
from .version import APP_NAME, APP_TAGLINE, __version__

BG = "#0b1020"
CARD = "#151b2e"
LINE = "#232c45"
TEXT = "#e8ecf8"
DIM = "#8b96b5"
ACCENT = "#8ef17a"
WARN = "#ffb84d"
BAD = "#ff6b6b"


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME, "settings.json")


def _srt(secs: float) -> str:
    secs = int(secs)
    if secs < 60:
        return f"{secs} с"
    m, s = divmod(secs, 60)
    if m < 60:
        return f"{m} мин {s} с"
    h, m = divmod(m, 60)
    return f"{h} ч {m} мин"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.interval = 2.0
        self._load_settings()

        self.mon = Monitor(interval=self.interval)
        self.taskmgr = TaskManager(self.mon.ncpu)
        self.snap = None
        self._tasks_ts = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.web = web.Dashboard(self._api_provider, port=8765)
        self.history_writer = report.History()

        self._icon = None
        self._delta: Optional[Dict] = None
        self.card_labels: Dict[str, tk.Label] = {}
        self.card_sub: Dict[str, tk.Label] = {}
        self._cache_ts = 0.0

        self._build()
        self.log(f"{APP_NAME} {__version__} запущен")
        self.worker = threading.Thread(target=self._loop, name="likefrag-metrics", daemon=True)
        self.worker.start()

        if self.settings.get("autostart_web"):
            self.toggle_web(start=True, quiet=True)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(400, self._refresh)

    # ---------------- io / state ----------------

    def _load_settings(self) -> None:
        try:
            with open(settings_path(), "r", encoding="utf-8-sig") as fh:
                self.settings = json.load(fh)
        except Exception:
            self.settings = {}
        self.interval = float(self.settings.get("interval", 2.0))

    def _save_settings(self) -> None:
        try:
            os.makedirs(os.path.dirname(settings_path()), exist_ok=True)
            with open(settings_path(), "w", encoding="utf-8") as fh:
                json.dump(self.settings, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _on_close(self) -> None:
        self._stop.set()
        self._save_settings()
        try:
            self.web.stop()
        except Exception:
            pass
        self.root.destroy()

    # ---------------- worker ----------------

    def _loop(self) -> None:
        history = report.History()
        while not self._stop.is_set():
            try:
                snap = self.mon.sample()
                rows = self.taskmgr.poll()
                with self._lock:
                    self.snap = snap
                    self._tasks_rows = rows
                if snap.running:
                    history.write(snap)
                self._maybe_delta(snap)
            except Exception as exc:  # noqa: BLE001
                self._thread_log(f"ошибка сбора: {exc}")
            self._stop.wait(self.interval)

    def _thread_log(self, msg: str) -> None:
        def push():
            self.log(msg)
        try:
            self.root.after(0, push)
        except Exception:
            pass

    def get_snap(self):
        with self._lock:
            return self.snap

    def _api_provider(self) -> dict:
        snap = self.get_snap()
        closed = self.taskmgr.closed_list()[:20]
        if snap is None:
            return {"running": False, "history": [], "procs": [], "top": [], "targets": [], "load_score": 0,
                    "tasks": [], "closed": closed}
        d = snap.to_dict()
        d["history"] = list(self.mon.history)
        with self._lock:
            rows = list(self._tasks_rows)
        d["tasks"] = [{"name": r.name, "pid": r.pid, "cpu": round(r.cpu, 1), "mem_mb": round(r.mem_mb, 1),
                       "threads": r.threads} for r in rows[:15]]
        d["closed"] = closed
        return d

    # ---------------- ui build ----------------

    def _build(self) -> None:
        self.root.title(f"{APP_NAME} — {APP_TAGLINE}")
        self.root.configure(bg=BG)
        self.root.geometry("1200x800")
        self.root.minsize(1040, 700)
        try:
            ico = os.path.join(os.path.dirname(__file__), "assets", "likefrag.ico")
            if os.path.exists(ico):
                self.root.iconbitmap(ico)
        except Exception:
            pass

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Card.TFrame", background=CARD)
        style.map(".", background=[("active", CARD)])
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                        borderwidth=0, rowheight=24, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", background="#10152a", foreground=DIM,
                        borderwidth=0, font=("Segoe UI", 9, "bold"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background="#10152a", foreground=DIM, padding=[12, 6],
                        font=("Segoe UI", 9))
        style.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", ACCENT)])
        style.configure("Accent.TButton", background="#1b5f3a", foreground=TEXT, padding=[10, 6])
        style.map("Accent.TButton", background=[("active", "#247a49")])
        style.configure("Vertical.TScrollbar", background="#1c2338", troughcolor=BG, bordercolor=BG, arrowcolor=DIM)
        style.configure("TButton", background="#1c2338", foreground=TEXT, padding=[10, 6])
        style.map("TButton", background=[("active", "#262f4d")])

        # header
        header = tk.Frame(self.root, bg=BG, padx=16, pady=10)
        header.pack(fill="x")
        tk.Label(header, text=APP_NAME, bg=BG, fg=ACCENT, font=("Segoe UI", 20, "bold")).pack(side="left")
        right = tk.Frame(header, bg=BG)
        right.pack(side="right")
        self.lbl_status = tk.Label(right, text="сбор данных…", bg=BG, fg=DIM, font=("Segoe UI", 10))
        self.lbl_status.pack(side="left", padx=(0, 14))
        buttons = [
            ("Замер до/после", self.action_delta),
            ("Оптимизировать", self.action_optimize),
            ("Сбросить", self.action_undo),
            ("Очистить кэш", self.action_cache),
            ("Отчёт", self.action_report),
            ("Панель на телефон", self.action_web),
        ]
        for text, cmd in buttons:
            ttk.Button(right, text=text, command=cmd, style="TButton").pack(side="left", padx=3)

        # body
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(2, 6))
        self.left = tk.Frame(body, bg=BG, width=360)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        self._cards()
        self._actions()

        nb = ttk.Notebook(body)
        self._nb = nb
        nb.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.tab_procs = self._build_procs(nb)
        self.tab_tasks = self._build_tasks(nb)
        self.tab_cache = self._build_cache(nb)
        self.tab_sys = self._build_sys(nb)
        self.tab_log = self._build_log(nb)
        self.tab_help = self._build_help(nb)
        nb.add(self.tab_procs[1], text="  Процессы  ")
        nb.add(self.tab_tasks[1], text="  Диспетчер  ")
        nb.add(self.tab_cache[1], text="  Кэш  ")
        nb.add(self.tab_sys[1], text="  Система  ")
        nb.add(self.tab_log[1], text="  Журнал  ")
        nb.add(self.tab_help[1], text="  Справка  ")

        # status bar
        bar = tk.Frame(self.root, bg="#0d1322", height=22)
        bar.pack(fill="x")
        self.lbl_bar = tk.Label(bar, text="", bg="#0d1322", fg=DIM, anchor="w", padx=14, font=("Segoe UI", 9))
        self.lbl_bar.pack(fill="x")

    def _cards(self) -> None:
        p = tk.Frame(self.left, bg=BG)
        p.pack(fill="x")
        self._card(p, "Индекс нагрузки (цель)", "score", "–")
        self._card(p, "CPU цели", "cpu", "–")
        self._card(p, "Память цели", "ram", "–")
        self._card(p, "Система", "sys", "–")
        # sparkline
        sc = tk.Frame(p, bg=CARD)
        sc.pack(fill="x", pady=(10, 0))
        tk.Label(sc, text="Динамика нагрузки, 0–100", bg=CARD, fg=DIM, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        self.spark = tk.Canvas(sc, bg=CARD, height=58, highlightthickness=0)
        self.spark.pack(fill="x", padx=10, pady=(0, 8))
        self.spark.bind("<Configure>", lambda e: self._draw_spark())

    def _card(self, parent, title, key, value) -> None:
        c = tk.Frame(parent, bg=CARD)
        c.pack(fill="x", pady=(8, 0))
        tk.Label(c, text=title, bg=CARD, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=14, pady=(9, 0))
        self.card_labels[key] = tk.Label(c, text=value, bg=CARD, fg=TEXT, font=("Segoe UI", 21, "bold"))
        self.card_labels[key].pack(anchor="w", padx=14, pady=(0, 0))
        self.card_sub[key] = tk.Label(c, text="", bg=CARD, fg=DIM, font=("Segoe UI", 9))
        self.card_sub[key].pack(anchor="w", padx=14, pady=(0, 8))

    def _actions(self) -> None:
        tk.Label(self.left, text="Индекс = доля CPU + доля ОЗУ,\nкоторые забирает Discord.",
                 bg=BG, fg=DIM, justify="left", font=("Segoe UI", 9)).pack(anchor="w", padx=4, pady=(10, 0))

    def _build_procs(self, nb):
        frame = ttk.Frame(nb)
        cols = ("pid", "name", "kind", "cpu", "ram", "threads", "conns", "prio")
        tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="extended")
        heads = [("pid", "PID", 60), ("name", "Процесс", 170), ("kind", "Роль", 90),
                 ("cpu", "CPU %", 70), ("ram", "Память", 90), ("threads", "Потоки", 60),
                 ("conns", "Сокеты", 60), ("prio", "Приоритет", 110)]
        for col, title, width in heads:
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="e" if col in ("cpu", "ram", "threads", "conns", "pid") else "w", stretch=col in ("name",))
        tree.tag_configure("main", background="#2a2105")
        vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        tree.bind("<Double-1>", self._proc_refresh)
        self._selected = set()
        return tree, frame

    def _build_tasks(self, nb):
        frame = ttk.Frame(nb)
        bar = tk.Frame(frame, bg=BG)
        bar.pack(fill="x", padx=6, pady=(6, 2))
        tk.Label(bar, text="Поиск:", bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(side="left")
        self.tasks_filter = tk.StringVar(value="")
        entry = tk.Entry(bar, textvariable=self.tasks_filter, bg=CARD, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=("Segoe UI", 9), width=22)
        entry.pack(side="left", padx=(6, 10))
        self.tasks_filter.trace_add("write", lambda *_: self._update_tasks())
        for text, cmd in (("Пауза", lambda: self._tasks_action("pause")),
                          ("Продолжить", lambda: self._tasks_action("resume")),
                          ("Завершить", lambda: self._tasks_action("kill"))):
            ttk.Button(bar, text=text, command=cmd, style="TButton").pack(side="left", padx=2)
        tk.Label(bar, text="выберите процесс в списке", bg=BG, fg=DIM,
                 font=("Segoe UI", 8)).pack(side="right", padx=6)

        pane = ttk.Panedwindow(frame, orient="vertical")
        pane.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        top = ttk.Frame(pane)
        cols = ("pid", "name", "cpu", "ram", "threads", "status", "prio")
        tree = ttk.Treeview(top, columns=cols, show="headings", selectmode="extended")
        heads = [("pid", "PID", 60), ("name", "Процесс", 200), ("cpu", "CPU %", 64),
                 ("ram", "Память, МБ", 86), ("threads", "Потоки", 56),
                 ("status", "Статус", 80), ("prio", "Приоритет", 96)]
        for col, title, width in heads:
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="e" if col in ("cpu", "ram", "threads", "pid") else "w",
                        stretch=col in ("name",))
        vs = ttk.Scrollbar(top, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        pane.add(top, weight=3)

        bottom = ttk.Frame(pane)
        tk.Label(bottom, text="Журнал закрытых процессов", bg=BG, fg=DIM,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=6, pady=(6, 2))
        jtext = tk.Text(bottom, bg=CARD, fg=TEXT, height=7, wrap="none", font=("Consolas", 9),
                        borderwidth=0, padx=10, pady=6)
        jvs = ttk.Scrollbar(bottom, orient="vertical", command=jtext.yview)
        jtext.configure(yscrollcommand=jvs.set)
        jtext.pack(side="left", fill="both", expand=True)
        jvs.pack(side="right", fill="y")
        jtext.config(state="disabled")
        pane.add(bottom, weight=1)

        self._tasks_tree = tree
        self._tasks_journal = jtext
        self._tasks_rows: List[taskmgr.ProcRow] = []
        self._journal_lines: List[str] = []
        return tree, frame

    def _build_cache(self, nb):
        frame = ttk.Frame(nb)
        cols = ("label", "size", "files", "path")
        tree = ttk.Treeview(frame, columns=cols, show="headings")
        for col, title, width in [("label", "Что", 200), ("size", "Размер", 110), ("files", "Файлов", 80), ("path", "Путь", 420)]:
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="w", stretch=col in ("path",))
        vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        tree.bind("<Double-1>", self._refresh_cache_from_tree)
        self._cache_tree = tree
        self.lbl_cache_total = tk.Label(frame, text="", bg=BG, fg=DIM)
        self.lbl_cache_total.pack(pady=6)
        return tree, frame

    def _build_sys(self, nb):
        frame = ttk.Frame(nb)
        text = tk.Text(frame, bg=CARD, fg=TEXT, wrap="word", font=("Consolas", 10), borderwidth=0, padx=14, pady=10)
        vs = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vs.set)
        text.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        text.config(state="disabled")
        self._sys_text = text
        self._sys_mtime = 0.0
        return text, frame

    def _build_log(self, nb):
        frame = ttk.Frame(nb)
        text = tk.Text(frame, bg=CARD, fg=TEXT, wrap="word", font=("Consolas", 10), borderwidth=0, padx=14, pady=10)
        vs = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vs.set)
        text.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        text.config(state="disabled")
        self._log_text = text
        return text, frame

    def _build_help(self, nb):
        frame = ttk.Frame(nb)
        text = tk.Text(frame, bg=CARD, fg=TEXT, wrap="word", font=("Segoe UI", 10), borderwidth=0,
                       padx=16, pady=12, spacing1=2, spacing3=6)
        vs = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vs.set)
        text.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        text.tag_configure("h", foreground=ACCENT, font=("Segoe UI", 11, "bold"), spacing1=10, spacing3=4)
        text.tag_configure("d", foreground=DIM)
        blocks = [
            ("h", "LikeFrag — что он делает"),
            ("d", "Мониторинг нагрузки Discord на Windows: кто ест CPU, память и сокеты, и как сделать легче."),
            ("h", "Мониторинг"),
            ("", "Показывает каждый процесс Discord: роль (рендер, графика, голос, служебный), CPU, память, потоки, число сетевых сокетов."),
            ("", "Индекс нагрузки 0–100 — это доля CPU всей машины плюс доля оперативной памяти, которую занимает цель."),
            ("", "История пишется в CSV: %APPDATA%\\LikeFrag\\history.csv"),
            ("h", "Оптимизация"),
            ("", "«Оптимизировать» ставит приоритет Below normal и включает эко-режим Windows (EcoQoS) для GPU, рендера и служебных процессов. Основной процесс и голос не трогаются, чтобы не ломать интерфейс и связь."),
            ("", "«Сбросить» возвращает приоритет Normal и выключает эко-режим."),
            ("", "«Замер до/после»: 8 секунд базового замера, затем оптимизация и 12 секунд замера. Разница показывается в окне и сохраняется в reports\\last-delta.json."),
            ("h", "Диспетчер процессов"),
            ("", "Вкладка «Диспетчер» показывает все процессы системы: PID, имя, CPU, память, потоки, статус и приоритет. Поиск фильтрует список по имени или PID."),
            ("", "Выберите процессы в таблице и нажмите «Пауза» (приостановить), «Продолжить» (возобновить) или «Завершить» (закрыть). Завершение спрашивает подтверждение. LikeFrag не завершает сам себя."),
            ("", "Журнал закрытых процессов внизу вкладки показывает, какие процессы исчезли и во сколько это произошло. Он ведётся с момента запуска LikeFrag."),
            ("", "Если процесс нельзя остановить или завершить, чаще всего он запущен от другого пользователя или от администратора — запустите LikeFrag тоже от администратора."),
            ("h", "Кэш"),
            ("", "Сканирует Cache, Code Cache, GPUCache, ShaderCache, DawnCache и логи. Удаляется только содержимое этих папок, сами папки остаются. Занятые файлы пропускаются."),
            ("h", "Панель на телефон"),
            ("", "Локальный веб-сервер на порту 8765, только чтение: телефон в той же Wi-Fi открывает адрес и видит те же графики. Windows может один раз спросить разрешение брандмауэра."),
            ("h", "Отчёты"),
            ("", "«Отчёт» сохраняет txt и json в %APPDATA%\\LikeFrag\\reports. Там же лежит CSV истории."),
            ("h", "Ограничения"),
            ("", "Только Windows: приоритеты и эко-режим — это Win32 API."),
            ("", "LikeFrag не работает с аккаунтом Discord: не читает токены, не отправляет сообщения, не автоматизирует действия за вас."),
            ("", "Действия с процессами проходят, если Discord запущен от того же пользователя. Если Discord запущен от администратора, запустите LikeFrag тоже от администратора."),
        ]
        for tag, line in blocks:
            text.insert("end", line + "\n", tag or ())
        text.config(state="disabled")
        return text, frame

    # ---------------- refresh ----------------

    def _refresh(self) -> None:
        snap = self.get_snap()
        if snap is not None:
            self._update_cards(snap)
            self._update_procs(snap)
            self._update_tasks()
            self._draw_spark()
            if time.time() - self._cache_ts > 20:
                self._cache_ts = time.time()
                self._cache_refresh()
            try:
                if self._nb.index(self._nb.select()) == 3:
                    self._sys_thread_refresh()
            except tk.TclError:
                pass
        self.root.after(1000, self._refresh)

    def _sys_thread_refresh(self) -> None:
        snap = self.get_snap()
        if snap is not None and snap.ts > self._sys_mtime:
            self._sys_mtime = snap.ts
            self._set_text(self._sys_text, report.describe_system())

    def _set_text(self, widget: tk.Text, content: str) -> None:
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.config(state="disabled")

    def _update_cards(self, snap) -> None:
        score = snap.load_score
        self.card_labels["score"].config(text=f"{score}", fg=ACCENT if score < 50 else (WARN if score < 75 else BAD))
        self.card_sub["score"].config(text=f"из 100 · {snap.cpu_total:.1f}% CPU + {snap.ram_percent:.1f}% ОЗУ")
        self.card_labels["cpu"].config(text=f"{snap.cpu_total:.1f} %")
        self.card_sub["cpu"].config(text=f"от всей машины · {snap.ncpu} потоков CPU")
        self.card_labels["ram"].config(text=f"{snap.ram_mb:,.0f} МБ")
        self.card_sub["ram"].config(text=f"{snap.ram_percent:.1f}% оперативной памяти · {len(snap.procs)} пр.")
        self.card_labels["sys"].config(text=f"{snap.system_cpu:.0f} %")
        self.card_sub["sys"].config(text=f"CPU системы · ОЗУ {snap.used_ram_gb:.1f}/{snap.total_ram_gb:.1f} ГБ")
        state = ("цель: " + ", ".join(snap.targets) + f" · {len(snap.procs)} пр.") if snap.running else "цель не запущена · системный монитор"
        self.lbl_status.config(text=f"{state} · обновление {self.interval:.0f} с",
                               fg=ACCENT if snap.running else DIM)
        self.lbl_bar.config(text=f"Система: CPU {snap.system_cpu:.1f}% · ОЗУ {snap.used_ram_gb:.1f}/{snap.total_ram_gb:.1f} ГБ · процессов {snap.process_count}"
                             + (f" · Панель: {self.web.url()}" if self.web.running else ""))

    def _update_procs(self, snap) -> None:
        tree = self.tab_procs[0]
        wanted = {str(p.pid) for p in snap.procs}
        existing = set(tree.get_children())
        if wanted != existing:
            tree.delete(*existing)
            for p in snap.procs:
                tree.insert("", "end", iid=str(p.pid), values=self._proc_row(p),
                            tags=("main",) if p.kind == "main" else ())
            return
        for p in snap.procs:
            tree.item(str(p.pid), values=self._proc_row(p))

    def _proc_row(self, p):
        return (p.pid, p.name, KIND_LABELS.get(p.kind, p.kind), f"{p.cpu:.1f}", f"{p.mem_mb:,.0f}",
                p.threads, "–" if p.conns < 0 else p.conns, priority_label(p.priority))

    def _draw_spark(self) -> None:
        canvas = self.spark
        w = max(canvas.winfo_width(), 40)
        h = canvas.winfo_height()
        canvas.delete("all")
        hist = list(self.mon.history)
        if len(hist) < 2 or w < 20:
            return
        step = w / (len(hist) - 1)
        maxv = max(max(hist), 10)
        pts = [(i * step, h - 3 - (v / maxv) * (h - 8)) for i, v in enumerate(hist)]
        flat = [c for pt in pts for c in pt]
        canvas.create_polygon(*flat, w, h, 0, h, fill="#16281b", outline="")
        canvas.create_line(*flat, fill=ACCENT, width=2)

    def _update_tasks(self) -> None:
        tree = getattr(self, "_tasks_tree", None)
        if tree is None:
            return
        needle = (self.tasks_filter.get() or "").strip().lower()
        with self._lock:
            rows = list(self._tasks_rows)
        if needle:
            rows = [r for r in rows if needle in r.name.lower() or needle in str(r.pid)]
        rows = rows[:120]
        wanted = [str(r.pid) for r in rows]
        try:
            selected = set(tree.selection())
        except tk.TclError:
            selected = set()
        existing = list(tree.get_children())
        if existing != wanted:
            tree.delete(*existing)
            for r in rows:
                tree.insert("", "end", iid=str(r.pid), values=(
                    r.pid, r.name, f"{r.cpu:.1f}", f"{r.mem_mb:,.0f}",
                    r.threads, r.status, r.priority))
            keep = [i for i in selected if tree.exists(i)]
            if keep:
                try:
                    tree.selection_set(keep)
                except tk.TclError:
                    pass
        else:
            for r in rows:
                try:
                    tree.item(str(r.pid), values=(
                        r.pid, r.name, f"{r.cpu:.1f}", f"{r.mem_mb:,.0f}",
                        r.threads, r.status, r.priority))
                except tk.TclError:
                    pass
        try:
            j = self._tasks_journal
            lines = [f"[{ev['time']}] {ev['name']}  (PID {ev['pid']})" for ev in self.taskmgr.closed_list()[:40]]
            text = "\n".join(lines) if lines else "пока никто не закрывался"
            if getattr(self, "_journal_text", None) != text:
                self._journal_text = text
                j.config(state="normal")
                j.delete("1.0", "end")
                j.insert("1.0", text)
                j.config(state="disabled")
                j.see("1.0")
        except tk.TclError:
            pass

    def _tasks_selected(self) -> List[int]:
        tree = getattr(self, "_tasks_tree", None)
        if tree is None:
            return []
        pids: List[int] = []
        for item in tree.selection():
            try:
                pid = int(item)
            except ValueError:
                continue
            if pid > 0:
                pids.append(pid)
        return pids

    def _tasks_action(self, mode: str) -> None:
        pids = self._tasks_selected()
        if not pids:
            self.log("диспетчер: выберите процесс в таблице")
            return
        if mode == "kill":
            names: List[str] = []
            for pid in pids[:10]:
                try:
                    vals = self._tasks_tree.item(str(pid), "values")
                    names.append(f"{vals[1]} (PID {pid})")
                except tk.TclError:
                    names.append(str(pid))
            text = "Завершить выбранные процессы?\n\n" + "\n".join(names) + "\n\nЭто касается только выбранных процессов."
            if messagebox.askyesno("Завершение процессов", text) is not True:
                self.log("диспетчер: завершение отменено")
                return
            protected = {os.getpid()}
            pids = [p for p in pids if p not in protected]
            if not pids:
                self.log("диспетчер: LikeFrag себя не завершает")
                return
        fn = {"pause": self.taskmgr.pause, "resume": self.taskmgr.resume, "kill": self.taskmgr.kill}.get(mode)
        if fn is None:
            return

        def run():
            results: List[str] = []
            for pid in pids[:30]:
                try:
                    results.append(fn(pid))
                except Exception as exc:  # noqa: BLE001
                    results.append(f"PID {pid}: {exc}")
            self._thread_log("диспетчер: " + "; ".join(results))
            try:
                self.root.after(0, self._update_tasks)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _cache_refresh(self) -> None:
        def work():
            rows = cache.cache_rows()
            def apply():
                total = sum(r["size"] for r in rows)
                tree = self._cache_tree
                tree.delete(*tree.get_children())
                for r in rows:
                    tree.insert("", "end", values=(r["label"], r["size_human"], r["files"], r["path"]))
                self.lbl_cache_total.config(text=f"Кэш Discord: {cache.human_size(total)}" if rows else "Кэш Discord не найден")
            self.root.after(0, apply)
        threading.Thread(target=work, daemon=True).start()

    def _proc_refresh(self, _event=None) -> None:
        self.log("обновляю список процессов (двойной клик = обновить)")
        snap = self.get_snap()
        if snap:
            self._update_procs(snap)

    def _refresh_cache_from_tree(self, _event=None) -> None:
        self._cache_refresh()

    # ---------------- actions ----------------

    def _busy(self, busy: bool) -> None:
        self.root.config(cursor="watch" if busy else "")

    def log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self._log_text.config(state="normal")
        self._log_text.insert("end", f"[{stamp}] {msg}\n")
        self._log_text.see("end")
        self._log_text.config(state="disabled")

    def _submit(self, fn):
        def run():
            try:
                self.root.after(0, lambda: self._busy(True))
                msg = fn()
                self.root.after(0, lambda m=msg: (self.log(m), self._busy(False)))
            except Exception as exc:  # noqa: BLE001
                self.root.after(0, lambda e=exc: (self.log(f"ошибка: {e}"), self._busy(False)))
        threading.Thread(target=run, daemon=True).start()

    def action_optimize(self) -> None:
        snap = self.get_snap()
        if not snap:
            return
        self._submit(lambda: self._do_optimize(snap))

    def _do_optimize(self, snap) -> str:
        results = tuner.optimize(snap)
        ok = sum(1 for r in results if r.ok)
        fail = sum(1 for r in results if not r.ok)
        return f"Оптимизация: применено к {ok}, ошибок {fail} (приоритет ниже + эко-режим для GPU/рендера)"

    def action_undo(self) -> None:
        snap = self.get_snap()
        if not snap:
            return
        self._submit(lambda: ("Сброс: " + f"{sum(1 for r in tuner.undo(snap) if r.ok)} процессов возвращены к норме"))

    def action_cache(self) -> None:
        def ask():
            rows = cache.cache_rows()
            total = sum(r["size"] for r in rows)
            running = bool(self.get_snap() and self.get_snap().running)
            warn = "Часть файлов может быть занята запущенным Discord — они пропустятся.\n" if running else ""
            if total == 0:
                self.log("кэш пуст или не найден — чистить нечего")
                return
            if messagebox.askyesno("Очистка кэша", f"Найдено кэша: {cache.human_size(total)}, {sum(r['files'] for r in rows)} файлов.\n{warn}Удалить содержимое папок кэша?") is not True:
                self.log("очистка кэша отменена")
                return
            res = cache.clean(rows)
            self.log(f"кэш очищен: освобождено {cache.human_size(res['freed'])}, удалено {res['removed']} объектов, не удалось {res['failed']}")
            self._cache_refresh()
        threading.Thread(target=ask, daemon=True).start()

    def action_report(self) -> None:
        def run():
            snap = self.get_snap()
            if not snap:
                return
            paths = report.save_report(snap)
            def done():
                self.log(f"отчёт сохранён: {paths['txt']}")
                if messagebox.askyesno("Отчёт", f"Отчёт сохранён:\n{paths['txt']}\n\nОткрыть папку?"):
                    os.startfile(report.reports_dir())
            self.root.after(0, done)
        threading.Thread(target=run, daemon=True).start()

    def action_web(self, start: Optional[bool] = None, quiet: bool = False) -> None:
        if start is None:
            start = not self.web.running
        if start:
            try:
                url = self.web.start()
            except OSError as exc:
                self.log(f"панель не запустилась: {exc}")
                if not quiet:
                    messagebox.showerror("Панель на телефон", f"Не удалось занять порт {self.web.port}.\n{exc}")
                return
            self.settings["autostart_web"] = True
            self._save_settings()
            self.log(f"мобильная панель: {url}")
            if not quiet:
                self._clip(url)
                messagebox.showinfo("Панель на телефон", f"Панель запущена.\n\nАдрес для телефона (та же Wi-Fi):\n{url}\n\nАдрес скопирован в буфер обмена.")
        else:
            self.web.stop()
            self.settings["autostart_web"] = False
            self._save_settings()
            self.log("мобильная панель остановлена")

    def toggle_web(self, start: bool, quiet: bool = False) -> None:
        self.action_web(start=start, quiet=quiet)

    def _clip(self, text: str) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            pass

    def _maybe_delta(self, snap) -> None:
        d = self._delta
        if not d:
            return
        now = time.time()
        if d["phase"] == "before":
            d["samples"].append((snap.cpu_total, float(snap.ram_mb)))
            if now - d["t0"] >= d["before_secs"]:
                b = d["samples"]
                d["before"] = {"cpu": sum(x[0] for x in b) / len(b), "ram": sum(x[1] for x in b) / len(b)}
                results = tuner.optimize(snap)
                d["phase"] = "after"
                d["t0"] = now
                d["samples"] = []
                self._thread_log(f"замер: база собрана, применяю оптимизацию ({sum(1 for r in results if r.ok)} пр.)")
                return
        else:
            d["samples"].append((snap.cpu_total, float(snap.ram_mb)))
            if now - d["t0"] >= d["after_secs"]:
                a = d["samples"]
                after = {"cpu": sum(x[0] for x in a) / len(a), "ram": sum(x[1] for x in a) / len(a)}
                cmp = report.compare(d["before"], after)
                self._delta = None
                self._thread_log(
                    f"замер готов: CPU {cmp['cpu_before']:.2f}% → {cmp['cpu_after']:.2f}% ({cmp['cpu_percent']:+.0f}%), "
                    f"RAM {cmp['ram_before']:.0f} → {cmp['ram_after']:.0f} МБ"

                )
                save = {"cpu_before": cmp["cpu_before"], "cpu_after": cmp["cpu_after"], "cpu_percent": cmp["cpu_percent"],
                        "ram_before": cmp["ram_before"], "ram_after": cmp["ram_after"]}
                save_path = os.path.join(report.reports_dir(), "last-delta.json")
                try:
                    with open(save_path, "w", encoding="utf-8") as fh:
                        json.dump(save, fh, ensure_ascii=False, indent=2)
                except OSError:
                    pass
                self.root.after(0, lambda: self._show_delta(cmp))

    def action_delta(self) -> None:
        if self._delta:
            return
        if not self.get_snap() or not self.get_snap().running:
            messagebox.showinfo("Замер", "Замер нагрузки цели работает, когда Discord запущен.")
            return
        self._delta = {"phase": "before", "t0": time.time(), "before_secs": 8, "after_secs": 12, "samples": []}
        self.log("замер: собираю базу 8 с, затем применю оптимизацию и замерю 12 с…")

    def _show_delta(self, cmp) -> None:
        ups = "+" if cmp["cpu_percent"] >= 0 else ""
        msg = (f"Замер нагрузки Discord:\n\n"
               f"CPU: {cmp['cpu_before']:.2f}% → {cmp['cpu_after']:.2f}%\n({cmp['cpu_percent']:+.0f}%)\n\n"
               f"RAM: {cmp['ram_before']:.0f} МБ → {cmp['ram_after']:.0f} МБ\n\n"
               f"Если цифра после стрелки меньше — стало легче.")
        messagebox.showinfo("Результат замера", msg)


def run() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()