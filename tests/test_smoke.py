"""Смоук-тесты без GUI: метрики, кэш, веб-панель."""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from likefrag import cache, report, tuner, web  # noqa: E402
from likefrag.core import Monitor, priority_label  # noqa: E402


def _fake_provider() -> dict:
    return {
        "running": True,
        "targets": ["Discord.exe"],
        "load_score": 42,
        "cpu_total": 1.5,
        "ram_mb": 512.0,
        "ram_percent": 6.5,
        "system_cpu": 20.0,
        "procs": [{"name": "Discord.exe", "cpu": 1.5, "mem_mb": 512.0, "conns": 3}],
        "top": [],
        "history": [10, 20, 42],
    }


class MetricsTest(unittest.TestCase):
    def test_sample(self):
        mon = Monitor(interval=0.2)
        mon.sample()
        time.sleep(0.3)
        snap = mon.sample()
        self.assertGreater(snap.ncpu, 0)
        self.assertGreater(snap.total_ram_gb, 0)
        self.assertGreaterEqual(snap.system_ram_percent, 0.0)
        self.assertGreaterEqual(snap.load_score, 0)
        self.assertLessEqual(snap.load_score, 100)
        self.assertEqual(len(snap.procs), len(snap.to_dict()["procs"]))
        self.assertTrue(snap.targets or not snap.running)

    def test_priority_label(self):
        self.assertIsInstance(priority_label(0x20), str)


class CacheTest(unittest.TestCase):
    def test_scan_and_size(self):
        entries = cache.scan()
        for row in entries:
            self.assertGreaterEqual(row.size, 0)
            self.assertTrue(os.path.isdir(row.path))
        self.assertEqual(cache.human_size(1024), "1.0 КБ")
        self.assertEqual(cache.human_size(0), "0 Б")


class ReportTest(unittest.TestCase):
    def test_summary_and_compare(self):
        mon = Monitor()
        mon.sample()
        time.sleep(0.2)
        snap = mon.sample()
        text = report.summary_text(snap)
        self.assertIn("LikeFrag", text)
        self.assertIn("Индекс нагрузки", text)
        cmp = report.compare({"cpu": 10, "ram": 100, "score": 20}, {"cpu": 5, "ram": 80, "score": 10})
        self.assertAlmostEqual(cmp["cpu_delta"], -5)
        self.assertAlmostEqual(cmp["cpu_percent"], -50)

    def test_system_text(self):
        self.assertIn("ОС:", report.describe_system())


class TunerTest(unittest.TestCase):
    def test_targets_text(self):
        self.assertIsInstance(tuner.describe_targets(), str)

    def test_efficiency_mode_query(self):
        # только чтение: свой процесс должен быть доступен
        result = tuner.efficiency_mode_enabled(os.getpid())
        self.assertIn(result, (True, False, None))


class TaskManagerTest(unittest.TestCase):
    def test_poll_and_journal(self):
        from likefrag.taskmgr import TaskManager

        tm = TaskManager()
        rows = tm.poll()
        self.assertGreater(len(rows), 0)
        self.assertTrue(any(r.pid == os.getpid() for r in rows))

        # имитируем закрытие процесса — он должен попасть в журнал
        tm._last_names[999999] = "ghost.exe"
        alive = {r.pid: r.name for r in rows}
        tm._update_journal(alive)
        names = [c["name"] for c in tm.closed_list()]
        self.assertIn("ghost.exe", names)
        self.assertTrue(any(c["pid"] == 999999 for c in tm.closed_list()))

    def test_action_missing_process(self):
        from likefrag.taskmgr import TaskManager

        tm = TaskManager()
        self.assertIsInstance(tm.kill(999999), str)


class WebTest(unittest.TestCase):
    def test_dashboard(self):
        dash = web.Dashboard(_fake_provider, port=8791)
        try:
            url = dash.start()
            self.assertTrue(url.startswith("http://"))
            with urllib.request.urlopen("http://127.0.0.1:8791/", timeout=5) as resp:
                page = resp.read().decode("utf-8")
            self.assertIn("LikeFrag", page)
            self.assertIn("api/stats", page)
            with urllib.request.urlopen("http://127.0.0.1:8791/api/stats", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["load_score"], 42)
            self.assertEqual(len(data["procs"]), 1)

            with urllib.request.urlopen("http://127.0.0.1:8791/manifest.webmanifest", timeout=5) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(manifest["name"], "LikeFrag")
            self.assertEqual(manifest["display"], "standalone")
            self.assertEqual(len(manifest["icons"]), 2)

            with urllib.request.urlopen("http://127.0.0.1:8791/icon-192.png", timeout=5) as resp:
                png = resp.read()
            self.assertTrue(png.startswith(b"\x89PNG"))
        finally:
            dash.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
