from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

from . import version


def _out(text: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text + "\n")
        stream.flush()
    except Exception:
        pass


def _fallback_file(name: str) -> str:
    base = tempfile.gettempdir()
    path = os.path.join(base, name)
    return path


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="LikeFrag", add_help=True,
                                     description="LikeFrag — мониторинг и оптимизация нагрузки Discord на Windows")
    parser.add_argument("--version", action="store_true", help="показать версию")
    parser.add_argument("--selftest", nargs="?", const="", metavar="FILE",
                        help="проверить сбор метрик и записать результат в файл")
    parser.add_argument("--report", nargs="?", const="", metavar="FILE",
                        help="снять один срез и сохранить текстовый отчёт")
    parser.add_argument("--interval", type=float, default=2.0, help="период обновления, секунды")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2

    if args.version:
        _out(f"{version.APP_NAME} {version.__version__}")
        return 0

    if args.selftest is not None:
        from .core import selftest
        path = args.selftest or _fallback_file("likefrag-selftest.txt")
        code = selftest(2, path)
        _out(f"selftest: {'OK' if code == 0 else 'FAIL'} -> {path}")
        return code

    if args.report is not None:
        from .core import Monitor
        from . import report
        mon = Monitor(interval=args.interval)
        mon.sample()
        time.sleep(0.7)
        snap = mon.sample()
        text = report.summary_text(snap)
        path = args.report or _fallback_file("likefrag-report.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        _out(text)
        _out(f"\nсохранено: {path}")
        return 0

    try:
        from .ui import run
        run()
        return 0
    except Exception as exc:  # noqa: BLE001
        message = f"LikeFrag не смог запуститься:\n{exc}"
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(version.APP_NAME, message)
            root.destroy()
        except Exception:
            with open(_fallback_file("likefrag-error.txt"), "w", encoding="utf-8") as fh:
                fh.write(message)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
