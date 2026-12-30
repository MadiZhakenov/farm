#!/usr/bin/env python3
"""POST-2712 Колибри · Idle Bank Tycoon — «Work meme + gameplay», 500 роликов × 6–10 с.

ТЗ (Google Doc 1MQJ5iZh…): мем с шуткой про работу сверху → игра фоном. Два вида: только игра (мем поверх игры
во весь кадр потемнее или игра в нижней половине) и «со своим лицом» (мем разыгран сверху, игра снизу). Звук — из мема.
Раскладки:
  A — как готовые ролики клиента (1E_01–10): чёрная полоса с текстом · мем на фоне офиса · игра
  B — игра во весь кадр, потемнее, мем крупно поверх
  C — девушка в офисе сверху, игра снизу
  python build_2712_kolibri.py --prep          # полосы мемов (кот/котята × офис)
  python build_2712_kolibri.py --test          # → output/_work/2712/test
  python build_2712_kolibri.py --smoke | --batch --jobs 6 [--reverse]   # партия 500 (ПК + ноутбук: заявки); заготовки — prep_2712_memes.py
"""
from __future__ import annotations

import functools
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
import build_walls_3012 as T  # noqa: E402 — перенос строк, шрифты
from core import gpu_ffmpeg as G  # noqa: E402
from core.farm_node import local_dir  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import shadow_full_frame  # noqa: E402

W, H, FPS = 1080, 1920, 30
WK = ROOT / "output" / "_work" / "2712"
PAN = WK / "panels"
MEM = ROOT / "downloads" / "2712" / "memes"
PX = ROOT / "output" / "_work" / "2715" / "px"               # девушки Flow, 1080×1920, 30 к/с
IBT = ROOT / "downloads" / "calibri" / "src"
SFX = ROOT / "downloads" / "matryoshka" / "sfx_meme"
TREND = ROOT / "downloads" / "drops_ghost" / "music"
P0, P1 = 430, 1180                                           # раскладка A: полоса мема; ниже — игра
NVQ = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "14", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p"]


# ---------------- полосы мемов ----------------
def frames(p: Path, w: int, h: int, pix: str, ch: int) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "rawvideo", "-pix_fmt", pix, "-"], capture_output=True, check=True).stdout
    return np.frombuffer(r, np.uint8).reshape(-1, h, w, ch)


def put(bg: np.ndarray, fg: np.ndarray, a: np.ndarray, s: float, cx: int, top: int, premul: bool) -> np.ndarray:
    """fg (h, w, 3) с маской a → масштаб s, центр по x = cx, верх = top; что вышло за край — обрезается."""
    h, w = a.shape
    M = np.float32([[s, 0, cx - w * s / 2], [0, s, top]])
    H2, W2 = bg.shape[:2]
    f = cv2.warpAffine(fg.astype(np.float32), M, (W2, H2), flags=cv2.INTER_CUBIC)
    m = np.clip(cv2.warpAffine(a.astype(np.float32) / 255, M, (W2, H2), flags=cv2.INTER_CUBIC), 0, 1)[..., None]
    return np.clip((f if premul else f * m) + bg * (1 - m), 0, 255).astype(np.uint8)


def meme(name: str):
    if name == "cat":
        s = frames(MEM / "cat_stack.mp4", 648, 2304, "rgb24", 3)
        return s[:, :1152], s[:, 1152:, :, 0], False
    s = frames(MEM / "kittens_keyed.mov", 520, 310, "rgba", 4)
    return s[..., :3], s[..., 3], False


# полоса: мем, фон, масштаб, центр x, верх, зеркало фона
PANELS = {
    "cat_office3": ("cat", "office3", 0.98, 760, -190, False),
    "cat_office1": ("cat", "office1", 0.98, 540, -190, False),
    "kit_office1": ("kit", "office1", 1.95, 540, 120, False),
    "kit_office3": ("kit", "office3", 1.75, 640, 190, True),
}


