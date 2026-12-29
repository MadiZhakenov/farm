"""Отправка вопроса в чат приложения Claude без входа и без API (юзер 18.12): само приложение уже вошло в аккаунт.

1. ссылкой claude://claude.ai/epitaxy/<чат> открыть нужный чат в окне приложения;
2. дождаться, что ВПЕРЕДИ окно Claude и в заголовке именно этот чат — иначе ничего не печатаем
   (Ctrl+V + Enter в чужое окно, например терминал, опасны);
3. вставить вопрос через буфер обмена и нажать Enter (буфер потом возвращаем);
4. подтвердить по файлу истории чата (~/.claude/projects/<папка>/<id>.jsonl), что вопрос записан;
5. вернуть чат, который был открыт до этого.
Ответ читается из того же файла истории (с конца — файлы бывают по 300 МБ).
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

import uiautomation as auto

U32 = ctypes.windll.user32
SEND_LOCK_TIMEOUT = 60


class _LII(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds() -> float:
    """Сколько секунд никто не трогал клавиатуру и мышь этого ПК."""
    li = _LII(ctypes.sizeof(_LII), 0)
    if not U32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000


def app_open() -> bool:
    """Быстро (без обхода окон через UIA): есть ли окно приложения Claude."""
    found = []
    buf = ctypes.create_unicode_buffer(512)
    cls = ctypes.create_unicode_buffer(64)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if U32.IsWindowVisible(h):
            U32.GetClassNameW(h, cls, 64)
            if cls.value.startswith("Chrome_WidgetWin"):
                U32.GetWindowTextW(h, buf, 512)
                if buf.value.endswith("Claude"):
                    found.append(h)
                    return False
        return True
    U32.EnumWindows(cb, 0)
    return bool(found)


def claude_windows() -> list:
    out = []
    for _ in range(3):                                        # окна появляются/закрываются во время перебора
        try:
            for w in auto.GetRootControl().GetChildren():
                try:
                    if w.ClassName.startswith("Chrome_WidgetWin") and (w.Name or "").endswith("Claude"):
                        out.append(w)
                except Exception:
                    continue
            return out
        except Exception:
            time.sleep(0.2)
    return out


def main_window():
    ws = claude_windows()
    return max(ws, key=lambda w: w.BoundingRectangle.width() * w.BoundingRectangle.height()) if ws else None


def chat_in_title(w) -> str:
    n = w.Name or ""
    return n[: -len(" — Claude")] if n.endswith(" — Claude") else ""


def open_chat(sid: str) -> None:
    os.startfile(f"claude://claude.ai/epitaxy/{sid}")


def _foreground(hwnd: int) -> bool:
    if U32.GetForegroundWindow() == hwnd:
        return True
    # окно впереди может вывести только «активный» процесс: нажатие Alt снимает запрет Windows на смену фокуса
    U32.keybd_event(0x12, 0, 0, 0)
    U32.keybd_event(0x12, 0, 2, 0)
    U32.ShowWindow(hwnd, 9)                                    # SW_RESTORE, если свёрнуто
    U32.SetForegroundWindow(hwnd)
    time.sleep(0.3)
    return U32.GetForegroundWindow() == hwnd


def wait_chat(title: str, timeout: float = 8.0):
    t = time.time()
    while time.time() - t < timeout:
        w = main_window()
        if w and chat_in_title(w) == title:
            return w
        time.sleep(0.25)
    return None


def tail_entries(path: Path, start: int) -> list[dict]:
    """Записи истории, дописанные после смещения start."""
    out = []
    with open(path, "rb") as f:
        f.seek(start)
        for line in f.read().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


_WRAP = re.compile(r"<system-reminder>.*?</system-reminder>|</?pasted_content[^>]*>", re.S)


def norm(s: str | None) -> str:
    """Текст для сравнения: без обёртки вставки (длинный текст приложение кладёт в <pasted_content>), без пробелов и без
    точки/знаков в конце — приложение сохраняет «…тест.» как «…тест» (19.12: голосовое считалось «не ушло» и висело
    вторым пузырём с «Ещё раз»)."""
    return " ".join(_WRAP.sub(" ", s or "").split()).rstrip(" .,!?…;:")


def user_text(d: dict) -> str | None:
    if d.get("type") != "user" or d.get("isMeta"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and all(b.get("type") in ("text", "image") for b in c):
        return "\n".join(b.get("text", "") for b in c if b.get("type") == "text")
    return None


def busy(transcript: Path) -> bool:
    """Чат сейчас отвечает: после последнего начала хода (вопрос/уведомление) ещё нет его конца."""
    last_q = last_end = -1
    for i, d in enumerate(tail_records(transcript, 2_000_000)):
        t = user_text(d)
        if t is not None and t.startswith("[Request interrupted"):
            last_end = i                                      # остановили вручную — ход закончен
        elif t is not None:
            last_q = i
        elif d.get("type") == "assistant" and (d.get("message") or {}).get("stop_reason") == "end_turn":
            last_end = i
        elif d.get("type") == "system" and d.get("subtype") in ("stop_hook_summary", "turn_duration"):
            last_end = max(last_end, i)
    return last_q > last_end


def tail_records(path: Path, nbytes: int) -> list[dict]:
    """Последние записи файла истории (читаем только хвост: файлы бывают по 300 МБ)."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - nbytes))
        data = f.read()
    lines = data.split(b"\n")
    if size > nbytes:
        lines = lines[1:]                                     # первая строка обрезана
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


