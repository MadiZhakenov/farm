"""Один писатель на NAS за раз (29.12: NAS виснет от параллельной записи). Замок — файл в общей папке ПК:
output/_work/nas_jobs/.nas_write.lock (O_EXCL), внутри — кто и когда. Старше 3 ч — считается брошенным.
  from nas_write_lock import nas_lock
  with nas_lock("2677 карусели"): ...запись на NAS..."""
import contextlib, os, socket, time
from pathlib import Path

LOCK = Path(__file__).resolve().parent / "output" / "_work" / "nas_jobs" / ".nas_write.lock"


@contextlib.contextmanager
def nas_lock(who: str, stale_h: float = 3.0):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            fd = os.open(str(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{who} · {socket.gethostname()} · {time.strftime('%d.%m %H:%M:%S')}".encode("utf-8"))
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - LOCK.stat().st_mtime > stale_h * 3600:
                    LOCK.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            time.sleep(15)
    try:
        yield
    finally:
        LOCK.unlink(missing_ok=True)
