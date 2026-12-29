"""Автопроверка перед «Сдано» и вкладка «🔎 Проверки» (юзер 29.12: «проверка до сдано — это ты сам должен проверять очень
быстро… а вкладку больше как факт-чекинг и мониторинг проверок своих»).

Проект появился во «Сдано» (подпись.txt в output/_примеры/<ID …>/) → сервер дашборда сам запускает проверку:
  A. копия на ПК: каждый файл открывается, размер кадра и к/с, звук, длительность, чёрный экран, тишина в конце, одинаковые;
  B. NAS: каждый файл читается обратно (мимо кэша Windows) и сверяется с копией на ПК байт в байт.
Битая копия на NAS, а на ПК целая → перекладывает сам (под замком nas_write_lock, временное имя → сверка → замена).
Пока проверка не прошла — проект «🔎 проверяется»: альбом в Телеграм и «готово» в ClickUp ждут. Нашла брак, который копией
не починить, → «⚠ проверка нашла брак», карточка «починить» во вкладке «Решения». Сломалась сама проверка (NAS завис) —
сдачу не держит: через FAIL_AFTER пропускает с пометкой «не проверено».

    python check_tab.py <ID>            проверить сданный проект заново (после правок); на NAS ничего не меняет
    python check_tab.py <ID> --fix      то же + переложить битые копии
Журнал: output/_work/_checks/<папка примера>.json
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
EXAMPLES = OUT / "_примеры"
DIR = OUT / "_work" / "_checks"
SINCE = DIR / "since.json"                                 # с какого времени сдачи ждут проверку (старые не трогаем)
VID = {".mp4", ".mov", ".m4v"}
IMG = {".jpg", ".jpeg", ".png", ".webp"}
SKIP_DIRS = ("_", ".", "@", "#")                           # _published, _reserved — команда постинга уже забрала
UNC = re.compile(r"\\\\[^\\\s]+\\[^\s,;\"'«»]+")
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
STUCK = 300                                                # с без движения → проверка зависла
FAIL_AFTER = 1800                                          # с от сдачи: проверка так и не смогла — сдачу не держим
FF_JOBS = 5


def key(d: str) -> str:
    return re.sub(r"[^\w.-]+", "_", d)[:90]


def load(d: str) -> dict:
    try:
        return json.loads((DIR / f"{key(d)}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(r: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    r["t"] = time.time()
    p = DIR / f"{key(r['dir'])}.json"
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):                                    # страницу в этот миг читают — Windows не даёт заменить
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)


def caption(d: str) -> tuple[str, list[str]]:
    """Заголовок и папки NAS из подпись.txt."""
    try:
        text = (EXAMPLES / d / "подпись.txt").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return d, []
    links: list[str] = []
    for u in UNC.findall(text):
        u = u.rstrip("\\/.")
        if u.lower() not in {x.lower() for x in links}:
            links.append(u)
    return next((x.strip() for x in text.splitlines() if x.strip()), d), links


def listing(base: str) -> dict[str, tuple[str, int]]:
    """Относительное имя → (путь, размер): ролики и слайды папки и её подпапок (кроме _published и т. п.)."""
    out: dict[str, tuple[str, int]] = {}

    def walk(p: str, rel: str, deep: int) -> None:
        with os.scandir(p) as it:
            for e in it:
                if e.is_dir():
                    if deep < 2 and not e.name.startswith(SKIP_DIRS):
                        walk(e.path, rel + e.name + "/", deep + 1)
                elif os.path.splitext(e.name)[1].lower() in VID | IMG and ".part" not in e.name and ".chk" not in e.name:
                    out[rel + e.name] = (e.path, e.stat().st_size)
    walk(base, "", 0)
    return out


# ---------------------------------------------------------------- чтение с NAS мимо кэша Windows
CHUNK = 1 << 20


class Raw:
    """Файл без кэша системы (FILE_FLAG_NO_BUFFERING): сверяем то, что лежит на NAS, а не то, что ПК недавно туда писал."""

    def __init__(self, path: str):
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = k.VirtualAlloc.restype = ctypes.c_void_p
        k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                  ctypes.c_uint32, ctypes.c_void_p]
        k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
        k.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32]
        k.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        self.k = k
        self.h = k.CreateFileW(path, 0x80000000, 7, None, 3, 0x20000000 | 0x08000000, None)
        if self.h in (None, ctypes.c_void_p(-1).value):
            raise OSError(ctypes.get_last_error(), "не открывается")
        self.buf = k.VirtualAlloc(None, CHUNK, 0x3000, 4)

    def read(self) -> bytes:
        n = ctypes.c_uint32(0)
        if not self.k.ReadFile(self.h, self.buf, CHUNK, ctypes.byref(n), None):
            e = ctypes.get_last_error()
            if e == 38:                                    # конец файла
                return b""
            raise OSError(e, "не читается")
        return ctypes.string_at(self.buf, n.value)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.k.CloseHandle(self.h)
        self.k.VirtualFree(self.buf, 0, 0x8000)


def blocks(path: str):
    if os.name == "nt":
        with Raw(path) as f:
            while b := f.read():
                yield b
    else:
        with open(path, "rb") as f:
            while b := f.read(CHUNK):
                yield b


def whole(p: str, size: int) -> str:
    """Без копии на ПК: целый ли файл сам по себе (структура mp4 / конец jpg). '' — целый."""
    try:
        if size < 5000:
            return "пустой"
        with open(p, "rb") as f:
            if os.path.splitext(p)[1].lower() in IMG:
                h = f.read(4)
                f.seek(max(0, size - 65536))
                e = f.read()
                return "" if h[:2] != b"\xff\xd8" or b"\xff\xd9" in e else "обрезан"
            o, box = 0, set()
            while o < size - 8 and len(box) < 12:
                f.seek(o)
                b = f.read(16)
                n, t = int.from_bytes(b[:4], "big"), b[4:8]
                n = int.from_bytes(b[8:16], "big") if n == 1 else size - o if n == 0 else n
                if n < 8 or not t.isalnum():
                    return "сломан внутри"
                box.add(t)
                o += n
            return "обрезан" if o != size else "" if {b"moov", b"mdat"} <= box else "нет картинки внутри"
    except OSError as e:
        return f"не читается ({e.strerror or e})"


def same(nas: str, nsize: int, pc: str, psize: int) -> str:
    """Копия на NAS против файла на ПК, байт в байт. '' — совпала."""
    if nsize != psize:
        return "пустой на NAS" if nsize < 5000 else "другой размер на NAS"
    try:
        with open(pc, "rb") as f:
            for b in blocks(nas):
                if f.read(len(b)) != b:
                    return "копия на NAS испорчена"
            return "копия на NAS обрезана" if f.read(1) else ""
    except OSError as e:
        return f"не читается с NAS ({e.strerror or e})"


# ---------------------------------------------------------------- содержание файла на ПК
def _all_black(out: bytes, err: str, share: float = 1.0) -> bool:
    n = re.findall(rb"^frame=(\d+)", out, re.M)
    return bool(n) and int(n[-1]) > 0 and len(re.findall(r"pblack:", err)) >= share * int(n[-1])


def look_video(p: str) -> dict:
    """Один проход ffmpeg: размер кадра, к/с, звук, длительность, чёрный экран (по опорным кадрам), тишина в конце, громкость."""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-threads", "1", "-skip_frame", "nokey", "-i", p,
                            "-vf", "scale=72:-2:flags=fast_bilinear,blackframe=98:24",
                            "-af", "silencedetect=n=-55dB:d=1,volumedetect", "-progress", "pipe:1", "-f", "null", "-"],
                           capture_output=True, timeout=120, creationflags=NO_WIN | LOW)
    except (OSError, subprocess.SubprocessError) as e:
        return {"err": f"ffmpeg: {type(e).__name__}"}
    s = r.stderr.decode("utf-8", "replace")
    o: dict = {}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", s)
    o["dur"] = round(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]), 2) if m else 0.0
    m = re.search(r"Stream #\S+.*?Video:.*?, (\d{2,5})x(\d{2,5}).*?([\d.]+) fps", s)
    if not m or not o["dur"]:
        return {"err": "не открывается"}
    o.update(w=int(m[1]), h=int(m[2]), fps=float(m[3]), a=bool(re.search(r"Stream #\S+.*?Audio:", s)))
    if _all_black(r.stdout, s):                            # опорные кадры все чёрные (их может быть 1–2) → смотрим каждый кадр
        try:
            r2 = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", p, "-an", "-vf",
                                 "scale=72:-2:flags=fast_bilinear,blackframe=98:24", "-progress", "pipe:1", "-f", "null", "-"],
                                capture_output=True, timeout=120, creationflags=NO_WIN | LOW)
            if _all_black(r2.stdout, r2.stderr.decode("utf-8", "replace"), 0.85):
                o["black"] = True
        except (OSError, subprocess.SubprocessError):
            pass
    m = re.search(r"mean_volume: (-?[\d.]+|-inf)", s)
    o["vol"] = -99.0 if not m or m[1] == "-inf" else float(m[1])
    st, en = re.findall(r"silence_start: (-?[\d.]+)", s), re.findall(r"silence_end: ([\d.]+)", s)
    if st and (len(en) < len(st) or float(en[-1]) > o["dur"] - 0.15):
        o["tail"] = round(o["dur"] - max(0.0, float(st[-1])), 1)
    if r.returncode or re.search(r"Error submitting|Invalid data found|corrupt|Error while decoding", s):
        o["dec"] = True
    return o


def look_image(p: str) -> dict:
    from PIL import Image
    try:
        with Image.open(p) as im:
            im.load()
            return dict(w=im.width, h=im.height)
    except Exception as e:  # noqa: BLE001 — любой отказ открыть картинку = брак
        return {"err": f"не открывается ({type(e).__name__})"}


def digest(p: str) -> str:
    h = hashlib.blake2b(digest_size=12)
    with open(p, "rb") as f:
        while b := f.read(CHUNK):
            h.update(b)
    return h.hexdigest()


def common(v: list):
    return max(set(v), key=v.count) if v else None


def names(v: list[str], n: int = 4) -> str:
    v = [x.rsplit("/", 1)[-1] for x in v]
    return ", ".join(v[:n]) + (f" и ещё {len(v) - n}" if len(v) > n else "")


def content(files: dict[str, tuple[str, int]], tick) -> tuple[list[str], list[str], dict, list[str]]:
    """Проверка A по всем файлам папки → (брак, замечания, сводка, какие файлы негодны уже на ПК)."""
    vids = [k for k in files if os.path.splitext(k)[1].lower() in VID]
    imgs = [k for k in files if k not in set(vids)]
    res: dict[str, dict] = {}

    def one(k: str) -> None:
        p = files[k][0]
        r = look_video(p) if k in vset else look_image(p)
        r["d"] = digest(p)
        res[k] = r
        tick()
    vset = set(vids)
    with ThreadPoolExecutor(FF_JOBS) as ex:
        list(ex.map(one, list(files)))
    bad, note = [], []
    err = [k for k in files if res[k].get("err")]
    if err:
        bad.append(f"не открываются: {len(err)} ({names(err)})")
    good = [k for k in vids if k not in set(err)]
    info: dict = {"n": len(files), "vid": len(vids), "img": len(imgs)}
    if good:
        size = common([(res[k]["w"], res[k]["h"]) for k in good])
        fps = common([res[k]["fps"] for k in good])
        info.update(size=f"{size[0]}×{size[1]}", fps=fps)
        x = [k for k in good if (res[k]["w"], res[k]["h"]) != size]
        if x:
            bad.append(f"другой размер кадра: {len(x)} ({names(x)})")
        if size != (1080, 1920):
            note.append(f"кадр {size[0]}×{size[1]}, а не 1080×1920")
        x = [k for k in good if abs(res[k]["fps"] - fps) > 0.05]
        if x or abs(fps - 30) > 0.05:
            note.append(f"к/с: {fps:g}" + (f", у {len(x)} другое ({names(x)})" if x else ""))
        x = [k for k in good if not res[k]["a"]]
        if x and len(x) < len(good):
            bad.append(f"без звука: {len(x)} ({names(x)})")
        elif x:
            note.append("все ролики без звука")
        info["snd"] = len(good) - len(x)
        x = [k for k in good if res[k]["a"] and res[k]["vol"] < -45]
        if x:
            (note if len(x) == len(good) else bad).append(f"звук почти не слышно: {len(x)} ({names(x)})")
        x = [k for k in good if res[k].get("black")]
        if x:
            bad.append(f"чёрный экран: {len(x)} ({names(x)})")
        x = [k for k in good if res[k].get("dec")]
        if x:
            bad.append(f"ошибки внутри файла: {len(x)} ({names(x)})")
        x = [k for k in good if res[k].get("tail", 0) >= 2 and res[k]["vol"] >= -45]
        if x:
            note.append(f"тишина в конце ≥ 2 с: {len(x)} ({names(x)}), до {max(res[k]['tail'] for k in x):g} с")
        ds = sorted(res[k]["dur"] for k in good)
        info["dur"] = [ds[0], ds[len(ds) // 2], ds[-1]]
        med = ds[len(ds) // 2]
        x = [k for k in good if res[k]["dur"] < 0.5 * med]
        if x:
            note.append(f"вдвое короче остальных: {len(x)} ({names(x)})")
    ok_i = [k for k in imgs if k not in set(err)]
    if ok_i:
        size = common([(res[k]["w"], res[k]["h"]) for k in ok_i])
        info["isize"] = f"{size[0]}×{size[1]}"
        x = [k for k in ok_i if (res[k]["w"], res[k]["h"]) != size]
        if x:
            bad.append(f"слайды другого размера: {len(x)} ({names(x)})")
    grp: dict[str, list] = {}                              # ролик сам по себе, карусель — всеми слайдами сразу
    for k in files:
        if k in vset:
            grp[k] = [res[k]["d"]]
        else:
            m = re.match(r"(sort)_\d+_(\d+)_", k)
            g = m[2] if m else k.rsplit("/", 1)[0] if "/" in k else k
            grp.setdefault("кар. " + g, []).append(res[k]["d"])
    twins: dict[tuple, list] = {}
    for g, v in grp.items():
        twins.setdefault(tuple(sorted(v)), []).append(g)
    dup = [v for v in twins.values() if len(v) > 1]
    info["dup"] = sum(len(v) - 1 for v in dup)
    rot = [k for k in files if res[k].get("err") or res[k].get("black") or res[k].get("dec")]
    if dup:
        note.append(f"одинаковых: {info['dup']} ({'; '.join(' = '.join(x.rsplit('/', 1)[-1] for x in v[:2]) for v in dup[:2])})")
    return bad, note, info, rot


# ---------------------------------------------------------------- проект целиком
def local_index(pid: str, folder: str) -> dict[str, list[tuple[str, int]]]:
    """Имя файла → где он на ПК: сначала одноимённая папка, потом остальные папки этого проекта (кусок _p1 собран из общей)."""
    dirs = [OUT / folder] + [d for d in OUT.glob(f"{pid}_*") if d.is_dir() and d.name != folder] if pid else [OUT / folder]
    idx: dict[str, list] = {}
    for d in dirs:
        if d.is_dir():
            for rel, x in listing(str(d)).items():
                idx.setdefault(rel, []).append(x)
    return idx


def recopy(pc: str, nas: str) -> str:
    """Целый файл с ПК → на NAS вместо испорченного: временное имя, сверка, замена. '' — получилось."""
    import shutil
    tmp = nas + ".part"
    try:
        shutil.copyfile(pc, tmp)
        n = os.path.getsize(pc)
        w = same(tmp, os.path.getsize(tmp), pc, n)
        if w:
            os.unlink(tmp)
            return w
        os.replace(tmp, nas)
        return ""
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return f"не переложился ({e.strerror or e})"


def run(d: str, fix: bool = False, pre: bool = False, by: str = "auto", raw: str = "ok") -> dict:
    """pre — только проверка A, пока файлы ещё едут на NAS; потом обычный запуск берёт её готовой."""
    title, links = caption(d)
    m = re.match(r"\s*(\d{3,5})", d)
    pid = m[1] if m else ""
    old = load(d)
    r = dict(dir=d, id=pid, title=title, links=links, state="run", by=by, t0=time.time(), pid=os.getpid(), step="", done=0,
             total=0, folders=[], bad=[], note=[], fixed=0, raw=raw, crash=old.get("crash", 0), a=old.get("a") or {})
    last = [0.0]
    lk = threading.Lock()

    def tick(n: int = 1) -> None:
        with lk:
            r["done"] += n
            if time.time() - last[0] > 0.7:
                last[0] = time.time()
                save(r)

    def step(s: str, total: int) -> None:
        r.update(step=s, done=0, total=total)
        save(r)
    for link in links:
        name = link.rstrip("\\").rsplit("\\", 1)[-1]
        f: dict = dict(name=name, bad=[], note=[], fixed=[])
        idx = local_index(pid, name)
        own = OUT / name
        mine = listing(str(own)) if own.is_dir() else {}
        # A — содержание
        a = r["a"].get(name)
        sig = [len(mine), sum(x[1] for x in mine.values())]
        if mine and (not a or a.get("sig") != sig):
            step(f"{name}: открываю каждый файл", len(mine))
            t = time.time()
            b, nt, info, rot = content(mine, tick)
            a = r["a"][name] = dict(sig=sig, bad=b, note=nt, info=info, rot=rot, sec=round(time.time() - t, 1))
            save(r)
        if pre:
            continue
        if a:
            f["bad"] += a["bad"]
            f["note"] += a["note"]
            f["info"], f["asec"] = a["info"], a["sec"]
        # B — NAS против ПК
        t = time.time()
        try:
            nas = listing(link)
        except OSError as e:
            f["bad"].append(f"папка на NAS не открывается ({e.strerror or e})")
            r["folders"].append(f)
            continue
        step(f"{name}: сверяю NAS с ПК", len(nas))
        busy = (OUT / "_work" / "nas_jobs" / ".nas_write.lock").exists()
        res: dict[str, str] = {}
        pcof: dict[str, str] = {}
        nopc: list[str] = []

        def cmp(k: str) -> None:
            p, n = nas[k]
            c = idx.get(k) or []
            if c:
                pc = next((x for x in c if x[1] == n), c[0])
                pcof[k] = pc[0]
                res[k] = same(p, n, *pc)
            else:
                nopc.append(k)
                res[k] = whole(p, n)
            tick()
        small = sum(x[1] for x in nas.values()) < 1_000_000 * max(1, len(nas))   # слайды: время уходит на открытие, а не на чтение
        # на NAS сейчас пишут — читаем в один поток, чтобы не тормозить запись (29.12: моё чтение уронило запись с 12 до 1,8 файла/с)
        with ThreadPoolExecutor(1 if busy else 8 if small else 2) as ex:
            list(ex.map(cmp, list(nas)))
        brk = {k: w for k, w in res.items() if w}
        # файлов, которых нет в папке: если команда уже унесла их в _published — это не пропажа
        gone = [k for k in mine if k not in nas]
        if gone:
            taken = set()
            try:
                for e in os.scandir(link):
                    if e.is_dir() and e.name.startswith("_"):
                        taken |= {x.name for x in os.scandir(e.path)}
            except OSError:
                pass
            gone = [k for k in gone if k.rsplit("/", 1)[-1] not in taken]
        if fix and (brk or gone):
            from nas_write_lock import nas_lock
            rot = set((a or {}).get("rot") or [])           # на ПК он такой же негодный — перекладывать нечего
            todo = [k for k in brk if k in pcof and k not in rot] + [k for k in gone if k not in rot]
            step(f"{name}: перекладываю {len(todo)} битых", len(todo))
            with nas_lock(f"check_tab {name}"):
                for k in todo:
                    dst = link.rstrip("\\") + "\\" + k.replace("/", "\\")
                    w = recopy(pcof.get(k) or mine[k][0], dst)
                    if w:
                        brk[k] = w
                    else:
                        brk.pop(k, None)
                        gone = [x for x in gone if x != k]
                        f["fixed"].append(k)
                    tick()
        by_why: dict[str, list] = {}
        for k, w in brk.items():
            by_why.setdefault(w, []).append(k)
        f["bad"] += [f"{w}: {len(v)} ({names(v)})" for w, v in by_why.items()]
        if gone:
            f["bad"].append(f"не доехали до NAS: {len(gone)} ({names(gone)})")
        f.update(nas=len(nas), same=len(nas) - len(brk) - len([k for k in nopc if not res[k]]), nopc=len(nopc),
                 nsec=round(time.time() - t, 1), gb=round(sum(x[1] for x in nas.values()) / 1e9, 2))
        r["folders"].append(f)
        save(r)
    if pre:
        r.update(state="pre", step="", t1=time.time())
        save(r)
        return r
    r["fixed"] = sum(len(f["fixed"]) for f in r["folders"])
    r["bad"] = [f"{f['name']}: {b}" for f in r["folders"] for b in f["bad"]]
    r["note"] = [f"{f['name']}: {b}" for f in r["folders"] for b in f["note"]]
    r.update(state="bad" if r["bad"] else "warn" if r["note"] else "ok", step="", t1=time.time())
    r.pop("a", None)
    r["hist"] = ((old.get("hist") or []) + [dict(t=r["t1"], state=r["state"], fixed=r["fixed"], bad=r["bad"][:5], by=by)])[-10:]
    save(r)
    return r


# ---------------------------------------------------------------- сервер дашборда: когда запускать и держать ли сдачу
PROC: dict = {}                                            # dir → (процесс, когда запущен, pre)


def since() -> float:
    try:
        return float(json.loads(SINCE.read_text(encoding="utf-8"))["t"])
    except (OSError, ValueError, KeyError):
        DIR.mkdir(parents=True, exist_ok=True)
        SINCE.write_text(json.dumps({"t": time.time()}), encoding="utf-8")
        return time.time()


_G: dict = {"t": 0.0, "since": 0.0}


def gate(p: dict) -> str:
    """Что видит «Сдано» у проекта, у которого все папки на NAS: 'ok' — отдавать, 'check' — ещё проверяется, 'checkbad' — брак."""
    if not _G["since"] or time.time() - _G["t"] > 60:
        _G.update(t=time.time(), since=since())
    if p["at"] < _G["since"] or not p["links"]:
        return "ok"
    r = load(p["dir"])
    if not _final(r, p):
        return "check"
    return "checkbad" if r["state"] == "bad" and not r.get("pass") else "ok"


GOOD_RAW = ("ok", "nodrive")                               # NAS по числам в порядке


def _final(r: dict, p: dict) -> bool:
    """Итог проверки есть, и он про то, что лежит сейчас: те же папки; если тогда файлов не хватало — раз теперь всё, заново."""
    return (r.get("state") in ("ok", "warn", "bad", "fail") and {x.lower() for x in p["links"]} <= {x.lower() for x in r.get("links", [])}
            and (r.get("raw", "ok") in GOOD_RAW or p.get("raw") not in GOOD_RAW))


def accept(d: str) -> None:
    """Юзер решил оставить как есть — сдачу больше не держим."""
    r = load(d)
    if r:
        r["pass"] = time.time()
        save(r)


def spawn(d: str, *args: str) -> subprocess.Popen:
    py = ROOT / ".venv" / "Scripts" / ("pythonw.exe" if os.name == "nt" else "python")
    return subprocess.Popen([str(py if py.exists() else sys.executable), "-X", "utf8", str(ROOT / "check_tab.py"), "--run", d, *args],
                            cwd=ROOT, creationflags=NO_WIN | LOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def loop_once(projects: list[dict]) -> bool:
    """projects — «Сдано»; raw — состояние по одному NAS, без нашей поправки. Одна проверка за раз. True — что-то поменялось."""
    now, ch = time.time(), False
    for d, (pr, t, pre) in list(PROC.items()):
        r = load(d)
        if pr.poll() is not None:
            PROC.pop(d)
            ch = True
            if r.get("state") == "run":                    # упала посреди — запишем, следующий круг попробует ещё раз
                r.update(state="crash", crash=r.get("crash", 0) + 1)
                save(r)
        elif now - max(t, r.get("t") or 0) > STUCK and not (r.get("step") or "").endswith("битых"):
            pr.kill()                                      # завис на NAS; процесс наш, сдачу он не держит
            PROC.pop(d)
            ch = True
            r.update(dir=d, state="crash", crash=r.get("crash", 0) + 1, step="зависла на чтении NAS")
            save(r)
    if PROC:
        return ch
    _G.update(t=now, since=since())
    for p in sorted(projects, key=lambda p: p["at"]):
        if p["at"] < _G["since"] or not p["links"] or now - p["at"] > 3 * 86400:
            continue
        r = load(p["dir"])
        if _final(r, p):
            continue
        ready = p.get("raw") in GOOD_RAW + ("bad", "short")
        if ready and r.get("crash", 0) >= 2:
            if now - p["at"] > FAIL_AFTER:
                r.update(state="fail", note=["проверка дважды не смогла дочитать NAS — сдано без неё"], links=p["links"], raw="ok",
                         title=p["title"], id=p.get("id", ""), t1=now)
                save(r)
                ch = True
                continue
            if now - (r.get("t") or 0) < 300:
                continue
        if ready:
            PROC[p["dir"]] = (spawn(p["dir"], "--fix", "--raw=" + p["raw"]), now, False)
            return True
        if p.get("raw") == "writing" and r.get("state") not in ("pre", "run", "crash"):   # ещё едет на NAS — содержание
            PROC[p["dir"]] = (spawn(p["dir"], "--pre"), now, True)                          # проверяем уже сейчас, на ПК
            return True
    return ch


def data() -> dict:
    """Вкладка «🔎 Проверки»."""
    out = []
    for f in DIR.glob("*.json"):
        if f.name == SINCE.name:
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        r.pop("a", None)
        r.pop("pid", None)
        for x in r.get("folders") or []:
            x["fixed"] = len(x.get("fixed") or [])
        out.append(r)
    out.sort(key=lambda r: -(r.get("t1") or r.get("t0") or 0))
    return dict(since=_G["since"] or since(), checks=out[:120])


def find(x: str) -> str | None:
    ds = [e for e in os.scandir(EXAMPLES) if e.is_dir()]
    hit = next((e.name for e in ds if e.name == x), None)
    if hit:
        return hit
    ds = [e for e in ds if re.match(rf"\s*{re.escape(x)}(\D|$)", e.name) and (Path(e.path) / "подпись.txt").exists()]
    return max(ds, key=lambda e: (Path(e.path) / "подпись.txt").stat().st_mtime).name if ds else None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure") and sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "--run":
        run(a[1], fix="--fix" in a, pre="--pre" in a, raw=next((x[6:] for x in a if x.startswith("--raw=")), "ok"))
        return 0
    if not a or a[0].startswith("-"):
        print(__doc__)
        return 1
    d = find(re.sub(r"^POST-", "", a[0]))
    if not d:
        print(f"нет папки примера с подпись.txt для {a[0]}")
        return 1
    r = run(d, fix="--fix" in a, by="чат")
    print(f"{d}: {dict(ok='всё чисто', warn='сдавать можно, есть замечания', bad='БРАК').get(r['state'], r['state'])} за {r['t1'] - r['t0']:.0f} с")
    for f in r["folders"]:
        print(f"  {f['name']}: на NAS {f.get('nas', '?')}, совпали с ПК {f.get('same', '?')}, без копии на ПК {f.get('nopc', 0)}, "
              f"переложено {len(f['fixed'])} · {f.get('gb', 0)} ГБ за {f.get('nsec', 0)} с · содержание {f.get('asec', 0)} с {f.get('info') or ''}")
    for x in r["bad"]:
        print("  ❌", x)
    for x in r["note"]:
        print("  •", x)
    return 2 if r["bad"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