def prep() -> None:
    PAN.mkdir(parents=True, exist_ok=True)

    def one(k):
        m, b, s, cx, top, mir = PANELS[k]
        fg, al, pre = meme(m)
        bg = cv2.cvtColor(cv2.imread(str(WK / "bg" / f"{b}.jpg")), cv2.COLOR_BGR2RGB)
        bg = cv2.GaussianBlur(bg[:, ::-1] if mir else bg, (0, 0), 3.2)
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x750", "-r", "30", "-i", "-",
                              *NVQ, str(PAN / f"{k}.mp4")], stdin=subprocess.PIPE)
        for i in range(len(fg)):
            p.stdin.write(put(bg, fg[i], al[i], s, cx, top, pre).tobytes())
        p.stdin.close()
        assert p.wait() == 0
        print(k, len(fg), "кадров", flush=True)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, PANELS))
    s = frames(MEM / "cat_stack.mp4", 648, 2304, "rgb24", 3)       # раскладка B: кот с прозрачностью
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "648x1152", "-r", "30", "-i", "-",
                          "-c:v", "png", str(PAN / "cat_a.mov")], stdin=subprocess.PIPE)
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))      # белый контур-наклейка: чёрный кот виден и на тёмной игре
    for f in s:
        a = f[1152:, :, 0]
        o = cv2.GaussianBlur(cv2.dilate(a, el), (5, 5), 0).astype(np.float32)
        k = (a.astype(np.float32) / 255)[..., None]
        rgb = f[:1152] * k + 255 * (1 - k)
        p.stdin.write(np.dstack([rgb.astype(np.uint8), np.maximum(o, a).astype(np.uint8)]).tobytes())
    p.stdin.close()
    assert p.wait() == 0


# ---------------- текст ----------------
def text_png(paras: list[str], png: Path, y0: int, y1: int, outline: bool, lo: int = 40, hi: int = 60, keep: int = 99) -> int:
    """Текст ТЗ блоком строго по центру внутри y0…y1; keep — сколько абзацев видно (раскладка держит место под все)."""
    def lay(px):
        ls = [T.wrap(p, px, T.X1 - T.X0 - 8) for p in paras]
        return ls, round(px * 1.22), round(px * 0.34)
    for px in range(hi, lo - 1, -1):
        ls, lh, gap = lay(px)
        hh = sum(map(len, ls)) * lh + gap * (len(ls) - 1)
        if hh <= y1 - y0:
            break
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = (y0 + y1 - hh) // 2
    for j, b in enumerate(ls):
        for s in b:
            if j < keep:
                d.text((W / 2, y + lh / 2), s, font=T.font(px), fill="white", anchor="mm",
                       **(dict(stroke_width=max(3, round(px * .08)), stroke_fill=(0, 0, 0, 255)) if outline else {}))
            y += lh
        y += gap
    bad = check_overlay(im)
    assert not bad, (paras, px, bad)
    (shadow_full_frame(im, blur=6, opacity=0.5, offset=(0, 3), grow=1) if outline else im).save(png, compress_level=1)
    return px


