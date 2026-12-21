"""Распознавание голосовых с дашборда (вкладка «🤖 Клод», юзер 19.12): Whisper large-v3-turbo локально, на видеокарте.

Отдельный процесс, чтобы torch и модель не жили в самом дашборде. Сервер дашборда запускает его по первому голосовому
(voice_text в progress_server.py); слушает только 127.0.0.1:8771; через 10 мин без голосовых выходит сам — видеопамять
свободна для партий. Если видеокарта занята партией (свободно < 2,5 ГБ) — модель на процессоре (медленнее, но без риска
переполнить видеопамять: 17.11 синий экран на 7,98 ГБ).
    GET  /ping            → {"ok": true, "device": "cuda"|"cpu"}
    POST /asr {"path": …} → {"ok": true, "text": "…", "dur": секунд звука, "sec": секунд на распознавание}
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

PORT = 8771
IDLE_EXIT = 600
MODEL = "openai/whisper-large-v3-turbo"
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()
STATE = {"last": time.time(), "asr": None, "device": ""}
# Whisper на тишине и шуме «досочиняет» титры из обучающих роликов — такие фразы выкидываем
JUNK = re.compile(r"субтитр|продолжение следует|спасибо за просмотр|dimatorzok|редактор субтитров|подписывайтесь на канал|"
                  r"amara\.org|ставьте лайк", re.I)


def free_vram_mb() -> int:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=NO_WIN)
        used, total = (int(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return total - used
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def load() -> None:
    import torch
    from transformers import pipeline
    cuda = torch.cuda.is_available() and free_vram_mb() >= 2500
    STATE["device"] = "cuda" if cuda else "cpu"
    STATE["asr"] = pipeline("automatic-speech-recognition", model=MODEL, device="cuda:0" if cuda else "cpu",
                            torch_dtype=torch.float16 if cuda else torch.float32)


def pcm16k(path: str) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, timeout=120, creationflags=NO_WIN).stdout
    return np.frombuffer(raw, np.float32).copy()


def transcribe(path: str) -> dict:
    t0 = time.time()
    a = pcm16k(path)
    dur = len(a) / 16000
    if dur < 0.3 or float(np.abs(a).max(initial=0)) < 0.01:
        return {"ok": True, "text": "", "dur": round(dur, 1), "sec": 0}
    with LOCK:
        r = STATE["asr"]({"raw": a, "sampling_rate": 16000}, chunk_length_s=30, batch_size=8,
                         generate_kwargs={"language": "ru", "task": "transcribe"})
        if STATE["device"] == "cuda":
            import torch
            torch.cuda.empty_cache()
    parts = re.split(r"(?<=[.!?…])\s+", (r.get("text") or "").strip())
    text = " ".join(p for p in parts if p and not JUNK.search(p)).strip()
    return {"ok": True, "text": text, "dur": round(dur, 1), "sec": round(time.time() - t0, 1)}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, d: dict) -> None:
        b = json.dumps(d, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        STATE["last"] = time.time()
        self._send({"ok": True, "device": STATE["device"]})

    def do_POST(self):
        STATE["last"] = time.time()
        try:
            req = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
            res = transcribe(str(req.get("path") or ""))
        except Exception as ex:                             # pythonw: печатать некуда — ошибку отдаём дашборду
            res = {"ok": False, "msg": f"{type(ex).__name__}: {ex}"[:300]}
        STATE["last"] = time.time()
        self._send(res)


def idle_watch() -> None:
    while True:
        time.sleep(30)
        if time.time() - STATE["last"] > IDLE_EXIT and not LOCK.locked():
            os._exit(0)


def main() -> int:
    load()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)       # порт открываем, когда модель уже готова
    STATE["last"] = time.time()
    threading.Thread(target=idle_watch, daemon=True).start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--serve":      # python voice_asr.py файл.m4a — проверка без сервера
        load()
        print(STATE["device"], transcribe(sys.argv[1]))
    else:
        raise SystemExit(main())
