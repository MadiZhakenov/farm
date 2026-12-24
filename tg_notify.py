"""Телеграм-бот: уведомление о полностью сданном проекте и о новых тестах (юзер 19.12).

Одно сообщение = один проект: альбом из папки примера output/_примеры/<ID название>/ (ролики; у каруселей — ОДНА
карусель, по одному фото на слайд) и подпись — текст подпись.txt (заголовок и пути на NAS).

Шлёт сам progress_server (tg_loop), когда во вкладке «Сдано» проект стал «ok»: все папки на NAS по числам, без .part и
брака, запись закончилась ≥ 10 мин назад. Повторно — только если у проекта появились новые папки (добор).

Настройки бота — output/_work/tg_bot.json {token, chat_id, username}; в git не попадает (output/ в .gitignore).
Чтобы подключить: положить туда {"token": "<токен от BotFather>"} и нажать у бота /start — дашборд сам возьмёт chat_id
(первый /start), напишет «бот привязан» и пришлёт последний сданный проект как пример.
    python tg_notify.py --link              привязать: chat_id из последнего /start боту
    python tg_notify.py "<папка примера>"   отправить проект вручную (имя папки в output/_примеры или путь)
    python tg_notify.py --resend <ID>       правки по сданному: новый альбом сдачи (если ролики примера изменились)
    python tg_notify.py --test <ID>         отправить тесты output/_work/<ID>/test/ (как при появлении во вкладке «Тесты»)
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
EXAMPLES = OUT / "_примеры"
CONF = OUT / "_work" / "tg_bot.json"
STATE = OUT / "_work" / "tg_sent.json"
LOG = OUT / "_work" / "tg_notify.log"
CACHE = OUT / "_work" / "_tg_cache"
VID = {".mp4", ".mov", ".m4v"}
IMG = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UP = 49 * 1024 * 1024                                  # бот загружает файл до 50 МБ
ALBUM_MAX = 45 * 1024 * 1024                               # и весь альбом одним запросом — тоже до 50 МБ (2452: 175 МБ не принял)
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def conf() -> dict | None:
    try:
        c = json.loads(CONF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return c if c.get("token") else None


def log(msg: str) -> None:
    c = conf() or {}
    if c.get("token"):
        msg = msg.replace(c["token"], "***")              # токен в журнал не пишем
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%d.%m %H:%M:%S ") + msg + "\n")


def call(method: str, data: dict | None = None, files: dict | None = None, timeout: float = 60) -> dict:
    c = conf()
    if not c:
        return {"ok": False, "description": "бот не настроен (нет output/_work/tg_bot.json)"}
    for _ in range(4):
        try:
            r = requests.post(f"https://api.telegram.org/bot{c['token']}/{method}", data=data, files=files, timeout=timeout)
            j = r.json()
        except (requests.RequestException, ValueError) as e:
            j = {"ok": False, "description": str(e).replace(c["token"], "***")}
        if j.get("ok") or (j.get("parameters") or {}).get("retry_after") is None:
            return j
        time.sleep(min(60, j["parameters"]["retry_after"] + 1))   # слишком часто — Телеграм просит подождать
    return j


def natural(s: str) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def media_of(ex: Path) -> list[Path]:
    """Ролики папки примера + ОДНА карусель (по фото на слайд), всего ≤ 10 — столько влезает в один альбом."""
    files = sorted((f for f in ex.iterdir() if f.is_file() and ".part" not in f.name.lower()), key=lambda f: natural(f.name))
    vids = [f for f in files if f.suffix.lower() in VID]
    groups: dict[str, dict] = {}                           # карусель → {слайд: файл}
    for d in sorted((d for d in ex.iterdir() if d.is_dir() and not d.name.startswith(("_", "."))), key=lambda d: natural(d.name)):
        imgs = sorted((f for f in d.iterdir() if f.suffix.lower() in IMG), key=lambda f: natural(f.name))
        if imgs:
            groups[f"0:{d.name}"] = {i: f for i, f in enumerate(imgs)}
    for f in files:
        if f.suffix.lower() not in IMG:
            continue
        m = re.match(r"sort_(\d+)_(.+)$", f.stem)          # sort_<слайд>_<карусель>_<ID>.jpg
        k, slide = (f"1:{m.group(2)}", int(m.group(1))) if m else ("2:", len(groups.get("2:", {})))
        groups.setdefault(k, {}).setdefault(slide, f)
    car = []
    if groups:
        first = groups[min(groups, key=natural)]
        car = [first[s] for s in sorted(first)]
    return (car + vids)[:10]


def caption(ex: Path) -> str:
    """Текст подпись.txt: заголовок жирным, пути на NAS — моноширинно (в Телеграме копируются касанием)."""
    try:
        lines = (ex / "подпись.txt").read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        lines = [ex.name]
    out, title = [], False
    for x in lines:
        x = x.rstrip()
        if not x:
            out.append("")
        elif x.lstrip().startswith("\\\\"):
            path, _, rest = x.strip().partition(" (")
            g = re.search(r"https://drive\.google\.com/[^\s)]+", rest)
            out.append(f"<code>{html.escape(path, quote=False)}</code>" +
                       (f' ( <a href="{html.escape(g.group(0))}">{html.escape(g.group(0), quote=False)}</a> )' if g else ""))
        elif not title:
            out.append(f"<b>{html.escape(x.strip(), quote=False)}</b>")
            title = True
        else:
            out.append(html.escape(x, quote=False))
    return "\n".join(out).strip()


def video_info(f: Path) -> dict:
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height:format=duration", "-of", "json", str(f)],
                           capture_output=True, timeout=30, creationflags=NO_WIN)
        j = json.loads(r.stdout or b"{}")
        s = (j.get("streams") or [{}])[0]
        return dict(width=int(s.get("width") or 0), height=int(s.get("height") or 0),
                    duration=round(float((j.get("format") or {}).get("duration") or 0)))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def pix_fmt(f: Path) -> str:
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt",
                            "-of", "csv=p=0", str(f)], capture_output=True, timeout=30, creationflags=NO_WIN)
        return r.stdout.decode().strip().strip(",")
    except (OSError, subprocess.SubprocessError):
        return ""


def _cached(f: Path, suffix: str) -> Path:
    import hashlib
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / (hashlib.sha1(f"{f}|{f.stat().st_mtime_ns}".encode()).hexdigest()[:20] + suffix)


def thumb(f: Path) -> Path | None:
    """Обложка ролика ≤ 320 px (так требует Телеграм), кадр на 0,8 с."""
    t = _cached(f, ".jpg")
    if not t.exists():
        subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", "0.8", "-i", str(f), "-frames:v", "1", "-vf",
                        "scale='if(gt(iw,ih),320,-2)':'if(gt(iw,ih),-2,320)'", "-q:v", "4", str(t)],
                       capture_output=True, timeout=60, creationflags=NO_WIN)
    return t if t.exists() and t.stat().st_size else None


def album_caps(items: list[Path]) -> dict[Path, int]:
    """Сколько байт можно каждому ролику, чтобы альбом влез в ALBUM_MAX: маленькие как есть, большие — поровну."""
    size = {f: f.stat().st_size for f in items}
    if sum(size.values()) <= ALBUM_MAX:
        return {}
    budget = ALBUM_MAX - sum(s for f, s in size.items() if f.suffix.lower() not in VID)
    vids = sorted((f for f in items if f.suffix.lower() in VID), key=size.get)
    caps = {}
    for k, f in enumerate(vids):
        share = budget / (len(vids) - k)
        if size[f] > share:
            caps[f] = int(share)
        budget -= min(size[f], share)
    return caps


def upload_copy(f: Path, cap: int | None = None) -> Path:
    """Копия ролика для Телеграма, если он больше лимита (файл ≤ 49 МБ, весь альбом ≤ 45 МБ): NVENC под нужный размер.
    Оригинал в папке примера не меняется."""
    cap = min(cap or MAX_UP, MAX_UP)
    if f.stat().st_size <= cap and pix_fmt(f) in ("yuv420p", "yuvj420p", ""):
        return f
    t = _cached(f, f".{cap // 1024}.420.mp4")             # 2129 (21.12): RGB/4:4:4 исходник → копия тоже 4:4:4, размер
                                                           # не ужимался, а iPhone такое не играет — всегда yuv420p
    dur = max(1.0, float(video_info(f).get("duration") or 1))
    for k in (0.9, 0.75, 0.6):                             # не влезло — ещё ниже битрейт
        if t.exists():
            break
        br = max(500_000, min(8_000_000, int(cap * 8 / dur * k) - 128_000))
        w = 1080 if br >= 3_500_000 else 720                # на низком битрейте 720 смотрится чище
        tmp = t.with_suffix(".tmp.mp4")
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(f), "-vf", f"scale='min({w},iw)':-2,format=yuv420p", "-c:v", "h264_nvenc",
                        "-preset", "p5", "-b:v", str(br), "-maxrate", str(br), "-bufsize", str(2 * br), "-c:a", "aac",
                        "-b:a", "128k", "-movflags", "+faststart", str(tmp)], capture_output=True, timeout=900, creationflags=NO_WIN)
        if tmp.exists() and 0 < tmp.stat().st_size <= cap:
            tmp.replace(t)
        else:
            tmp.unlink(missing_ok=True)
    return t if t.exists() else f


def update_caption(mid: int, cap: str, old: str, label: str) -> dict:
    """Подпись уже отправленного проекта поменялась (добавили ссылку Google Drive у IG): правим подпись того же сообщения
    и коротко отвечаем на него новыми строками — чтобы пришло уведомление. Одно сообщение на проект остаётся одним."""
    c = conf()
    if not c or not c.get("chat_id"):
        return {"ok": False, "msg": "бот не привязан"}
    r = call("editMessageCaption", data=dict(chat_id=c["chat_id"], message_id=mid, caption=cap[:1024], parse_mode="HTML"))
    ok = bool(r.get("ok")) or "not modified" in str(r.get("description", ""))
    if ok:
        was = set(old.splitlines())
        add = [x for x in cap.splitlines() if x.strip() and x not in was]
        if add:
            call("sendMessage", data=dict(chat_id=c["chat_id"], reply_to_message_id=mid, parse_mode="HTML",
                                          disable_web_page_preview="true", text="🔗 Обновлено:\n" + "\n".join(add)))
    log(f"{label}: подпись обновлена — {'ок' if ok else r.get('description')}")
    return {"ok": ok}


DUP_WINDOW = 900                                           # тот же альбом за 15 мин второй раз не шлём


class _SendLock:
    """Один отправитель альбома сдачи за раз на все процессы (сервер дашборда, ClickUp «готово», цепочки):
    24.12 2517 — сервер (новые папки в подписи) и ClickUp «готово» прислали один альбом дважды с разницей 13 с."""
    P = STATE.with_name("tg_send.lock")

    def __enter__(self):
        import os
        t0 = time.time()
        while True:
            try:
                os.close(os.open(self.P, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - self.P.stat().st_mtime > 600:      # залип после убитого процесса
                        self.P.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.time() - t0 > 900:
                    raise TimeoutError("tg_send.lock занят 15 мин")
                time.sleep(1)

    def __exit__(self, *a):
        self.P.unlink(missing_ok=True)


def _links_of(ex: Path) -> set:
    txt = (ex / "подпись.txt").read_text(encoding="utf-8") if (ex / "подпись.txt").exists() else ""
    return {l.split(" ( ")[0].strip().lower() for l in txt.splitlines() if l.startswith(chr(92) * 2)}


def recent_same(ex: Path) -> float | None:
    """Этот же альбом (те же ролики) уже ушёл за последние 15 мин → сколько секунд назад, иначе None."""
    rec = (sent() or {}).get(ex.name) or {}
    if rec.get("mid") and rec.get("media") == media_sig(ex) and time.time() - rec.get("t", 0) < DUP_WINDOW:
        return time.time() - rec["t"]
    return None


def send_project(ex: Path) -> dict:
    """Одно сообщение на проект: альбом + подпись. → {ok, msg, message_id}. Под общим замком: если те же ролики
    уже отправлены за 15 мин (другим процессом) — не шлём ({ok, dup: True}); отправленное сразу пишем в журнал."""
    with _SendLock():
        ago = recent_same(ex)
        if ago is not None:
            log(f"{ex.name}: этот альбом уже отправлен {ago:.0f} с назад — второй раз не шлю")
            rec = sent()[ex.name]
            return {"ok": True, "dup": True, "message_id": rec["mid"], "msg": f"уже отправлен {ago:.0f} с назад"}
        r = send_album(media_of(ex), caption(ex), ex.name)
        if r.get("ok"):
            st = sent()
            if st is not None:
                old = st.get(ex.name) or {}
                st[ex.name] = {**old, "links": sorted(_links_of(ex) | set(old.get("links", []))), "t": time.time(),
                               "mid": r.get("message_id"), "cap": caption(ex), "media": media_sig(ex), "prev_mid": old.get("mid"),
                               "prev_cap": old.get("cap")}
                save_sent(st)
        return r


def send_album(items: list[Path], cap: str, label: str) -> dict:
    """Альбом (≤ 10 файлов) + подпись HTML одним сообщением. → {ok, msg, message_id}"""
    c = conf()
    if not c or not c.get("chat_id"):
        return {"ok": False, "msg": "бот не привязан (нет chat_id)"}
    long_cap = len(cap) > 1024                             # подпись альбома — до 1024 знаков
    opened, files, media = [], {}, []
    caps = album_caps(items)
    try:
        for i, f in enumerate(items):
            if f.suffix.lower() in VID:
                up = upload_copy(f, caps.get(f))
                m = dict(type="video", media=f"attach://f{i}", supports_streaming=True, **video_info(up))
                th = thumb(up)
                if th:
                    files[f"t{i}"] = (th.name, opened.append(open(th, "rb")) or opened[-1], "image/jpeg")
                    m["thumbnail"] = f"attach://t{i}"
            else:
                up = f
                m = dict(type="photo", media=f"attach://f{i}")
            files[f"f{i}"] = (up.name, opened.append(open(up, "rb")) or opened[-1])
            media.append(m)
        if media and not long_cap:
            media[0].update(caption=cap, parse_mode="HTML")
        if len(media) >= 2:
            r = call("sendMediaGroup", data=dict(chat_id=c["chat_id"], media=json.dumps(media)), files=files, timeout=900)
            mid = (r.get("result") or [{}])[0].get("message_id") if r.get("ok") else None
        elif media:
            m = media[0]
            data = dict(chat_id=c["chat_id"], **{k: (str(v).lower() if isinstance(v, bool) else v)
                                                for k, v in m.items() if k not in ("type", "media")})
            if "thumbnail" in data:
                data["thumbnail"] = "attach://t0"
            kind = "video" if m["type"] == "video" else "photo"
            fl = {kind: files["f0"], **({"t0": files["t0"]} if "t0" in files else {})}
            r = call("sendVideo" if kind == "video" else "sendPhoto", data=data, files=fl, timeout=900)
            mid = (r.get("result") or {}).get("message_id") if r.get("ok") else None
        else:
            r = call("sendMessage", data=dict(chat_id=c["chat_id"], text=cap[:4096], parse_mode="HTML",
                                             disable_web_page_preview="true"))
            mid = (r.get("result") or {}).get("message_id") if r.get("ok") else None
            long_cap = False
        if r.get("ok") and long_cap:                       # длинный текст — ответом на альбом
            call("sendMessage", data=dict(chat_id=c["chat_id"], text=cap[:4096], parse_mode="HTML",
                                          reply_to_message_id=mid, disable_web_page_preview="true"))
    finally:
        for fh in opened:
            fh.close()
    ok = bool(r.get("ok"))
    msg = "отправлено" if ok else f"Телеграм: {r.get('description')}"
    log(f"{label}: {len(items)} файлов — {msg}")
    return {"ok": ok, "msg": msg, "message_id": mid}


# ---- тесты (юзер 19.12): новые тесты во вкладке «🧪 Тесты» → одно сообщение: альбом тестов + название, пояснение и
# ссылка на вкладку. Кнопок нет — оценка и «Да, запускай / Нет, переделать» на сайте. Переделанные тесты (новые файлы в
# той же папке) — новым сообщением. Что отправлено — output/_work/tg_tests_sent.json {ID: {sig, t, mid}}.
TESTS_STATE = OUT / "_work" / "tg_tests_sent.json"
SITE = "https://farm.tailc28e61.ts.net"


def test_media(tid: str) -> tuple[list[Path], str]:
    """Файлы теста для альбома: ОДНА карусель (по фото на слайд) + ролики, ≤ 10; и строка «здесь k из n», если не все."""
    import tests_tab
    d = OUT / "_work" / tid / "test"
    its = tests_tab.items(tid)
    vids = [d / i["files"][0] for i in its if i["v"]]
    cars = [i for i in its if not i["v"]]
    car = [d / r for r in cars[0]["files"]] if cars else []
    media = (car + vids)[:10]
    nv = sum(1 for f in media if f.suffix.lower() in VID)
    more = []
    if nv < len(vids):
        more.append(f"роликов {nv} из {len(vids)}")
    if len(cars) > 1 or (car and len(media) < len(car)):
        more.append(f"каруселей 1 из {len(cars)}")
    return media, ("Здесь " + ", ".join(more) + " — все на сайте.") if more else ""


def test_answer(tid: str) -> str:
    """Юзер уже ответил на сайте по этим файлам (ответ позже самых новых файлов) → строка для подписи."""
    import tests_tab
    try:
        r = json.loads((OUT / "_work" / "test_reviews.json").read_text(encoding="utf-8")).get(tid) or {}
    except (OSError, ValueError):
        return ""
    d = OUT / "_work" / tid / "test"
    newest = max((d / f).stat().st_mtime for i in tests_tab.items(tid) for f in i["files"] if (d / f).exists()) \
        if tests_tab.items(tid) else 0
    t = max([x.get("t", 0) for x in r.get("sent") or []] + [0])
    v = {"yes": "✅ Да, запускай", "no": "❌ Нет, переделать"}.get(r.get("verdict") or "")
    return f"Ответ на сайте уже есть: {v}" if v and t > newest else ""


def test_caption(tid: str, again: bool = False, more: str = "") -> str:
    import tests_tab
    ans = test_answer(tid)
    more = "\n".join(x for x in (ans, more) if x)
    info = tests_tab._info(OUT / "_work" / tid / "test")
    t = tests_tab.review_titles().get(tid) or {}
    title = (info.get("title") or t.get("title") or "").strip()
    num = (re.match(r"\d+", tid) or [tid])[0]
    if num not in title:
        title = f"{tid} · {title}" if title else tid
    head = f"🧪 <b>{'Новые тесты' if again else 'Тесты'}</b> · {html.escape(title, quote=False)}"
    tail = ([html.escape(more, quote=False)] if more else []) + [f'<a href="{SITE}/tests#{tid}">Оценить на сайте →</a>']
    note = (info.get("note") or t.get("note") or "").strip()
    room = 1000 - len(head) - sum(len(x) + 2 for x in tail)
    if note and room > 40:
        note = note if len(note) <= room else note[:room - 1].rstrip() + "…"
        return "\n\n".join([head, html.escape(note, quote=False)] + tail)
    return "\n\n".join([head] + tail)


def test_sig(tid: str) -> str:
    """Отпечаток набора тестов: имена, размеры, время файлов — новые файлы в папке = новые тесты."""
    import hashlib
    import tests_tab
    d = OUT / "_work" / tid / "test"
    rows = []
    for i in tests_tab.items(tid):
        for r in i["files"]:
            try:
                st = (d / r).stat()
            except OSError:
                continue
            rows.append(f"{r}|{st.st_size}|{st.st_mtime_ns}")
    return hashlib.sha1("\n".join(sorted(rows)).encode()).hexdigest()[:16]


def tests_sent() -> dict:
    """Что из тестов уже отправлено. Первый раз — все уже лежащие тесты считаются отправленными (без потока сообщений)."""
    try:
        return json.loads(TESTS_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    import tests_tab
    now = time.time()
    st = {s["id"]: dict(sig=test_sig(s["id"]), t=now, init=True) for s in tests_tab.sets({})}
    save_tests_sent(st)
    return st


def save_tests_sent(d: dict) -> None:
    TESTS_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = TESTS_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(TESTS_STATE)


def send_test(tid: str, record: bool = True) -> dict:
    st = tests_sent()
    prev = st.get(tid)
    media, more = test_media(tid)
    r = send_album(media, test_caption(tid, again=bool(prev and not prev.get("init")), more=more), f"тесты {tid}")
    if r["ok"] and record:
        st = tests_sent()
        st[tid] = dict(sig=test_sig(tid), t=time.time(), mid=r.get("message_id"))
        save_tests_sent(st)
    return r


# ---- что уже отправлено ---------------------------------------------------------------------------------------
def sent() -> dict | None:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_sent(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def media_sig(ex: Path) -> str:
    """Отпечаток содержимого роликов примера (что именно видит юзер в альбоме сдачи)."""
    import hashlib
    h = hashlib.md5()
    for f in media_of(ex):
        h.update(f.name.encode() + hashlib.md5(f.read_bytes()).digest())
    return h.hexdigest()


def record(ex: Path, r: dict) -> None:
    """Альбом отправлен вручную или цепочкой → записать, иначе ClickUp «готово» и сервер дашборда пришлют его ещё раз
    (24.12: 2587/2588/2591 пришли юзеру по 3–4 раза)."""
    txt = (ex / "подпись.txt").read_text(encoding="utf-8") if (ex / "подпись.txt").exists() else ""
    links = {l.split(" ( ")[0].strip().lower() for l in txt.splitlines() if l.startswith(chr(92) * 2)}
    st = sent()
    if st is None:                                         # первый запуск — журнал заводит сервер
        return
    old = st.get(ex.name) or {}
    st[ex.name] = {**{k: v for k, v in old.items() if k not in ("revise", "init")},
                   "links": sorted(links | set(old.get("links", []))), "t": time.time(), "mid": r.get("message_id"),
                   "cap": caption(ex), "media": media_sig(ex)}
    save_sent(st)


def example_of(pid: str) -> Path | None:
    """Папка примера проекта: output/_примеры/<ID …>."""
    ds = [d for d in EXAMPLES.iterdir() if d.is_dir() and d.name.split(" ")[0] == str(pid)] if EXAMPLES.is_dir() else []
    return max(ds, key=lambda d: d.stat().st_mtime) if ds else None


def mark_revision(pid: str) -> bool:
    """Сданный проект вернули в работу (правки): запомнить, какие ролики уже ушли, — на «готово» уйдёт новый альбом."""
    ex, st = example_of(pid), sent() or {}
    rec = st.get(ex.name) if ex else None
    if not rec or rec.get("revise"):
        return False
    rec.update(revise=time.time(), media=rec.get("media") or media_sig(ex))
    save_sent(st)
    return True


def resend(pid: str, force: bool = False) -> dict:
    """Правки по сданному готовы → НОВЫЙ альбом сдачи с новыми роликами (юзер 23.12, 2562: «я же жду не тест, а сообщения,
    где сдачи… там медиа неправильная»). → {ok, state: sent | same | none, msg}. same — ролики в папке примера прежние:
    не шлём старое второй раз, сначала обновить папку примера."""
    ex, st = example_of(pid), sent() or {}
    rec = st.get(ex.name) if ex else None
    if not rec:
        return {"ok": False, "state": "none", "msg": "альбома сдачи по проекту ещё не было"}
    sig = media_sig(ex)
    if rec.get("media"):
        changed = sig != rec["media"]
    else:                                                  # отправлял сервер — отпечатка нет: ролики новее отправки?
        changed = any(f.stat().st_mtime > rec.get("t", 0) for f in media_of(ex))
    if not changed and not force:
        ago = recent_same(ex)
        if ago is not None:                                # те же новые ролики только что отправил другой процесс
            st = sent() or {}
            st[ex.name] = {k: v for k, v in st[ex.name].items() if k != "revise"}
            save_sent(st)
            return {"ok": True, "state": "recent", "msg": f"этот альбом уже отправлен {ago:.0f} с назад"}
        return {"ok": False, "state": "same", "msg": "ролики в папке примера те же, что уже отправлены"}
    old = dict(rec)
    cap = caption(ex)
    r = send_project(ex)
    if r["ok"] and not r.get("dup"):
        st = sent() or {}
        st[ex.name] = {k: v for k, v in st.get(ex.name, {}).items() if k != "revise"}
        save_sent(st)
        if old.get("mid") and old.get("mid") != r.get("message_id") and conf():   # прежний альбом — пометить старым
            call("editMessageCaption", data=dict(chat_id=conf()["chat_id"], message_id=old["mid"], parse_mode="HTML",
                                                 caption=("⚠️ Старая версия, до правок — новая ниже\n\n" + (old.get("cap") or cap))[:1024]))
    return {**r, "state": ("recent" if r.get("dup") else "sent") if r["ok"] else "error"}


def link() -> dict:
    """chat_id — из последнего сообщения боту (/start в Телеграме)."""
    r = call("getUpdates", data=dict(timeout=0))
    chats = [m["chat"] for u in r.get("result") or [] if (m := u.get("message") or {}).get("chat", {}).get("type") == "private"
             and str(m.get("text") or "").startswith("/start")]
    if not chats:
        return {"ok": False, "msg": "боту ещё никто не нажал /start"}
    c = conf()
    c["chat_id"] = chats[-1]["id"]
    c.setdefault("username", (call("getMe").get("result") or {}).get("username", ""))
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CONF)
    return {"ok": True, "msg": f"привязан к {chats[-1].get('first_name', '')} (@{chats[-1].get('username', '')})"}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--link"]:
        print(link()["msg"])
    elif a[:1] == ["--test"] and a[1:]:
        print(send_test(a[1])["msg"])
    elif a[:1] == ["--resend"] and a[1:]:
        print(resend(a[1], force="--force" in a)["msg"])
    elif a:
        p = Path(a[0])
        p = p if p.is_dir() else EXAMPLES / a[0]
        r = send_project(p)
        if r["ok"]:
            record(p, r)
        print(r["msg"])
    else:
        print(__doc__)
