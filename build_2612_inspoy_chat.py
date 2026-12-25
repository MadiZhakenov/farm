#!/usr/bin/env python3
"""POST-2612 Inspoy с перепиской (25.12): 250 TT + 250 YT + 10 IG.

ТЗ (doc «инспой с перепиской», реф instagram.com/reels/DhGwHKhts68 — девушка с текстом → экран телефона с сообщениями):
три кадра: девушка (текст ТЗ) → переписка (iMessage, сообщения появляются по одному) → то самое платье / куртка в Inspoy
(экран Outfit Report) + вопрос. Тексты дословно, 2 истории; переносы — по смыслу.

Девушки — пул Влада (1781/pool: dark, bun_hoodie, bun_tank, fr2), окна по 4 с. Inspoy — экран Outfit Report из 2534
(app.html, фото образов app/looks). Музыка — свежие noCID 2026 (downloads/2589/music_fresh).
  python build_2612_inspoy_chat.py --test
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
import build_2312_inspoy_story as S  # noqa: E402  (пул Влада)
import render_imessage as IM  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2612"
W, H, FPS = 1080, 1920, 30
F1, F2, F3 = 117, 120, 66                         # кадры: девушка 3,9 с · переписка 4 с · Inspoy 2,2 с
NF = F1 + F2 + F3
DUR = NF / FPS
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
MUSIC = ROOT / "downloads" / "2589" / "music_fresh"
TRACKS = sorted(p.name for p in MUSIC.glob("*.mp3"))
COUNTS = {"TT": 250, "YT": 250, "IG": 10}
TX0, TX1, STROKE = 150, 930, 3

# ---- тексты ТЗ дословно; «/» — перенос строки (по смыслу) ----
STORIES = {
    1: dict(
        f1="i posted an outfit / i put together in Inspoy. / my ex hadn’t texted me / in four months. / then he replied to my story / like he still got a vote.",
        name="Jake",
        chat=[("them", "you actually wore that dress out?"), ("me", "yeah why"),
              ("them", "funny how you never dressed like that for me"),
              ("me", "i wore it on your birthday. you asked me to change."),
              ("them", "yeah because you were my girlfriend then")],
        f3="are you replying / or posting the second pic?",
        looks=["L006", "L009", "L018", "L022", "L029", "L035", "L041", "L044", "L045"],
        people=["dark", "bun_hoodie"]),
    2: dict(
        f1="i posted a look i put together / in Inspoy with a jacket / my ex left at my place. / his new girlfriend replied / to my story. i thought she was / about to ask me to take it down.",
        name="+1 (213) 555-0147",
        chat=[("them", "wait is the zipper on that jacket broken?"), ("me", "yeah. why?"),
              ("them", "that’s my jacket. he told me he lost it in april."),
              ("them", "when did you two break up again?"), ("me", "june"), ("them", "can i call you")],
        f3="are you picking up?",
        looks=["L062", "L066", "L074", "L092"],
        people=["bun_tank", "fr2"]),
}
_TZ = {1: "i posted an outfit i put together in Inspoy. my ex hadn’t texted me in four months. then he replied to my story like he still got a vote.",
       2: "i posted a look i put together in Inspoy with a jacket my ex left at my place. his new girlfriend replied to my story. i thought she was about to ask me to take it down."}
for _k, _s in _TZ.items():                                     # дословно: склейка строк = текст ТЗ
    assert " ".join(x.strip() for x in STORIES[_k]["f1"].split("/")) == _s, _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def lw(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, STROKE)


def text_png(text: str, cy: int, px_max: int, tag: str) -> tuple[Path, int, int]:
    """Белый текст, чёрная обводка + мягкая тень, по центру x, центр блока по y = cy (внутри безопасной рамки)."""
    LAY.mkdir(parents=True, exist_ok=True)
    lines = [x.strip() for x in text.split("/")]
    px = next(p for p in range(px_max, 30, -1) if max(lw(ln, p) for ln in lines) <= TX1 - TX0)
    adv = round(px * 1.22)
    hid = hashlib.md5(f"{text}|{cy}|{px}".encode()).hexdigest()[:10]
    png = LAY / f"{tag}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x0, y0 = map(int, xy.read_text().split())
        return png, x0, y0
    font = R._load_font(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = int(cy - len(lines) * adv / 2)
    for ln in lines:
        A._draw_line_mixed(img, d, int((W - lw(ln, px)) / 2), y, ln, font, px, STROKE)
        y += adv
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- переписка ----------------
def chat_pngs(k: int, clock: str, stamp: str) -> list[Path]:
    """Состояния переписки: 1, 2, … все сообщения (экран iPhone 1080×1920, тёмная тема, строка ввода)."""
    st = STORIES[k]
    hid = hashlib.md5(f"{k}|{clock}|{stamp}|{st['chat']}".encode()).hexdigest()[:10]
    out = []
    for n in range(1, len(st["chat"]) + 1):
        png = LAY / f"chat{k}_{hid}_{n}.png"
        if not png.exists():
            LAY.mkdir(parents=True, exist_ok=True)
            scr = png.with_suffix(".txt")
            scr.write_text(f"@ {st['name']}\n# {stamp}\n" + "".join(f"{a}: {t}\n" for a, t in st["chat"][:n]), encoding="utf-8")
            IM.render(scr, png, H, clock, full=True)
        out.append(png)
    return out


# ---------------- Inspoy ----------------
_RD = None


def inspoy_png(look: str, clock: str, pct: int, seed: int) -> Path:
    """Экран Inspoy «Outfit Report» с фото образа (2534 app.html) — длинная картинка 1080×(1920+прокрутка)."""
    global _RD
    png = LAY / f"insp_{look}_{pct}_{clock.replace(':', '')}_{seed}.png"
    if png.exists():
        return png
    import screens_2534 as SC
    if _RD is None:
        _RD = SC.Renderer()
    d = SC.data("report", random.Random(seed), dict(time=clock, coins=480, photo=look, pct=pct))
    L = _RD.render("report", d)
    full = np.concatenate([L[p] for p in ("top", "scroll") if L[p] is not None], 0)
    im = Image.fromarray(full).convert("RGBA")
    im = im.crop((0, 0, W, H))                             # экран стоит (шапка не уезжает), как скрин в рефе
    if L["bottom"] is not None:                            # кнопки «Chat with AI Stylist» внизу экрана — поверх,
        b = Image.fromarray(L["bottom"])                   # под ними фон экрана (контент под панелью не торчит)
        ImageDraw.Draw(im).rectangle((0, H - b.height // 2, W, H), fill=L["bg"])
        im.alpha_composite(b, (0, H - b.height))
    LAY.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(png)
    return png


# ---------------- план ----------------
@functools.lru_cache(maxsize=None)
def good_starts(tr: str) -> tuple:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(MUSIC / tr), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    sec = np.sqrt((x[:len(x) // 8000 * 8000].reshape(-1, 8000) ** 2).mean(1))
    n = len(sec) - int(DUR) - 1
    win = np.array([sec[i:i + int(DUR) + 1].mean() for i in range(max(1, n))])
    thr = np.percentile(win, 60)
    return tuple(float(i) + 0.5 for i in range(len(win)) if win[i] >= thr and i >= 1) or (0.5,)


CLOCKS = ["9:39", "9:52", "10:17", "10:28", "10:45", "11:06", "11:23", "11:52"]
PCT = {lk: 84 + int(hashlib.md5(lk.encode()).hexdigest(), 16) % 13 for s in STORIES.values() for lk in s["looks"]}


def variant(rng: random.Random, plat: str, n: int, k: int, person: str | None = None, track: str | None = None) -> dict:
    st = STORIES[k]
    pp = S.people()
    person = person or rng.choice(st["people"])
    clip = rng.choice(pp[person])
    z = rng.uniform(1.0, 1.12)
    box = S.rand_box(rng, z, 0.5, 0.03)
    clock = rng.choice(CLOCKS)                     # набор времён — слои переписки/Inspoy общие (готовятся заранее)
    hh, mm = map(int, clock.split(":"))
    tr = track or rng.choice(TRACKS)
    look = rng.choice(st["looks"])
    return dict(plat=plat, n=n, k=k, person=person, clip=clip, f0=rng.randint(0, max(0, min(2, S.META[clip]["n"] - F1 - 1))), box=box, mirror=rng.random() < 0.5,
                clock=clock, stamp=f"Today {hh}:{mm - rng.choice([3, 5, 8]):02d} PM", look=look,
                pct=PCT[look], cy1=rng.choice([1180, 1220, 1260]), cy3=rng.choice([900, 960, 1020]),
                track=tr, ss=round(rng.choice(good_starts(tr)) + rng.uniform(-0.3, 0.3), 2),
                bri=round(rng.uniform(-0.10, -0.04), 3))


# ---------------- сборка ----------------
def check_frames(path: Path) -> list[int]:
    """Как gpu_ffmpeg.bad_frames, но тёмная переписка — не «чёрный кадр»: чёрный = тёмный И без светлых пикселей
    (на ноутбуке средняя яркость тёмной темы iMessage падает ниже 8 — пузыри и текст при этом есть)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16)
    m = fr.mean(axis=(1, 2))
    mx = fr.max(axis=(1, 2, 3))
    bad = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or ((r_ + g_ + b_) / 3 < 8 and mx[i] < 60)]
    d = np.abs(np.diff(fr.mean(axis=3), axis=0)).mean(axis=(1, 2))
    rep = [i + 1 for i in range(1, len(d) - 1) if d[i] < 0.12 and d[i - 1] > 0.8 and d[i + 1] > 0.8]
    return bad + rep


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    st = STORIES[v["k"]]
    t1, x1, y1 = text_png(st["f1"], v["cy1"], 60, f"f1_{v['k']}")
    t3, x3, y3 = text_png(st["f3"], v["cy3"], 70, f"f3_{v['k']}")
    chats = chat_pngs(v["k"], v["clock"], v["stamp"])
    insp = inspoy_png(v["look"], v["clock"], v["pct"], 1)
    b = v["box"]
    ins = G.gpu_input(S.POOL / v["clip"], crop=(b["x0"], b["y0"], b["w"], b["h"]), resize=(W, H), ss=v["f0"] / FPS)
    ins += ["-loop", "1", "-i", str(t1)]
    # переписка: сообщения по одному, последнее держим до конца кадра
    m = len(chats)
    step = max(12, int((F2 - 40) / max(1, m - 1)))
    starts = [min(i * step, F2 - 30) for i in range(m)]
    durs = [(starts[i + 1] if i + 1 < m else F2) - starts[i] for i in range(m)]
    for p, dn in zip(chats, durs):
        ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dn / FPS:.4f}", "-i", str(p)]
    ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{F3 / FPS:.4f}", "-i", str(insp)]
    ins += ["-loop", "1", "-i", str(t3)]
    mir = ",hflip" if v["mirror"] else ""
    fc = [f"[0:v]fps={FPS},trim=end_frame={F1},setpts=PTS-STARTPTS{mir},eq=brightness={v['bri']},format=yuv420p[f0]",
          f"[f0][1:v]overlay={x1}:{y1}:shortest=1,format=yuv420p,setsar=1[a1]"]
    ci = list(range(2, 2 + m))
    fc.append("".join(f"[{i}:v]format=yuv420p,setsar=1[c{i}];" for i in ci) + "".join(f"[c{i}]" for i in ci)
              + f"concat=n={m}:v=1:a=0,trim=end_frame={F2},setpts=PTS-STARTPTS[a2]")
    ii, ti = 2 + m, 3 + m
    fc.append(f"[{ii}:v]format=yuv420p,setsar=1[ib];"
              f"[ib][{ti}:v]overlay={x3}:{y3}:shortest=1,trim=end_frame={F3},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[a3]")
    fc.append("[a1][a2][a3]concat=n=3:v=1:a=0,trim=end_frame=" + str(NF) + ",setpts=PTS-STARTPTS[v]")
    ai = ti + 1
    fc.append(f"[{ai}:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4,"
              f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", str(MUSIC / v["track"]),
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(","))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = check_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {str(bad)[:80]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


TESTS = [(1, "dark"), (1, "bun_hoodie"), (2, "bun_tank"), (2, "fr2")]


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = [variant(random.Random(f"{ID}-t-{j}"), "TT", j, k, person, TRACKS[(3 * j + 1) % len(TRACKS)])
            for j, (k, person) in enumerate(TESTS)]
    for v in rows:                                     # слои заранее (Playwright — один поток)
        st = STORIES[v["k"]]
        text_png(st["f1"], v["cy1"], 60, f"f1_{v['k']}")
        text_png(st["f3"], v["cy3"], 70, f"f3_{v['k']}")
        chat_pngs(v["k"], v["clock"], v["stamp"])
        inspoy_png(v["look"], v["clock"], v["pct"], 1)

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1}_story{v['k']}_{v['person']}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, v["clip"], v["look"], v["track"], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def out_path(plat: str, i: int) -> Path:
    return ROOT / "output" / f"{ID}_inspoy_{plat}_{COUNTS[plat]}" / f"{ID}_inspoy_{plat.lower()}_{i + 1:03d}_1.mp4"


