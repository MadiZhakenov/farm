"""Сырые кадры между ffmpeg и Python — через TCP 127.0.0.1, а не через трубу (stdin/stdout).

Труба Windows ~60 МБ/с: 20 кадров 1080×1080 rgb (70 МБ) читаются 1,55 с, из них распаковка 0,5 с; по TCP — 0,6 с
(замер 22.12, POST-2555: ролик 46 с → 5,4 с). Для 9:16 yuv420p (3,1 МБ на кадр) труба съедает ~0,05 с на кадр.

    r = tcp_io.run([..., "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])     # как subprocess.run(capture_output=True)
    p = tcp_io.PopenIn([..., "-i", "pipe:0", ...], stderr=fh)                     # как Popen(stdin=PIPE): p.stdin.write()
"""
from __future__ import annotations

import socket
import subprocess
import time

_OUT = ("-", "pipe:1", "pipe:")
_IN = ("-", "pipe:0", "pipe:")


def _server() -> socket.socket:
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 24)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 24)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    s.settimeout(0.25)
    return s


def _accept(s: socket.socket, p: subprocess.Popen, limit: float = 180.0) -> socket.socket | None:
    """Ждём, пока ffmpeg подключится; он упал раньше (ошибка входа) — None, без зависания."""
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            c, _ = s.accept()
            c.settimeout(300)
            c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 24)
            c.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 24)
            return c
        except socket.timeout:
            if p.poll() is not None:
                return None
    p.kill()
    return None


def run(cmd: list) -> subprocess.CompletedProcess:
    """ffmpeg с выходом в трубу (последний аргумент «-»/«pipe:1») → выход по TCP. stdout — байты, stderr — текст ошибки."""
    assert cmd[-1] in _OUT, cmd[-1]
    s = _server()
    full = [*cmd[:-1], f"tcp://127.0.0.1:{s.getsockname()[1]}"]
    p = subprocess.Popen(full, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    c = _accept(s, p)
    buf = bytearray()
    if c is not None:
        chunk = bytearray(1 << 22)
        mv = memoryview(chunk)
        while True:
            k = c.recv_into(mv)
            if not k:
                break
            buf += mv[:k]
        c.close()
    s.close()
    err = p.stderr.read()
    rc = p.wait()
    return subprocess.CompletedProcess(full, rc, bytes(buf), err)


class _SockIn:
    def __init__(self, c: socket.socket | None):
        self.c = c

    def write(self, b) -> None:
        if self.c is None:
            raise BrokenPipeError("ffmpeg не подключился")
        self.c.sendall(b)

    def close(self) -> None:
        if self.c is None:
            return
        try:
            self.c.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        self.c.close()
        self.c = None


class PopenIn:
    """Как subprocess.Popen(cmd, stdin=PIPE) для ffmpeg с входом «-i pipe:0» — только вход по TCP."""

    def __init__(self, cmd: list, **kw):
        kw.pop("stdin", None)
        i = next(k for k, a in enumerate(cmd) if a in _IN and k > 0 and cmd[k - 1] == "-i")
        self.s = _server()
        cmd = [*cmd[:i], f"tcp://127.0.0.1:{self.s.getsockname()[1]}", *cmd[i + 1:]]
        self.p = subprocess.Popen(cmd, **kw)
        self.stdin = _SockIn(_accept(self.s, self.p))
        self.s.close()

    def wait(self, timeout: float | None = None) -> int:
        self.stdin.close()
        return self.p.wait(timeout)

    def poll(self):
        return self.p.poll()

    def kill(self) -> None:
        self.stdin.close()
        self.p.kill()

    @property
    def returncode(self):
        return self.p.returncode


class _NullOut:
    def readinto(self, b) -> int:
        return 0

    def read(self, n: int = -1) -> bytes:
        return b""

    def close(self) -> None:
        pass


class PopenOut:
    """Как subprocess.Popen(cmd, stdout=PIPE) для ffmpeg с выходом «-»/«pipe:1»: .stdout.readinto() — по TCP."""

    def __init__(self, cmd: list, **kw):
        kw.pop("stdout", None)
        kw.pop("bufsize", None)
        assert cmd[-1] in _OUT, cmd[-1]
        s = _server()
        self.p = subprocess.Popen([*cmd[:-1], f"tcp://127.0.0.1:{s.getsockname()[1]}"], stdout=subprocess.DEVNULL, **kw)
        self.c = _accept(s, self.p)
        s.close()
        self.stdout = self.c.makefile("rb", buffering=1 << 22) if self.c is not None else _NullOut()

    def kill(self) -> None:
        try:
            self.stdout.close()
            if self.c is not None:
                self.c.close()
        except OSError:
            pass
        self.p.kill()

    def wait(self, timeout: float | None = None) -> int:
        return self.p.wait(timeout)

    def poll(self):
        return self.p.poll()

    @property
    def returncode(self):
        return self.p.returncode