# ---------------- звук ----------------
@functools.lru_cache(maxsize=4000)
def loud(src: Path, ss: float, dur: float, vol: float = -14.5) -> str:
    """Громкость куска → добавка в дБ (ровно, без «качания»)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss}", "-t", f"{dur}", "-i", str(src), "-vn", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    i = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    g = vol - i
    for _ in range(4):                                             # пики режет лимитер → меряем после него и добавляем, пока не дойдёт до цели
        fl = f"volume={g:.2f}dB,alimiter=limit=0.84:level=false"
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss}", "-t", f"{dur}", "-i", str(src), "-vn", "-af", fl + ",ebur128", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
        d = vol - float(r[r.rindex("I:") + 2:].split("LUFS")[0])
        if d < 0.7:
            break
        g += d * 1.6
    return fl


# ---------------- ролики теста ----------------
TESTS = [
    dict(name="A1_859_smile_cat", lay="A", dur=8.0, game=("bank-03", 32.0), crop=620,
         text=["me at 8:59am: \"today i'm going to be positive at work\"", "me at 9:05am:"], split=2.3,
         face=("P6", 6), panel="cat_office3", snd=(MEM / "cat.wav", 0.0), intro=(TREND / "paper_moon_static_7684150368565250075.mp3", 20.0)),
    dict(name="A2_vibe_kittens", lay="A", dur=8.0, game=("bank-06", 868.2), crop=620,
         text=["when you realize you get paid the same whether you stress or vibe… so you vibe:"], panel="kit_office1", snd=(MEM / "kittens.wav", 0.0)),
    dict(name="B1_rich_upgrade", lay="B", dur=6.7, game=("bank-03", 101.2), text=["mom how did we get so rich?", "your father held the upgrade button for 3 years"],
         cat=(1.02, 1010, 300), snd=(MEM / "cat.wav", 0.0)),
    dict(name="B2_payday_empty_bank", lay="B", dur=6.7, game=("new-account.mp4", 113.4), text=["my bank account 2 days after payday:"],
         cat=(1.0, 1040, 540), snd=(MEM / "cat.wav", 0.0)),
    dict(name="C1_458_face", lay="C", dur=8.0, game=("bank-03", 148.0), crop=620, text=["me at 4:58pm when someone walks into the bank:"],
         face=("P5", 0), snd=(TREND / "sad_hamster_7334411853246057248.mp3", 0.0)),
    dict(name="C2_game_bank_richer", lay="C", dur=8.0, game=("bank-06", 52.0), crop=560,
         text=["me realizing my game bank has more money than my real one:"], face=("P4", 0), snd=(TREND / "housewife_7697010651306838068.mp3", 12.0)),
]


def gsrc(k: str) -> Path:
    return IBT / f"IBT_{k}.mp4"


def render(v: dict, dest: Path) -> str:
    from core.gpu_slots import gpu_slot
    n = round(v["dur"] * FPS)
    png, png2 = dest.with_suffix(".t.png"), dest.with_suffix(".t2.png")
    gk, gt = v["game"]
    ins, fc = [], []

    def add(a: list) -> int:
        ins.extend(a)
        return sum(1 for x in ins if x == "-i") - 1
    fr = f"fps=30,trim=end_frame={n},setpts=N/(30*TB)"
    if v["lay"] == "B":
        g = add(G.gpu_input(gsrc(gk), ss=gt))
        c = add(["-i", str(PAN / "cat_a.mov")])
        s, top, cx = v["cat"]
        fc += [f"[{g}:v]{fr},colorchannelmixer=rr=0.66:gg=0.66:bb=0.66,setsar=1,format=yuv420p[g]",
               f"[{c}:v]scale={int(648 * s) // 2 * 2}:-2:flags=lanczos[c]", f"[g][c]overlay={cx}-w/2:{top - int(300 * s)}[b]"]
        px = text_png(v["text"], png, 250, 620, True, hi=66)
    else:
        top = P1
        g = add(G.gpu_input(gsrc(gk), crop=(0, v["crop"], 1080, 740), ss=gt))
        fc.append(f"[{g}:v]{fr},setsar=1,format=yuv420p[g]")
        if v["lay"] == "A":
            px = text_png(v["text"], png, 205, 415, False, hi=58)
            m = add(["-i", str(PAN / f"{v['panel']}.mp4")])
            if v.get("split"):
                k = round(v["split"] * FPS)
                f = add(G.gpu_input(PX / f"{v['face'][0]}.mp4", crop=(0, 740, 1080, 750)))
                fc += [f"[{f}:v]fps=30,trim=start_frame={v['face'][1]}:end_frame={v['face'][1] + k},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[f]",
                       f"[{m}:v]trim=end_frame={n - k},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[m0]", "[f][m0]concat=n=2:v=1:a=0,setpts=N/(30*TB)[m]"]
            else:
                fc.append(f"[{m}:v]trim=end_frame={n},setpts=N/(30*TB),setsar=1,format=yuv420p[m]")
            fc += [f"color=black:s={W}x{H}:r=30,trim=end_frame={n},format=yuv420p[k]", f"[k][m]overlay=0:{P0}[k1]", f"[k1][g]overlay=0:{top}[b]"]
        else:
            fn, f0 = v["face"]
            y = min(T.faces()[fn]["hair"] - 470, H - top) // 2 * 2
            f = add(G.gpu_input(PX / f"{fn}.mp4", crop=(0, y, 1080, top)))
            fc += [f"[{f}:v]fps=30,trim=start_frame={f0}:end_frame={f0 + n},setpts=N/(30*TB),setsar=1,format=yuv420p[f]",
                   f"[f]pad={W}:{H}:0:0:black[k1]", f"[k1][g]overlay=0:{top}[b]"]
            px = text_png(v["text"], png, 210, 425, True, hi=57)
    t = add(["-i", str(png)])
    if v.get("split"):
        text_png(v["text"], png2, 205, 415, False, hi=58, keep=1)
        t2 = add(["-i", str(png2)])
        k = round(v["split"] * FPS)
        fc += [f"[b][{t2}:v]overlay=0:0:enable='lt(n,{k})'[b2]", f"[b2][{t}:v]overlay=0:0:enable='gte(n,{k})'[v]"]
    else:
        fc.append(f"[b][{t}:v]overlay=0:0[v]")
    s, ss = v["snd"]
    if v.get("split"):
        i0, is0 = v["intro"]
        a0, a1 = add(["-ss", f"{is0}", "-i", str(i0)]), add(["-i", str(s)])
        cut = v["split"]
        fc += [f"[{a0}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{cut},asetpts=PTS-STARTPTS,{loud(i0, is0, cut, -17)}[x]",
               f"[{a1}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{v['dur'] - cut:.3f},asetpts=PTS-STARTPTS,{loud(s, 0, v['dur'] - cut)}[y]",
               f"[x][y]concat=n=2:v=0:a=1,afade=t=out:st={v['dur'] - .25}:d=0.25[a]"]
    else:
        a0 = add(["-ss", f"{ss}", "-i", str(s)])
        fc.append(f"[{a0}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{v['dur']},asetpts=PTS-STARTPTS,{loud(s, ss, v['dur'])},afade=t=out:st={v['dur'] - .25}:d=0.25[a]")
    tmp = dest.with_suffix(".part.mp4")
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-t", f"{v['dur']}",
                        "-r", "30", *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=120)
    bad = G.bad_frames(tmp)
    png.unlink()
    png2.unlink(missing_ok=True)
    tmp.replace(dest)
    return f"{dest.name}: кегль {px}, плохие кадры {bad[:8]}"


# ---------------- партия 500 ----------------
N_ALL = 500
OUT = ROOT / "output" / "2712_kolibri_IdleBankTycoon_500"
TXT = {1: TESTS[0]["text"], 2: TESTS[1]["text"], 3: TESTS[2]["text"], 4: TESTS[4]["text"], 5: TESTS[5]["text"], 6: TESTS[3]["text"]}
HAPPY = ["scuba", "bdog", "kit", "clap"]                     # «буду позитивной» → через 5 минут
MEMES = {1: ["tired", "monkey", "scream", "cat", "crunch"], 2: ["scuba", "bdog", "kit", "clap", "evil"], 3: ["goat", "evil", "clap", "stare", "crunch"],
         4: ["stare", "goat", "scream", "crunch", "monkey", "cat"], 5: ["evil", "stare", "clap", "bdog", "scuba"], 6: ["scream", "monkey", "tired", "cat", "stare"]}
LAYS = {1: "A", 2: "ABAC", 3: "AB", 4: "ACBC", 5: "ACBC", 6: "AB"}
FACES = {1: ["P4", "P5", "P6"], 2: ["I1", "I3", "I5", "I6", "P4", "P6"], 4: ["P4", "P5", "P6"], 5: ["I2", "I4", "I7", "I6", "P4", "P5"]}
F0 = {"I1": (0, 14), "I2": (18, 111), "I3": (0, 3), "I4": (52, 70), "I5": (0, 2), "I6": (20, 111), "I7": (36, 111)}   # чистые начала (2715)
GAME = {1: ("map", None), 2: ("map", None), 3: ("up", None), 4: ("map", None), 5: ("map", ("bank-06", "bank-11")), 6: ("map", ("new-account.mp4",))}
SOUND = [(TREND / "sad_hamster_7334411853246057248.mp3", (0, 10)), (TREND / "housewife_7697010651306838068.mp3", (12, 26)),
         (TREND / "paper_moon_static_7684150368565250075.mp3", (18, 40)), (TREND / "piano_hush_7673184751242676258.mp3", (0, 100))]
OFF = ["office1", "office3", "office2", "desk5", "desk4", "desk6"]


@functools.lru_cache(maxsize=None)
def runs(kind: str, only) -> list:
    d = json.loads((WK / "runs.json").read_text())
    return [(k, a + 1.0, b - 1.0) for k, rr in d.items() for c, a, b, _ in rr
            if c == kind and b - a > 9 and (only is None or k in only) and not (k.startswith("new") and 775 < a < 790)]


@functools.lru_cache(maxsize=None)
def mlen(m: str) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0",
                        str(PAN / f"{m}_st.mp4")], capture_output=True, text=True).stdout
    return int(r.strip().strip(","))


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"2712-{i}-{salt}")
    ti, j = i % 6 + 1, i // 6                                    # шутки поровну
    lay = LAYS[ti][j % len(LAYS[ti])]
    L_ = LAYS[ti]
    rank = j // len(L_) * L_.count(lay) + L_[:j % len(L_)].count(lay)      # какой по счёту ролик этой шутки в этой раскладке
    m = MEMES[ti][(rank + 2 * "ABC".index(lay)) % len(MEMES[ti])]
    v = dict(i=i, ti=ti, lay=lay, text=TXT[ti], meme=m, dy=rng.choice((-24, -12, 0, 12, 24)), mir=rng.random() < 0.5)
    n = rng.randint(200, 240)
    if lay == "C":
        v["face"] = FACES[ti][rank % len(FACES[ti])]
        v["f0"] = rng.randint(*F0.get(v["face"], (0, 8)))
        s, r = SOUND[rng.randrange(len(SOUND))]
        v["snd"] = (str(s), round(rng.uniform(*r), 2))
    elif ti == 1:                                                # «8:59» — улыбка или весёлый зверь, «9:05» — срыв
        v["split"] = rng.randint(62, 74)
        v["intro"] = ("face", FACES[1][j // 2 % 3], rng.randint(0, 8)) if j % 2 == 0 else ("meme", HAPPY[j // 2 % 4], 0)
        n = min(n, v["split"] + mlen(m))
    else:
        n = min(n, mlen(m))
    v["bg"] = OFF[(rank // len(MEMES[ti]) + rank % len(MEMES[ti]) + ti) % len(OFF)]
    v["n"] = n
    kind, only = GAME[ti]
    if lay != "B" and ti in (2, 4, 5) and rng.random() < 0.35:
        kind = "up"                                              # крупно прокачка — тоже приятно смотреть
    rr = runs(kind, only)
    w = [b - a - n / FPS for _, a, b in rr]
    k, a, b = rng.choices(rr, [max(x, 0.01) for x in w])[0]
    v["game"] = (k, round(rng.uniform(a, max(a + 0.01, b - n / FPS)), 2))
    v["crop"] = rng.randrange(520, 562, 2) if kind == "up" else rng.randrange(560, 760, 2)
    return v


_TL = threading.Lock()


def text_cached(v: dict, first: bool) -> Path:
    y0, y1, line, hi = {"A": (205, 415, False, 58), "B": (250, 620, True, 66), "C": (210, 425, True, 57)}[v["lay"]]
    d = v["dy"] if v["lay"] == "B" else 0                        # на чёрной полосе и над головой — место одно
    p = local_dir(WK / "txt") / f"{v['lay']}_{v['ti']}_{d}_{int(first)}.png"
    with _TL:
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f"{p.stem}.{os.getpid()}.tmp.png")
            text_png(v["text"], tmp, y0 + d, y1 + d, line, hi=hi, **(dict(keep=1) if first else {}))
            os.replace(tmp, p)
    return p


def norm(ln: float) -> str:
    return "aresample=44100,aformat=channel_layouts=stereo,atrim=0:%.3f,asetpts=PTS-STARTPTS" % ln


def render2(v: dict, tmp: Path) -> None:
    from core.gpu_slots import gpu_slot
    n, lay, dur = v["n"], v["lay"], v["n"] / FPS
    ins, fc, cnt = [], [], [0]

    def add(a: list) -> int:
        ins.extend(a)
        cnt[0] += 1
        return cnt[0] - 1
    fr = f"fps=30,trim=end_frame={n},setpts=N/(30*TB)"
    gk, gt = v["game"]
    cut = v.get("split", 0)
    mir = ",hflip" if v["mir"] else ""
    if lay == "B":
        g = add(["-t", f"{dur + 0.3:.2f}", *G.gpu_input(gsrc(gk), ss=gt)])
        c = add(["-i", str(PAN / f"{v['meme']}_st.mp4")])
        fc += [f"[{g}:v]{fr},colorchannelmixer=rr=0.66:gg=0.66:bb=0.66,setsar=1,format=yuv420p[g]",
               f"[{c}:v]trim=end_frame={n},setpts=N/(30*TB),split[c0][c1];[c0]crop=1080:1100:0:0,format=yuv420p{mir}[cc];"
               f"[c1]crop=1080:1100:1080:0,format=gray{mir}[ca];[cc][ca]alphamerge[st]", "[g][st]overlay=0:820[b]"]
    else:
        g = add(["-t", f"{dur + 0.3:.2f}", *G.gpu_input(gsrc(gk), crop=(0, v["crop"], 1080, 740), ss=gt)])
        fc.append(f"[{g}:v]{fr},setsar=1,format=yuv420p[g]")
        if lay == "A":
            m = add(["-i", str(PAN / f"{v['meme']}_{v['bg']}.mp4")])
            if cut:
                kind, who, f0 = v["intro"]
                if kind == "face":
                    f = add(["-t", "4", *G.gpu_input(PX / f"{who}.mp4", crop=(0, 740, 1080, 750))])
                    fc.append(f"[{f}:v]fps=30,trim=start_frame={f0}:end_frame={f0 + cut},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[f]")
                else:
                    f = add(["-i", str(PAN / f"{who}_{v['bg']}.mp4")])
                    fc.append(f"[{f}:v]trim=end_frame={cut},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[f]")
                fc += [f"[{m}:v]trim=end_frame={n - cut},setpts=PTS-STARTPTS{mir},setsar=1,format=yuv420p[m0]", "[f][m0]concat=n=2:v=1:a=0,setpts=N/(30*TB)[m]"]
            else:
                fc.append(f"[{m}:v]trim=end_frame={n},setpts=N/(30*TB){mir},setsar=1,format=yuv420p[m]")
            fc += [f"color=black:s={W}x{H}:r=30,trim=end_frame={n},format=yuv420p[k]", f"[k][m]overlay=0:{P0}[k1]", f"[k1][g]overlay=0:{P1}[b]"]
        else:
            y = min(T.faces()[v["face"]]["hair"] - 470, H - P1) // 2 * 2
            f = add(["-t", f"{(v['f0'] + n) / FPS + 0.3:.2f}", *G.gpu_input(PX / f"{v['face']}.mp4", crop=(0, y, 1080, P1))])
            fc += [f"[{f}:v]fps=30,trim=start_frame={v['f0']}:end_frame={v['f0'] + n},setpts=N/(30*TB){mir},setsar=1,format=yuv420p[f]",
                   f"[f]pad={W}:{H}:0:0:black[k1]", f"[k1][g]overlay=0:{P1}[b]"]
    t = add(["-i", str(text_cached(v, False))])
    if cut:
        t2 = add(["-i", str(text_cached(v, True))])
        fc += [f"[b][{t2}:v]overlay=0:0:enable='lt(n,{cut})'[b2]", f"[b2][{t}:v]overlay=0:0:enable='gte(n,{cut})'[v]"]
    else:
        fc.append(f"[b][{t}:v]overlay=0:0[v]")
    fade = f"afade=t=out:st={dur - .25:.3f}:d=0.25"
    if cut:
        c = cut / FPS
        i0, is0 = (TREND / "paper_moon_static_7684150368565250075.mp3", 20.0) if v["intro"][0] == "face" else (PAN / f"{v['intro'][1]}.wav", 0.0)
        s = PAN / f"{v['meme']}.wav"
        a0, a1 = add(["-ss", f"{is0}", "-i", str(i0)]), add(["-i", str(s)])
        fc += [f"[{a0}:a]{norm(c)},{loud(i0, is0, c, -16)}[x]", f"[{a1}:a]{norm(dur - c)},apad,atrim=0:{dur - c:.3f},{loud(s, 0, dur - c, -14.5)}[y]", f"[x][y]concat=n=2:v=0:a=1,{fade}[a]"]
    else:
        s, ss = v.get("snd") or (PAN / f"{v['meme']}.wav", 0.0)
        a0 = add(["-ss", f"{ss}", "-i", str(s)])
        fc.append(f"[{a0}:a]{norm(dur)},apad,atrim=0:{dur:.3f},{loud(Path(s), ss, dur, -14.5)},{fade}[a]")
    with gpu_slot():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-t", f"{dur:.3f}",
                            "-r", "30", *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])


def verify(v: dict, f: Path) -> None:
    """Каждый кадр: число кадров, пустые/зелёные; игра — кадр в кадр с исходником; громкость в норме."""
    n, b = v["n"], v["lay"] == "B"
    o = gray(["-i", str(f), "-vf", "crop=1080:180:0:640,scale=60:10:flags=area" if b else f"crop=1080:740:0:{P1},scale=60:40:flags=area"], 10 if b else 40)
    if len(o) != n:
        raise RuntimeError(f"кадров {len(o)} из {n}")
    y, h = (640, 180) if b else (v["crop"], 740)
    e = gray(["-ss", f"{v['game'][1]}", "-t", f"{n / FPS + .4:.2f}", "-i", str(gsrc(v["game"][0])), "-vf", f"fps=30,crop=1080:{h}:0:{y},scale=60:{10 if b else 40}:flags=area"], 10 if b else 40)
    z = lambda x: x - x.mean(axis=(1, 2), keepdims=True)  # noqa: E731
    o1, e1 = z(o), z(e * (0.66 if b else 1))
    k = min(n, len(e))
    d = np.abs(o1[:k] - e1[:k]).mean(axis=(1, 2))
    if k < n - 1 or (d > 9).sum() > 2:
        raise RuntimeError(f"игра не совпала с исходником: {int((d > 9).sum())} кадров, макс {d.max():.1f}")
    bad = G.bad_frames(f)
    if [x for x in bad if x == 0 or x < 3] or len(bad) > 12:
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    lu = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    if not -17 <= lu <= -12:
        raise RuntimeError(f"громкость {lu}")


def gray(a: list, h: int) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-threads", "4", *a, "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(r, np.uint8).reshape(-1, h, 60).astype(np.float32)


def batch(jobs: int, rev: bool, upto: int, out: Path, step: int = 1) -> None:
    from core.farm_node import Claims, Progress
    cl = Claims(WK / ("claims" if out == OUT else "claims_smoke"))
    prog = Progress("build_2712_kolibri.py")
    out.mkdir(parents=True, exist_ok=True)
    td = local_dir(WK / "jobs")
    td.mkdir(parents=True, exist_ok=True)
    made, t0 = [0], time.time()
    rows = list(range(0, upto, step))

    def one(i):
        key, dest = f"{i:04d}", out / f"2712_kolibri_{i + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        tmp = td / dest.name
        for salt in range(6):
            v = plan(i, salt)
            try:
                render2(v, tmp)
                verify(v, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, v["lay"], v["ti"], v["meme"], v["game"], str(e)[-260:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        part = dest.with_suffix(".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, .01)
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2712 Колибри: сборка и проверка ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if rev else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)


def main() -> None:
    if "--batch" in sys.argv or "--smoke" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 6
        if "--batch" in sys.argv:
            batch(jobs, "--reverse" in sys.argv, N_ALL, OUT)
        else:
            batch(jobs, False, 24, WK / "qa")
        return
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    if "--prep" in sys.argv:
        prep()
    if "--test" in sys.argv:
        out = WK / "test"
        out.mkdir(parents=True, exist_ok=True)
        only = [a for a in sys.argv[1:] if not a.startswith("--")]
        todo = [v for v in TESTS if not only or v["name"][:2] in only]
        with ThreadPoolExecutor(3) as ex:
            for r in ex.map(lambda v: render(v, out / f"2712_{v['name']}.mp4"), todo):
                print(r, flush=True)
    print(f"{time.time() - t0:.0f} с")


if __name__ == "__main__":
    main()