def plan_rows() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        for i in range(COUNTS[plat]):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = 1 + (i + (1 if plat == "YT" else 0)) % 2
            rows.append(variant(rng, plat, i, k, track=TRACKS[(i * 3 + len(plat)) % len(TRACKS)]))
    return rows


def prep(rows: list[dict]) -> None:
    """Все слои заранее (на общей папке — ноутбуку Playwright не нужен): тексты, состояния переписки, экраны Inspoy."""
    t0 = time.time()
    keys = {(v["k"], v["cy1"], v["cy3"]) for v in rows}
    for k, c1, c3 in keys:
        text_png(STORIES[k]["f1"], c1, 60, f"f1_{k}")
        text_png(STORIES[k]["f3"], c3, 70, f"f3_{k}")
    chats = sorted({(v["k"], v["clock"], v["stamp"]) for v in rows})
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda a: chat_pngs(*a), chats))
    insp = sorted({(v["look"], v["clock"], v["pct"]) for v in rows})
    for lk, cl, pc in insp:
        inspoy_png(lk, cl, pc, 1)
    print(f"слои: тексты {len(keys)}, переписки {len(chats)}, Inspoy {len(insp)} — {time.time() - t0:.0f} с", flush=True)


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows()
    prog = Progress(f"build_{ID}_inspoy_chat.py")
    prog(f"POST-{ID} Inspoy переписка: слои", 0, len(rows))
    prep(rows)
    cl = Claims(WORK / "claims")
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
                pp = S.people()
                v = dict(v, clip=rng.choice(pp[v["person"]]), f0=0)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Inspoy переписка: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.prep:
        prep(plan_rows())
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
