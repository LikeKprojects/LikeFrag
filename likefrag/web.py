from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional

ASSETS = Path(__file__).resolve().parent / "assets"

MANIFEST = {
    "name": "LikeFrag",
    "short_name": "LikeFrag",
    "description": "Мониторинг нагрузки Discord",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#0b1020",
    "theme_color": "#0b1020",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    ],
}

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0b1020">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="LikeFrag">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icon-192.png">
<link rel="icon" href="/icon-192.png">
<title>LikeFrag — панель</title>
<style>
:root{--bg:#0b1020;--card:#151b2e;--line:#232c45;--text:#e8ecf8;--dim:#8b96b5;--accent:#8ef17a;--warn:#ffb84d;--bad:#ff6b6b}
*{box-sizing:border-box}
body{margin:0;background:linear-gradient(180deg,#0b1020,#0e1428 60%,#0b1020);color:var(--text);
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;
padding:calc(16px + env(safe-area-inset-top)) 14px calc(40px + env(safe-area-inset-bottom));min-height:100vh}
h1{font-size:19px;margin:0 0 2px;letter-spacing:.2px}
.sub{color:var(--dim);font-size:12px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 13px}
.card.wide{grid-column:1/-1}
.k{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.6px}
.v{font-size:22px;font-weight:650;margin-top:4px}
.v small{font-size:11px;color:var(--dim);font-weight:400;margin-left:3px}
.bar{height:6px;background:#1d2540;border-radius:99px;margin-top:9px;overflow:hidden}
.bar>i{display:block;height:100%;width:0;background:var(--accent);transition:width .5s}
.bar.warn>i{background:var(--warn)}
.bar.bad>i{background:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:12px}
th{color:var(--dim);font-weight:500;text-align:left;padding:5px 4px;font-size:10px;text-transform:uppercase}
td{padding:6px 4px;border-top:1px solid var(--line);white-space:nowrap}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.name{max-width:120px;overflow:hidden;text-overflow:ellipsis}
.score{font-size:34px;font-weight:700;line-height:1}
.chip{display:inline-block;font-size:10px;padding:2px 7px;border-radius:99px;border:1px solid var(--line);color:var(--dim)}
.spark{width:100%;height:54px;display:block}
.foot{color:var(--dim);font-size:11px;margin-top:14px;text-align:center}
</style>
</head>
<body>
<h1>LikeFrag</h1>
<div class="sub" id="status">подключение…</div>
<div class="grid">
  <div class="card"><div class="k">Индекс нагрузки</div><div class="v"><span id="score">–</span><small>/100</small></div>
    <div class="bar" id="scorebar"><i></i></div></div>
  <div class="card"><div class="k">Память</div><div class="v"><span id="ram">–</span><small>МБ</small></div>
    <div class="bar" id="rambar"><i></i></div></div>
  <div class="card"><div class="k">CPU процесса</div><div class="v"><span id="cpu">–</span><small>%</small></div>
    <div class="bar" id="cpubar"><i></i></div></div>
  <div class="card"><div class="k">Система</div><div class="v"><span id="sys">–</span><small>% CPU</small></div>
    <div class="bar" id="sysbar"><i></i></div></div>
  <div class="card wide"><div class="k">Динамика нагрузки</div>
    <svg class="spark" id="spark" viewBox="0 0 300 54" preserveAspectRatio="none"></svg></div>
  <div class="card wide"><div class="k">Процессы цели</div>
    <table><thead><tr><th>Процесс</th><th class="n">CPU</th><th class="n">МБ</th><th class="n">Сокеты</th></tr></thead>
    <tbody id="procs"></tbody></table></div>
  <div class="card wide"><div class="k">Топ по системе</div>
    <table><thead><tr><th>Процесс</th><th class="n">CPU</th><th class="n">МБ</th></tr></thead>
    <tbody id="top"></tbody></table></div>
  <div class="card wide"><div class="k">Все процессы (топ)</div>
    <table><thead><tr><th>Процесс</th><th class="n">CPU</th><th class="n">МБ</th><th class="n">Потоков</th></tr></thead>
    <tbody id="tasks"></tbody></table></div>
  <div class="card wide"><div class="k">Журнал закрытых процессов</div>
    <table><thead><tr><th class="n">Время</th><th>Процесс</th><th class="n">PID</th></tr></thead>
    <tbody id="closed"></tbody></table></div>
</div>
<div class="foot">LikeFrag · обновление каждые 2 с · только чтение<br>
iPhone: «Поделиться» → «На экран „Домой“» — будет как приложение</div>
<script>
const $=id=>document.getElementById(id);
let hist=[];
function fmt(n,d=0){return Number(n).toLocaleString('ru-RU',{maximumFractionDigits:d,minimumFractionDigits:d})}
function setBar(id,val,max){const el=$(id);const p=Math.max(0,Math.min(100,val/max*100));el.querySelector('i').style.width=p+'%';
  el.classList.toggle('warn',p>55&&p<=80);el.classList.toggle('bad',p>80);}
function rows(host,items){$(host).innerHTML=items.map(p=>{const nm=p.name.length>22?p.name.slice(0,21)+'…':p.name;
  const sockets=host==='procs'?`<td class="n">${p.conns<0?'—':p.conns}</td>`:'';
  return `<tr><td class="name" title="${p.name}">${nm}</td>
  <td class="n">${fmt(p.cpu,1)}%</td><td class="n">${fmt(p.mem_mb)}</td>${sockets}</tr>`}).join('')
  || `<tr><td colspan="4" style="color:#8b96b5">нет данных</td></tr>`}
function taskRows(items){$('tasks').innerHTML=(items||[]).map(p=>{const nm=p.name.length>22?p.name.slice(0,21)+'…':p.name;
  return `<tr><td class="name" title="${p.name}">${nm}</td>
  <td class="n">${fmt(p.cpu,1)}%</td><td class="n">${fmt(p.mem_mb)}</td><td class="n">${p.threads}</td></tr>`}).join('')
  || `<tr><td colspan="4" style="color:#8b96b5">нет данных</td></tr>`}
function closedRows(items){$('closed').innerHTML=(items||[]).map(c=>{const nm=c.name.length>22?c.name.slice(0,21)+'…':c.name;
  return `<tr><td class="n">${c.time}</td><td class="name" title="${c.name}">${nm}</td><td class="n">${c.pid}</td></tr>`}).join('')
  || `<tr><td colspan="3" style="color:#8b96b5">пока никто не закрывался</td></tr>`}
function spark(){const s=$('spark');if(hist.length<2){s.innerHTML='';return}
  const w=300,h=54,step=w/(hist.length-1),maxv=Math.max(...hist,20);
  const pts=hist.map((v,i)=>[i*step,h-3-(v/maxv)*(h-8)]);
  const line=pts.map(p=>p[0].toFixed(1)+','+p[1].toFixed(1)).join(' ');
  const area=`0,${h} `+line+` ${w},${h}`;
  s.innerHTML=`<polygon points="${area}" fill="rgba(142,241,122,.14)"/>
  <polyline points="${line}" fill="none" stroke="#8ef17a" stroke-width="2" stroke-linejoin="round"/>`}
async function tick(){
  try{
    const r=await fetch('api/stats',{cache:'no-store'});const d=await r.json();
    $('status').textContent = d.running ? ('Цель: '+d.targets.join(', ')+' · процессов '+d.procs.length) : 'Цель не запущена — мониторинг системы';
    $('score').textContent=d.load_score;setBar('scorebar',d.load_score,100);
    $('ram').textContent=fmt(d.ram_mb);setBar('rambar',d.ram_percent,25);
    $('cpu').textContent=fmt(d.cpu_total,1);setBar('cpubar',d.cpu_total,25);
    $('sys').textContent=fmt(d.system_cpu,0);setBar('sysbar',d.system_cpu,100);
    hist=(d.history||[]).slice(-60);spark();
    rows('procs',d.procs);rows('top',d.top);
    taskRows(d.tasks);closedRows(d.closed);
  }catch(e){$('status').textContent='нет связи с LikeFrag на компьютере';}
}
tick();setInterval(tick,2000);
</script>
</body></html>
"""


class _Handler(BaseHTTPRequestHandler):
    server_version = "LikeFrag"
    provider: Callable[[], dict] = staticmethod(lambda: {})

    def log_message(self, *args):  # тишина в консоли
        return

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/stats":
            try:
                payload = json.dumps(self.provider(), ensure_ascii=False).encode("utf-8")
            except Exception as exc:  # noqa: BLE001
                payload = json.dumps({"error": str(exc)}).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
        elif path == "/health":
            self._send(200, b"ok", "text/plain")
        elif path == "/manifest.webmanifest":
            body = json.dumps(MANIFEST, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/manifest+json; charset=utf-8")
        elif path in ("/icon-192.png", "/icon-512.png", "/favicon.ico"):
            file = ASSETS / path.lstrip("/")
            try:
                ctype = "image/x-icon" if path.endswith(".ico") else "image/png"
                self._send(200, file.read_bytes(), ctype)
            except OSError:
                self._send(404, b"not found", "text/plain")
        else:
            self._send(404, b"not found", "text/plain")


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class Dashboard:
    def __init__(self, provider: Callable[[], dict], port: int = 8765):
        self.provider = provider
        self.port = port
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def url(self) -> str:
        return f"http://{lan_ip()}:{self.port}/"

    def start(self) -> str:
        if self._httpd is not None:
            return self.url()
        handler = type("Handler", (_Handler,), {"provider": staticmethod(self.provider)})
        httpd = _Server(("0.0.0.0", self.port), handler)
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="likefrag-web", daemon=True)
        self._thread.start()
        return self.url()

    def stop(self) -> None:
        if self._httpd is None:
            return
        self._httpd.shutdown()
        self._httpd.server_close()
        self._httpd = None
        self._thread = None