_K32 = ctypes.WinDLL("kernel32", use_last_error=True)     # свои копии — не трогаем типы общих windll у uiautomation
_U32C = ctypes.WinDLL("user32", use_last_error=True)
_K32.GlobalAlloc.argtypes, _K32.GlobalAlloc.restype = [ctypes.c_uint, ctypes.c_size_t], ctypes.c_void_p
_K32.GlobalLock.argtypes, _K32.GlobalLock.restype = [ctypes.c_void_p], ctypes.c_void_p
_K32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_K32.GlobalFree.argtypes = [ctypes.c_void_p]
_U32C.OpenClipboard.argtypes = [ctypes.c_void_p]
_U32C.SetClipboardData.argtypes, _U32C.SetClipboardData.restype = [ctypes.c_uint, ctypes.c_void_p], ctypes.c_void_p


def set_clip(text: str) -> bool:
    """Текст в буфер обмена. НЕ auto.SetClipboardText: та считает длину в символах Python, а эмодзи (🎤 📎) в Windows —
    два знака UTF-16, и с конца пропадало столько знаков, сколько эмодзи (19.12: «…тест.» → «…тест», «.png» → «.pn»;
    из-за этого вопрос считался «не ушёл» и висел вторым пузырём)."""
    data = text.encode("utf-16-le") + b"\0\0"
    for _ in range(20):
        if _U32C.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        _U32C.EmptyClipboard()
        h = _K32.GlobalAlloc(0x2, len(data))                  # GMEM_MOVEABLE
        if not h:
            return False
        ptr = _K32.GlobalLock(h)
        ctypes.memmove(ptr, data, len(data))
        _K32.GlobalUnlock(h)
        if not _U32C.SetClipboardData(13, h):                  # CF_UNICODETEXT; дальше память принадлежит системе
            _K32.GlobalFree(h)
            return False
        return True
    finally:
        _U32C.CloseClipboard()


def send(sid: str, title: str, transcript: Path, text: str) -> dict:
    """Вставить вопрос в чат приложения. Возвращает {ok, msg, offset}."""
    w0 = main_window()
    if not w0:
        return {"ok": False, "msg": "приложение Claude не открыто"}
    back = chat_in_title(w0)
    start = transcript.stat().st_size
    queue = busy(transcript)                                 # чат отвечает → Ctrl+Enter ставит вопрос в очередь
    open_chat(sid)
    w = wait_chat(title)
    if not w:
        return {"ok": False, "msg": f"приложение не открыло чат «{title}»"}
    hwnd = w.NativeWindowHandle
    if not _foreground(hwnd):
        return {"ok": False, "msg": "окно Claude не вышло вперёд — ничего не печатал (компьютер заблокирован?)"}
    time.sleep(0.6)                                           # поле ввода получает фокус после открытия чата
    old = auto.GetClipboardText() or ""
    try:
        if not set_clip(text):
            return {"ok": False, "msg": "буфер обмена занят — ничего не вставил"}
        if U32.GetForegroundWindow() != hwnd or chat_in_title(main_window()) != title:
            return {"ok": False, "msg": "окно сменилось перед вставкой — ничего не печатал"}
        auto.SendKeys("{Ctrl}a{Back}", waitTime=0.2)          # старый черновик в поле ввода — убрать, уйдёт ровно вопрос
        if U32.GetForegroundWindow() != hwnd:
            return {"ok": False, "msg": "окно сменилось перед вставкой — ничего не вставил"}
        auto.SendKeys("{Ctrl}v", waitTime=0.3)
        if U32.GetForegroundWindow() != hwnd:
            return {"ok": False, "msg": "окно сменилось перед отправкой — вопрос остался в поле ввода приложения"}
        auto.SendKeys("{Ctrl}{Enter}" if queue else "{Enter}", waitTime=0.2)
    finally:
        time.sleep(0.3)
        set_clip(old)
    ok = False
    want = norm(text)[:200]                                   # многострочный текст приходит в <pasted_content …>
    t = time.time()
    while time.time() - t < (4 if queue else 12) and not ok:
        time.sleep(0.5)
        ok = any(norm(user_text(d)).startswith(want) for d in tail_entries(transcript, start)) or \
            _queued(transcript, start, want)
    if back and back != title:
        open_chat_by_title(back)
    if not ok and queue:
        # 29.12: чат занят → приложение держит вопрос у себя и пишет его в историю только в конце текущего ответа (18:06 → 18:22).
        # Раньше это считалось «не ушло», и «Ещё раз» отправляло его дважды.
        return {"ok": False, "queued": True, "msg": "в очереди чата", "offset": start}
    if not ok:
        return {"ok": False, "msg": "вопрос не появился в истории чата за 12 с — проверьте поле ввода в приложении",
                "offset": start}
    return {"ok": True, "offset": start}


def _queued(transcript: Path, start: int, want: str) -> bool:
    """Чат занят — приложение ставит вопрос в очередь (queue-operation enqueue): это тоже «доставлено»."""
    for d in tail_entries(transcript, start):
        if d.get("type") == "queue-operation" and d.get("operation") == "enqueue" and \
                norm(str(d.get("content") or "")).startswith(want):
            return True
    return False


_TITLES: dict[str, str] = {}


def remember_titles(chats: list[dict]) -> None:
    _TITLES.update({c["title"]: c["id"] for c in chats})


def open_chat_by_title(title: str) -> None:
    sid = _TITLES.get(title)
    if sid:
        open_chat(sid)
