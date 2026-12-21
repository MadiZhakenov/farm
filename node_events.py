#!/usr/bin/env python3
"""Выключения, перезагрузки, сон и падения машины за последние N часов (журнал System) + время включения.
Запуск на ноутбуке с ПК:  python farm_jobs.py run --hosts ttshop node_events.py --hours 30
  12 — Windows запустилась, 13 — Windows выключилась, 1074 — кто/что выключил или перезагрузил,
  6008/41 — внезапное выключение (питание, синий экран), 42 — ушёл в сон, 107/1 — проснулся (и от чего).
"""
import argparse
import datetime as dt
import socket
import subprocess
import sys

import psutil

ap = argparse.ArgumentParser()
ap.add_argument("--hours", type=float, default=30)
a = ap.parse_args()
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ps = rf"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Get-WinEvent -FilterHashtable @{{LogName='System'; Id=12,13,1074,6008,41,42,107,1; StartTime=(Get-Date).AddHours(-{a.hours})}} |
  Where-Object {{ ($_.Id -ne 1 -or $_.ProviderName -match 'Power-Troubleshooter') -and
                  ($_.Id -notin 12, 13 -or $_.ProviderName -match 'Kernel-General') }} |
  Sort-Object TimeCreated |
  ForEach-Object {{ $m = ($_.Message -replace '\s+', ' '); '{{0:dd.MM HH:mm:ss}}  {{1,-5}} {{2}}' -f $_.TimeCreated, $_.Id, $m.Substring(0, [Math]::Min(260, $m.Length)) }}
"""
print(f"машина: {socket.gethostname()}  · включена с {dt.datetime.fromtimestamp(psutil.boot_time()):%d.%m %H:%M}"
      f"  · сейчас {dt.datetime.now():%d.%m %H:%M}  · журнал за {a.hours:g} ч:")
r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8",
                   errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
print(r.stdout.strip() or "  событий нет")
if r.stderr.strip():
    print("ошибки:", r.stderr.strip()[:500])
