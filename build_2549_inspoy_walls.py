#!/usr/bin/env python3
"""POST-2549 Inspoy — текстволлы (ТЗ 21.12): фон — видео с девушкой, текст истории на весь ролик, на 1 с — запись экрана
Inspoy (в середине или во второй части ролика). 500 TT + 500 YT + 20 IG × 7 с.

ТЗ: «на фон брать несколько вариантов роликов: наших юджс, скачанные из пинтереста ролики девушек, мои можно брать лица
тоже; на середину или вторую часть ролика вставлять скринкаст приложения на 1 с».
  * фон (один источник на ролик, 2–3 куска из разных моментов, жёсткие склейки):
      ugc — «наши» UGC от Влада (downloads/1781/pool, как в 2360: наезд на склейке);
      pin — ролики девушек из Pinterest (downloads/2549/pin/px: 1080×1920 30 к/с, склейки внутри найдены — куски
            только внутри одного плана);
      face — лица девушек из прошлых Inspoy (2133, downloads/inspoy_what/px r2/r3/r4);
  * разнообразие без банков: зеркало, окно/зум (≤ 1,35 вместе с поворотом), поворот 0,6–2°, цвет, зерно, виньетка,
    35 % — раскладка «окно» (кадр 84–92 % поверх своего размытого фона);
  * запись экрана — чистые экраны Inspoy генератором 2534 (настоящие иконки APK, строка состояния iPhone), 1 с вокруг
    «тап → новый экран», притемнена, чтобы белый текст читался; mid — 3,0–4,0 с, late — 5,0–6,0 с;
  * текст — 10 историй ТЗ дословно (assert по каждому слову), переносы по смыслу, один кегль на все; стили 2360
    (белый с тонкой обводкой / с мягкой тенью), общий сдвиг по высоте;
  * звук: TT/IG — трендовые звуки TikTok (2360), YT — треки без Content ID.
  python build_2549_inspoy_walls.py --test                → output/_work/2549/test
  python build_2549_inspoy_walls.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2360_inspoy_walls as I  # noqa: E402  (текст-слой, музыка, цвет — одобрено в 2360)
from core import gpu_ffmpeg as G  # noqa: E402

S = I.S
ID = "2549"
W, H, FPS = 1080, 1920, 30
NF, APP_NF = 210, 120                          # юзер 22.12: 3 с лицо → 4 с приложение
BG_NF = NF - APP_NF
DUR = NF / FPS
WORK = ROOT / "output" / "_work" / ID
TZ = ROOT / "downloads" / ID / "tz" / "tz.txt"
PINPX = ROOT / "downloads" / ID / "pin" / "hq"      # текст стёрт (OCR + LaMa), Real-ESRGAN → 1080p
SCR = WORK / "scr"
FACEPX = ROOT / "downloads" / "inspoy_what" / "px"
ZMAX = 1.35
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
APP_AT = {"end": BG_NF}
MUSIC2 = ROOT / "downloads" / "drops_ghost" / "music2"          # трендовые звуки TikTok (юзер выбирал в drops_ghost)
TT_TRACKS = {"futile_devices_7498146795982228270.mp3": 9.786, "watch_7269062050672397062.mp3": 52.346,
             "far_apart_7354103379888769824.mp3": 20.048, "jenny_7548582234221053953.mp3": 26.859}
YT_TRACKS = ["warm_acoustic", "lofi_568156", "lofi_573883", "house_538759"]
S.stroke = lambda px: max(3, round(px * 0.075))                  # обводка толще: текст читается и на белом экране приложения
PIN_PICK = set("060 069 080 096 121 164 196 220 296 300 309 327 381 389".split())   # юзер выбрал на pin_pick.html 22.12
PIN_SKIP = {"095", "110", "091"}   # 095, 110 — повторы кадров в исходнике; 091 — живот и шорты крупно, лица нет
FACES = [("r2", 6.4, 0.45), ("r2", 0.5, 0.45), ("r4", 0.25, 0.42), ("r4", 3.6, 0.42), ("r3", 1.5, 0.45), ("r3", 10.6, 0.45)]

# | — фразы можно склеить в строку, || — конец мысли (новая строка), ^ — запасной перенос внутри длинной фразы
PH = [
    "my ex sent me a picture | from my sister’s story | and asked if i knew ^ the girl in it. || it was me. | "
    "we dated for three years. || to be fair, | you could only see me ^ from the side. || but i was wearing ^ "
    "the brown skirt | he used to say | looked like a lampshade. || that morning | i saw a similar one on inspoy, | "
    "tried it with boots ^ i already had, | and wore it ^ to my sister’s birthday. || he told me “she’s cute” | "
    "before i could reply. || i said “thanks. | can you mail her the earrings | she left at your apartment?”",

    "i found my old yearbook | and somebody had signed it | “see you when you have ^ your glow up.” || "
    "i remember laughing ^ when she wrote it | because i was fifteen | and there was nowhere else ^ to sit at lunch. || "
    "last month | she invited me ^ to her birthday. || i tried on six outfits | because apparently ^ i still wanted to win | "
    "a conversation we’d had ^ ten years ago. || then i found ^ a jeans and jacket look ^ on inspoy | that i actually ^ "
    "wanted to wear. || at the party she said | “you look so different.” || i’d practiced a comeback ^ in the uber. | "
    "what came out was | “yeah, i’m having ^ a really good time.” || then i went back to dancing.",

    "my roommate asked | why all my good clothes | still had tags on them. || i said i was saving them | "
    "for a special occasion. || i was waiting | to look pretty enough ^ to wear them. || there was a green skirt ^ "
    "in my closet | i’d been waiting ^ two years for. || then i saw almost ^ the exact skirt | in a look on inspoy, | "
    "worn with a plain tee ^ and sneakers. || i had both. | so i wore it ^ to a birthday that night. || "
    "i felt so good | i stayed out until one. || got home, | took it off, | and realized | i’d been walking around | "
    "with $34.99 ^ hanging out the back. || wore it again ^ the next day anyway.",

    "he canceled our date | while i was in the bathroom | trying to steam my shirt ^ with the shower. || i read ^ "
    "“i don’t think i’m ready” | and immediately started | trying to figure out | which picture of me ^ "
    "had scared him off. || then my roommate asked | if i wanted fries. || i almost changed ^ into sweats, | "
    "but i’d already found ^ this outfit on inspoy | and wanted to wear it ^ somewhere. || she posted a picture ^ "
    "of me at dinner. || he replied | “damn, wish i’d come out.” || my roommate read it ^ over my shoulder | "
    "and went | “tell him ^ we’re out of fries.” || i sent that ^ word for word.",

    "my work badge | still had a photo | from when i was twenty-two | because it was the last picture | "
    "i’d ever approved of myself. || hr asked for a new one | and i spent longer ^ getting dressed | "
    "than i did preparing | for my actual job interview. || eventually i found ^ a look on inspoy | "
    "with a white shirt | and earrings ^ i already owned. || the photographer took ^ three shots | and showed me ^ "
    "the first one. || i asked if she could send me | that version ^ before she edited it. || she went | "
    "“that is the unedited one.” || i’ve been using | the same blurry photo ^ for seven years. || "
    "i changed everything ^ before lunch.",

    "i almost gave away ^ my ticket | to see my favorite band | because nobody ^ could go with me. || "
    "i’d spent years | being the girl | who held everybody’s bags ^ at shows. || the idea of ^ standing there alone, | "
    "with my hands free | and people able ^ to look at me, | felt insane. || i found a way | "
    "to style my old tour shirt ^ on inspoy | and took the train. || a girl in line asked | "
    "if she could take a picture ^ of the shirt. || then she asked | if i wanted to be in it. || i said yes | "
    "before i could do ^ my usual thing | and offer to hold her phone.",

    "the first time i wore pink ^ on a date | was because | everything black i owned | was in the dryer. || "
    "i almost told him ^ i was sick. || all i’d done | was put on a pink shirt | and suddenly i could hear | "
    "a girl from seventh grade | telling me i couldn’t ^ pull off that color. || i found a look on inspoy | "
    "with the same shade, | put it with my usual ^ jeans and boots, | and left while the dryer ^ was still running. || "
    "he said | “that color looks ^ really good on you.” || i was about to explain | why it actually didn’t. || "
    "for once i just said thanks.",

    "i booked a haircut | because i was convinced | my hair was the reason | i looked wrong ^ in every outfit. || "
    "i showed my roommate | the photo ^ i was bringing in. || she looked at it ^ for five seconds | "
    "and said “you like her jacket.” || i got annoyed | because she was right. || that night ^ i went on inspoy | "
    "and found a similar look | with a jacket i already had. || i wore it ^ to the appointment | with my hair ^ "
    "in the same messy bun | i’d been complaining about. || my stylist said | “wait, did you cut it yourself? | "
    "it looks cute like that.” || i got a trim. | the jacket had been ^ in my car for six months.",

    "every guy in college | called me “the funny one,” | so at some point | i started making the joke ^ "
    "about myself | before anybody else could. || last weekend | my friend brought me ^ to a party | and i spent ^ "
    "the whole uber | thinking of funny things to say | if i felt awkward. || i’d put on an outfit | "
    "i found on inspoy ^ that afternoon, | and the first girl i met | asked how i’d put it together. || "
    "we talked about clothes | for twenty minutes. || later my friend leaned over ^ and said | "
    "“you haven’t said ^ one mean thing | about yourself tonight.” || i’d been too busy | telling that girl | "
    "where i got my pants.",

    "my little sister | had to dress up | as someone she looked up to ^ for school. || i assumed ^ "
    "she’d pick our cousin. | everybody calls her ^ the pretty one | at family parties. || then she walked out | "
    "wearing my oversized blazer | and the boots i’d started wearing | after i found a look on inspoy. || "
    "i asked why ^ she picked those. || she said | “because that’s what you wear | when you look like ^ "
    "you actually wanna go out.” || the first time ^ i wore that outfit, | i sat in my car ^ for ten minutes | "
    "trying to talk myself ^ into getting out. || she thought i looked confident | the whole time.",
]

# 2360-слой текста работает с I.PH / I.LAY — подменяем на тексты 2549
I.PH = PH
I.LAY = WORK / "layers"
I.DUR = DUR
I.pack.cache_clear()
I.px_all.cache_clear()
I.music_starts.cache_clear()

_tz = [ln.strip() for ln in TZ.read_text(encoding="utf-8-sig").splitlines() if len(ln.strip()) > 300]
assert len(_tz) == len(PH), len(_tz)
for _k in range(len(PH)):
    assert I.plain(_k).split() == _tz[_k].split(), (_k, [(a, b) for a, b in zip(I.plain(_k).split(), _tz[_k].split()) if a != b][:3])


# ---------------- источники фона ----------------
def _nfr(p: Path) -> int:
    return int(round(S.tlen(str(p)) * FPS))


_PIN: dict | None = None


def pins() -> dict:
    """pin<k> → планы (начало, конец) длиной ≥ 1,5 с; ролик берём, если в нём есть куски на 6 с фона."""
    global _PIN
    if _PIN is None:
        meta = json.loads((PINPX / "meta.json").read_text(encoding="utf-8"))
        _PIN = {f"pin{k}": [tuple(s) for s in m["shots"]] for k, m in meta.items()
                if not m.get("skip") and k not in PIN_SKIP and k in PIN_PICK and any(b - a - 4 >= BG_NF for a, b in m["shots"])}
    return _PIN


_SCR: dict | None = None


def scr() -> dict:
    global _SCR
    if _SCR is None:
        _SCR = json.loads((WORK / "scr.json").read_text(encoding="utf-8"))
    return _SCR


def lens(pos: int, rng: random.Random, cap: int = 999) -> list[int]:
    """Длины кусков фона: до вставки — pos кадров (1–2 куска), после — BG_NF - pos (1 кусок)."""
    if pos <= cap and rng.random() < 0.6:
        pre = [pos]
    else:
        x = pos // 2 + rng.randint(-12, 12)
        pre = [x, pos - x]
    return pre + ([BG_NF - pos] if BG_NF > pos else [])


def forward(rng: random.Random, shots: list[tuple[int, int]], nfs: list[int], gap: int = 20) -> list[int] | None:
    """Начала кусков по порядку времени: каждый следующий — позже прошлого (в том же плане — через gap кадров), внутри
    одного плана (склейки исходника не пересекаем)."""
    for _ in range(60):
        out, si, end = [], 0, -10 ** 9
        for nf in nfs:
            ok = []
            for j in range(si, len(shots)):
                a, b = shots[j]
                lo = max(a + 2, end + gap if j == si else a + 2)
                if b - 2 - nf >= lo:
                    ok.append((j, lo, b - 2 - nf))
            if not ok:
                break
            j, lo, hi = rng.choice(ok)
            f0 = rng.randint(lo, lo + min(hi - lo, 40)) if rng.random() < 0.5 else rng.randint(lo, hi)
            out.append(f0)
            si, end = j, f0 + nf
        if len(out) == len(nfs):
            return out
    return None


def pieces_pin(rng: random.Random, use: dict, nfs: list[int]) -> tuple[str, list[dict]]:
    pp = pins()
    for v in sorted(pp, key=lambda q: use.get(q, 0) + rng.random() * 1.5):
        f0s = forward(rng, pp[v], nfs, gap=0)
        if f0s:
            use[v] = use.get(v, 0) + 1
            return v, [dict(src=str(PINPX / f"{v}.mp4"), f0=f, nf=nf) for f, nf in zip(f0s, nfs)]
    raise RuntimeError(f"нет ролика Pinterest на куски {nfs}")


def pieces_ugc(rng: random.Random, use: dict, nfs: list[int]) -> tuple[str, list[dict]]:
    pp = S.people()
    p = min(pp, key=lambda q: use.get(q, 0) + rng.random() * 0.5)      # люди по очереди, а не одна девушка подряд
    use[p] = use.get(p, 0) + 1
    cs = sorted(pp[p], key=lambda c: use.get(c, 0) + rng.random() * 2)
    out = []
    for i, nf in enumerate(nfs):
        c = next((c for c in cs[i:] + cs[:i] if S.META[c]["n"] >= nf + 4), None)
        if c is None:
            raise RuntimeError(f"{p}: нет клипа на {nf}")
        use[c] = use.get(c, 0) + 1
        out.append(dict(src=str(S.POOL / c), f0=rng.randint(0, S.META[c]["n"] - nf - 2), nf=nf))
    return p, out


def pieces_face(rng: random.Random, use: dict, nfs: list[int]) -> tuple[str, list[dict]]:
    who = min(("r2", "r3", "r4"), key=lambda q: use.get(q, 0) + rng.random())
    use[who] = use.get(who, 0) + 1
    p = FACEPX / f"{who}.mp4"
    f0s = forward(rng, [(0, _nfr(p))], nfs, gap=30)
    if not f0s:
        raise RuntimeError(f"{who}: короткий для {nfs}")
    return who, [dict(src=str(p), f0=f, nf=nf) for f, nf in zip(f0s, nfs)]


SRC_KINDS = {"ugc": pieces_ugc, "pin": pieces_pin, "face": pieces_face}


_SCRD: dict | None = None


def scr_diffs() -> dict:
    """Разница соседних кадров каждой записи экрана (54×96, как в G.bad_frames) — чтобы окно 1 с не начиналось и не
    кончалось одиночным повтором (на склейке он выглядит как «фриз»)."""
    global _SCRD
    if _SCRD is None:
        import numpy as np
        cache = WORK / "scr_d.json"
        _SCRD = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
        miss = [n for n in scr() if n not in _SCRD]
        for n in miss:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SCR / f"{n}.mp4"), "-vf", "scale=54:96", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16).mean(axis=3)
            _SCRD[n] = [round(float(x), 3) for x in np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))]
        if miss:
            cache.write_text(json.dumps(_SCRD), encoding="utf-8")
    return _SCRD


def window_ok(d: list[float], t0: int) -> bool:
    dd = [9.0] + d[t0:t0 + APP_NF - 1] + [9.0]          # склейка на входе и выходе — большая разница
    return not any(dd[k] < 0.12 and dd[k - 1] > 0.8 and dd[k + 1] > 0.8 for k in range(1, len(dd) - 1))


def app_window(rng: random.Random, use: dict) -> dict:
    sc, sd = scr(), scr_diffs()
    for name in sorted(sc, key=lambda q: use.get(q, 0) + rng.random() * 1.5):
        d = sd[name]
        last = len(d) + 1 - APP_NF - 1
        tr = sc[name]["tr"]
        cands = [t for t in range(max(0, tr[0] - 50), min(last, tr[0] - 14) + 1)] if tr else []
        cands = [t for t in cands if window_ok(d, t)]
        if not cands or rng.random() < 0.2:
            cands = [t for t in range(0, last + 1) if window_ok(d, t)] or cands
        if cands:
            use[name] = use.get(name, 0) + 1
            t0 = rng.choice(cands)
            return dict(src=str(SCR / f"{name}.mp4"), f0=t0, nf=APP_NF, name=name)
    raise RuntimeError("нет окна записи экрана")


@functools.lru_cache(maxsize=None)
def ugc_face() -> dict:
    """{клип: [доля кадров с лицом, y центра лица, высота лица]} — output/_work/2549/ugc_face.py (mediapipe)."""
    f = WORK / "ugc_face.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


# ---------------- план ----------------
def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, kind: str | None = None, at: str | None = None,
            lay: str | None = None, style: str | None = None) -> dict:
    kind = kind or "pin"   # юзер 22.12 (v2): «откажись от наших югс — чисто пинтерест югс»   # face (2133) — только шок-реакции, под истории не подходят
    at = "end"
    pos = APP_AT[at]
    nfs = lens(pos, rng, 0 if kind == "ugc" else 999)
    who, bg = SRC_KINDS[kind](rng, use, nfs)
    deg = rng.choice((-1, 1)) * rng.uniform(0.6, 2.0)
    rn = I.rot_need(deg)
    zmax = ZMAX / rn
    cyf = {"ugc": (0.42, 0.58), "pin": (0.45, 0.55), "face": (0.40, 0.50)}[kind]
    zr = {"ugc": (1.02, min(zmax, 1.22)), "pin": (1.0, min(zmax, 1.18)), "face": (1.02, min(zmax, 1.25))}[kind]   # UGC — крупные селфи, сильнее не надо
    def cy(s: dict, z: float) -> float:          # UGC: лицо в верхней трети кадра (юзер: «3 сек лицо»), не туловище
        f = ugc_face().get(Path(s["src"]).name) if kind == "ugc" else None
        return min(0.7, max(0.3, f[1] + 0.14 / z + rng.uniform(-0.02, 0.02))) if f and f[1] else rng.uniform(*cyf)

    for i, s in enumerate(bg):
        lo, hi = zr
        z = rng.uniform(lo, (lo + hi) / 2) if i % 2 == 0 else rng.uniform((lo + hi) / 2, hi)
        s.update(S.rand_box(rng, z, cy(s, z), 0.05 if kind != "ugc" else 0.02))
    if rng.random() < 0.5 and len(bg) > 1:    # наезд то на первом, то на втором куске
        for s in bg:
            z = rng.uniform(*zr)
            s.update(S.rand_box(rng, z, cy(s, z), 0.05 if kind != "ugc" else 0.02))
    app = app_window(rng, use)
    trs = [MUSIC2 / t for t in TT_TRACKS] if plat != "YT" else \
        [p for n in YT_TRACKS for p in (S.NOCID / f"{n}.mp3", *S.NOCID.glob(f"{n}_*.mp3")) if p.exists()][:len(YT_TRACKS)]
    tr = min(trs, key=lambda t: use.get(t.name, 0) + rng.random())
    use[tr.name] = use.get(tr.name, 0) + 1
    v = dict(plat=plat, n=n, k=k, kind=kind, who=who, at=at, pos=pos, bg=bg, app=app,
             lay=lay or ("win" if rng.random() < 0.35 else "full"),
             style="outline", dy=rng.choice((-60, -30, 0, 30, 60)),
             mirror=rng.random() < 0.5, deg=round(deg, 2), rn=round(rn, 4),
             bri=round(rng.uniform(0.0, 0.03), 3), con=round(rng.uniform(0.94, 1.08), 3),
             sat=round(rng.uniform(0.86, 1.16), 3), gam=round(rng.uniform(0.94, 1.06), 3),
             hue=round(rng.uniform(-7, 7), 1), rs=round(rng.uniform(-0.06, 0.06), 3), bs=round(rng.uniform(-0.06, 0.06), 3),
             grain=rng.choice((0, 0, 3, 4)), vig=False,
             win=round(rng.uniform(0.84, 0.92), 3), wy=rng.randint(-60, 60),
             adim=round(rng.uniform(0.84, 0.9), 3), track=tr.name, tdir=str(tr.parent),
             ss=(round(TT_TRACKS[tr.name] - BG_NF / FPS, 3) if tr.name in TT_TRACKS      # хук звука — на склейке в приложение
                 else rng.choice(I.music_starts(str(tr))) + round(rng.uniform(0, 0.9), 2)))
    assert all(s["z"] * rn <= ZMAX + 1e-3 for s in bg), (bg, rn)
    assert sum(s["nf"] for s in bg) == BG_NF
    return v


# ---------------- сборка ----------------
def edge_bad(p: Path) -> list[int]:
    """Кадры с цветной полосой мусора у левого/правого края (юзер 22.12: «странная полоска справа вертикальная»)."""
    out = set()
    for x in (0, W - 24):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", f"crop=24:{H}:{x}:0", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, H, 24, 3).astype(np.int16)
        e, n = (a[:, :, :8], a[:, :, 12:20]) if x == 0 else (a[:, :, 16:], a[:, :, 4:12])
        d = np.abs(e.mean(2) - n.mean(2)).max(2)            # по строкам: край против соседних столбцов
        out |= set(np.where((d > 40).mean(1) > 0.8)[0].tolist())   # почти вся высота резко другая — полоса
    return sorted(out)


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = I.layer(v["k"], v["style"], v["dy"])
    ins, fc, order = [], [], []
    sw, sh = math.ceil(W * v["rn"] / 2) * 2, math.ceil(H * v["rn"] / 2) * 2
    rot = (f",rotate={math.radians(v['deg']):.5f}:ow=iw:oh=ih:c=black,scale={sw}:{sh},"
           f"crop={W}:{H}:{(sw - W) // 2}:{(sh - H) // 2}")
    cum = 0
    for i, s in enumerate(v["bg"]):
        if cum == v["pos"]:
            order.append("app")
        order.append(i)
        cum += s["nf"]
        ins += G.gpu_input(s["src"], crop=(s["x0"], s["y0"], s["w"], s["h"]), resize=(W, H))
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''}{rot},{I.grade(v)},setsar=1[g{i}]")
        if v["lay"] == "win":
            fw, fh = int(W * v["win"]) // 2 * 2, int(H * v["win"]) // 2 * 2
            fc.append(f"[g{i}]split[ga{i}][gb{i}];[gb{i}]scale=108:192,boxblur=6:2,scale={W}:{H},"
                      f"eq=brightness=-0.14:saturation=0.8[bb{i}];[ga{i}]scale={fw}:{fh}[fa{i}];"
                      f"[bb{i}][fa{i}]overlay={(W - fw) // 2}:{(H - fh) // 2 + v['wy']}{I.finish(v)},setsar=1,format=yuv420p[s{i}]")
        else:
            fc.append(f"[g{i}]null{I.finish(v)},format=yuv420p[s{i}]")
    if cum == v["pos"]:
        order.append("app")
    assert order.count("app") == 1, order
    a = v["app"]
    j = len(v["bg"])
    ins += G.gpu_input(a["src"])
    d = v["adim"]
    fc.append(f"[{j}:v]fps={FPS},trim=start_frame={a['f0']}:end_frame={a['f0'] + APP_NF},setpts=PTS-STARTPTS,"
              f"colorchannelmixer=rr={d}:gg={d}:bb={d}{I.finish(v)},setsar=1,format=yuv420p[sa]")
    n = j + 1
    fc.append("".join(f"[s{x}]" if x != "app" else "[sa]" for x in order) +
              f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    wav = tmp.with_suffix(".wav")
    lu = I.audio_wav(Path(v["tdir"]) / v["track"], v["ss"], wav)
    if not -15.5 <= lu <= -12.5:
        wav.unlink(missing_ok=True)
        raise RuntimeError(f"громкость {lu:.1f} LUFS")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav),
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{n + 1}:a", "-t", f"{DUR:.3f}",
                    "-r", str(FPS), *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k",
                    *G.CLEAN, str(tmp)], check=True, timeout=300)
    wav.unlink(missing_ok=True)
    bad = G.bad_frames(tmp) or edge_bad(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def plan() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 254921, "YT": 254922, "IG": 254923}[plat])
        use: dict = {}
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, i % len(PH), use))
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_inspoy_v2_{pl}_{COUNTS[pl]}" / f"{ID}_inspoy_v2_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"   # v2: только Pinterest; v1 сдан, не трогаем


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    old = out / "_old"
    locked = []
    for f in out.glob("*.mp4"):
        old.mkdir(exist_ok=True)
        try:
            f.replace(old / f.name)
        except PermissionError:                  # ролик открыт во вкладке «Тесты» — уберём после сборки
            locked.append(f)
    px = I.px_all()
    print(f"кегль {px} px, строк:", [len(I.pack(k, px)) for k in range(len(PH))], flush=True)
    rng = random.Random(2549)
    use: dict = {}
    grid = [(0, "TT", "pin", "end", "full", "outline"), (1, "TT", "ugc", "end", "full", "outline"),
            (2, "TT", "pin", "end", "win", "outline"), (3, "TT", "ugc", "end", "full", "outline"),
            (4, "YT", "pin", "end", "full", "outline"), (5, "IG", "ugc", "end", "win", "outline"),
            (6, "TT", "pin", "end", "full", "outline"), (7, "YT", "ugc", "end", "full", "outline"),
            (8, "TT", "pin", "end", "full", "outline"), (9, "TT", "ugc", "end", "full", "outline")]
    rows = [variant(rng, plat, i, k, use, kind, at, lay, sty) for i, (k, plat, kind, at, lay, sty) in enumerate(grid)]

    def one(v):
        for _att in range(4):
            dest = out / f"{ID}_v4_t{v['n'] + 1:02d}_ist{v['k'] + 1}_{v['kind']}_{v['at']}_{v['lay']}_{v['plat'].lower()}.mp4"
            try:
                render(v, dest)
                return dest, v
            except Exception as e:  # noqa: BLE001
                print("пересборка", v["n"] + 1, str(e)[-120:], flush=True)
                v = variant(random.Random(time.time_ns()), v["plat"], v["n"], v["k"], {}, v["kind"], v["at"], v["lay"], v["style"])
        raise RuntimeError("тест не собрался")

    def _unused(v):
        dest = out / f"{ID}_v4_t{v['n'] + 1:02d}_ist{v['k'] + 1}_{v['kind']}_{v['at']}_{v['lay']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(10) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["who"], len(v["bg"]), "куска", v["app"]["name"], v["track"],
                  f"зум {max(s['z'] for s in v['bg']) * v['rn']:.2f}", flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    for f in locked:
        for _ in range(30):
            try:
                f.replace(old / f.name)
                break
            except PermissionError:
                time.sleep(1)
        else:
            print("занят, не убран:", f.name, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims_v2")
    prog = Progress(f"build_{ID}_inspoy_walls.py")
    for k in range(len(PH)):
        for sty in ("outline", "shadow"):
            for dy in (-60, -30, 0, 30, 60):
                I.layer(k, sty, dy)
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], {}, v["kind"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Inspoy текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
