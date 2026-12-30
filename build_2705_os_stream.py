#!/usr/bin/env python3
"""POST-2705 OneState Корея · «реакция стримера» (30.12): 300 TT + 300 YT × 7–10 с.

ТЗ: экран пополам — лицо 40 % сверху, OneState 60 % снизу; 3 момента (погоня в метре от полиции, авария, выезд команды) →
самая сильная реакция ещё раз с приближением; корейские субтитры к каждой реакции; баннер промокода STATEDQVH; хуки ТЗ дословно.
Лица — кореянки 2341 (Veo, без речи), вздохи — их же звук. Игра — только записи клиента (архив os_ko_gfx, Parkour, полиция).

  python build_2705_os_stream.py --test [1 2 …] | --smoke N | --batch --jobs 5 [--reverse]   (ПК + ноутбук: заявки)
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import core.qos  # noqa: F401
import matreshka_rp as R
from core import gpu_ffmpeg as G
from core.safe_zones import check_overlay
from core.text_shadow import add_shadow

ROOT = Path(__file__).resolve().parent
ID, CODE = "2705", "STATEDQVH"
W, H, FPS, HF = 1080, 1920, 30, 768                  # HF — лицо, 40 %
HG = H - HF
WK = ROOT / "output" / "_work" / ID
PX, PK = ROOT / "downloads" / "2705" / "px", ROOT / "downloads" / "2591_proxy" / "Parkour.mp4"
FB = ROOT / "fonts" / "ko" / "BlackHanSans-Regular.ttf"
VEO = ROOT / "downloads" / "2341"
WHITE, YEL = (255, 255, 255), (255, 221, 0)

# лицо: (файл, верх окна 1080×768, звук оригинала, вздох от–до); спокойный кусок и кусок «шок → вскрик»
FACE = {"A": ("A_1", 570, "bc7b3e3d", (1.40, 2.75)), "B": ("B_1", 640, "e3236571", (1.22, 2.15)),
        "D": ("D_1", 470, "bc7b3e3d", (1.40, 2.75))}
CALM = {"A": 5.3, "B": 5.3, "D": 4.6}                 # с этой секунды — улыбка/любопытство (момент 1)
WARM = {"A": 3.3, "B": 2.9, "D": 2.5}                 # оживилась, рот открыт (момент 2)
SHOCK = 0.3                                           # отсюда шок → вздох на 1,4 с (главный момент)
# момент: [(файл, от, длина, центр x 0..1)] — внутри одного плана; подпись реакции; key — от какой секунды повтор
M = {
    "night": dict(seg=[(PX / "pol3.mp4", 2.0, 2.3, .5)], sub=["어 어 어!!", "잡힌다 잡힌다!!"]),
    "crew": dict(seg=[(PX / "pol1.mp4", .93, 1.0, .5), (PX / "pol1.mp4", 2.05, 1.0, .5)], sub=["헐 단체로", "출동하는 거야??"]),
    "gang": dict(seg=[(PX / "gang.mp4", 2.55, 1.7, .6)], sub=["갑자기 총격전", "뭐야ㅋㅋㅋ"]),
    "wall": dict(seg=[(PK, 74.95, 2.3, .5)], sub=["밑에! 밑에!", "경찰 있어!!"]),
    "p1": dict(seg=[(PK, 110.95, 2.8, .55)], sub=["야 뒤에 뒤에!!", "바로 뒤야!!!"], key=111.05),
    "p2": dict(seg=[(PK, 116.1, 2.9, .55)], sub=["야 뒤에 뒤에!!", "바로 뒤야!!!"], key=116.3),
    "p3": dict(seg=[(PK, 60.05, 2.9, .45)], sub=["아니 이걸", "넘는다고?!!"], key=60.2),
    "p4": dict(seg=[(PK, 127.35, 2.9, .5)], sub=["아니 이걸", "넘는다고?!!"], key=127.4),
}
TR = PX / "theft_trailer.mp4"                         # новые записи клиента 30.12 («Car thefts», каждый кадр 24 к/с — один раз)
M.update({
    "burn": dict(seg=[(TR, 3.2, 1.47, .52)], sub=["야 저 차", "훔쳐서 튄다!!"]),
    "drone": dict(seg=[(TR, 6.0, 1.67, .5)], sub=["헐 드론까지", "쫓아온다고??"]),
    "block": dict(seg=[(TR, 10.0, 1.83, .47)], sub=["길 다 막았는데", "뚫는다고?!!"]),
    "speed": dict(seg=[(PX / "theft_8.mp4", 8.2, 2.3, .5)], sub=["속도 봐 속도!!", "200km 넘었어!!"]),
    "rush": dict(seg=[(PX / "theft_8.mp4", 4.07, 1.47, .5)], sub=["오토바이 뭐야", "미쳤다ㅋㅋㅋ"]),
    "sneak": dict(seg=[(PX / "theft_15.mp4", 1.65, 2.2, .55)], sub=["잠깐 저거", "남의 차잖아??"]),
    "patrol": dict(seg=[(PX / "theft_16.mp4", 3.2, 2.1, .72)], sub=["경찰차 떴다!!", "빨리 빨리!!"]),
    "box": dict(seg=[(TR, 13.2, 1.47, .5), (TR, 14.8, 1.27, .55)], sub=["헐 포위됐어!!", "완전 끝났다ㅋㅋ"], key=13.2),
})
HOOK = {1: ["경찰 추격전 보다가", "나도 모르게 소리 지른 이유"], 2: ["이 게임 처음 본 내 반응ㅋㅋ", "마지막에 소리 지름"]}   # ТЗ дословно
AGAIN = [["다시 봐도", "심장 떨어질 뻔ㅋㅋㅋ"], ["내 표정", "실화냐ㅋㅋㅋㅋ"]]
REP = 1.9                                             # повтор с приближением, с
MUSIC = [ROOT / "downloads/yt_music_fix_1119/noCID" / n for n in ("phonk_633169.mp3", "trap_591318.mp3", "drill_438398.mp3", "trap_623043.mp3")]
BOOM = ROOT / "downloads/matryoshka/sfx_meme/boom_392646.mp3"
# № → лицо, хук, моменты (последний — главный), повтор: full — лицо на весь экран, split — обе половины ближе
TESTS = {1: dict(face="A", hook=1, mom=["night", "crew", "p1"], rep="full", again=1, mus=0),
         2: dict(face="B", hook=2, mom=["gang", "crew", "p3"], rep="split", again=0, mus=1),
         3: dict(face="D", hook=1, mom=["crew", "night", "p2"], rep="full", again=0, mus=2),
         4: dict(face="A", hook=2, mom=["wall", "gang", "p4"], rep="split", again=1, mus=3),
         5: dict(face="B", hook=1, mom=["night", "wall", "p2"], rep="full", again=1, mus=0)}


def banner() -> Path:
    """Баннер клиента (анимация 6 с) → узкая полоска 600×… с прозрачностью."""
    d = WK / "banner_500.mov"
    if not d.exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        tmp = d.with_suffix(".part.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ROOT / "downloads/korea_onestate2/banner/banner.mov"), "-vf",
                        "crop=984:252:48:834,scale=500:-2:flags=lanczos,format=argb", "-c:v", "qtrle", "-r", "30", "-an", str(tmp)], check=True)
        tmp.replace(d)
    return d


@functools.lru_cache(maxsize=None)
def text_png(lines: tuple[str, ...], px: int, cy: int, col: tuple, name: str) -> tuple[Path, int, int]:
    """Строки ровно по центру, блок по высоте вокруг cy; белый + жёлтый, тонкая обводка и мягкая тень."""
    f = ImageFont.truetype(str(FB), px)
    while max(f.getlength(s) for s in lines) > 780:
        px -= 2
        f = ImageFont.truetype(str(FB), px)
    adv = round(px * 1.18)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        d.text((W / 2, cy + (i - (len(lines) - 1) / 2) * adv), s, font=f, fill=col[i % len(col)], anchor="mm",
               stroke_width=max(4, px // 14), stroke_fill=(0, 0, 0))
    if bad := check_overlay(img):
        raise SystemExit(f"{name}: вне безопасной зоны {bad}")
    img = add_shadow(img, blur=8, opacity=0.55, offset=(0, 4), grow=2, pad=0)
    b = img.getbbox()
    p = WK / "layers" / f"{name}.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    img.crop(b).save(p, compress_level=1)
    return p, b[0], b[1]


def live_png() -> Path:
    p = WK / "layers" / "live.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    s = 3
    im = Image.new("RGBA", (124 * s, 50 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 124 * s - 1, 50 * s - 1), 12 * s, fill=(232, 28, 44, 255))
    d.ellipse((14 * s, 18 * s, 28 * s, 32 * s), fill=(255, 255, 255, 255))
    d.text((74 * s, 26 * s), "LIVE", font=ImageFont.truetype(str(R.F_BLACK), 30 * s), fill=(255, 255, 255), anchor="mm")
    im.resize((124, 50), Image.LANCZOS).save(p)
    return p


def even(v: float) -> int:
    return int(v) // 2 * 2


def game_crop(cx: float, z: float, cy: float = 0.5) -> tuple[int, int, int, int]:
    ch = even(1080 / z)
    cw = even(ch * W / HG)
    return even(min(max(cx * 1920 - cw / 2, 0), 1920 - cw)), even((1080 - ch) * cy), cw, ch


def plan(v: dict) -> dict:
    """Куски по кадрам: игра, лицо, подписи."""
    g, f, subs, n = [], [], [], 0
    fk = FACE[v["face"]]
    parts = []
    for m in v["mom"]:
        a = n
        for p, s, ln, cx in M[m]["seg"]:
            k = round(ln * FPS)
            g.append((p, s, k, game_crop(cx, 1.0)))
            n += k
        parts.append((a, n))
    for (a, b), s in zip(parts, (CALM[v["face"]], WARM[v["face"]], SHOCK)):   # лицо меняется вместе с моментом игры
        f.append((s, b - a, 1.0))
    end = n
    mm = M[v["mom"][-1]]
    r = round(REP * FPS)
    p, _, ln0, cx = mm["seg"][0]
    r = min(r, round(ln0 * FPS)) if len(mm["seg"]) > 1 else r             # повтор не заходит за склейку
    g.append((p, mm["key"], r, game_crop(cx, 1.3, 0.35)))
    gasp = fk[3]
    f.append((max(0.0, gasp[0] - 0.25), r, 1.3))
    return dict(g=g, f=f, parts=parts, end=end, n=n + r)


def audio(v: dict, pl: dict, dest: Path) -> None:
    n = pl["n"] * R.SR // FPS
    dur, t = n / R.SR, np.arange(n, dtype=np.float32) / R.SR
    mus = MUSIC[v["mus"]]
    mu = R.load_audio(mus, max(0.0, R.music_ss(mus)), dur)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    end = pl["end"] / FPS
    duck = np.where((t > end - 0.12) & (t < end + 0.22), 0.12, 1.0)        # провал перед повтором
    mix = mu * duck[:, None]

    def put(path, t0, ss, ln, db):
        s = R.load_audio(path, ss, ln)
        s = s * 10 ** ((db - R.loud_db(s)) / 20)
        e = int(0.03 * R.SR)
        s[:e] *= np.linspace(0, 1, e)[:, None]
        s[-e:] *= np.linspace(1, 0, e)[:, None]
        i = max(0, int(t0 * R.SR))
        k = min(len(s), n - i)
        mix[i:i + k] += s[:k]

    name = FACE[v["face"]][2]
    veo = next((VEO / "veo_zip1").glob(f"*{name}.mp4"))
    wav = WK / f"gasp_{name}.wav"
    if not wav.exists():                                                   # чище: гул комнаты вниз
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(veo), "-vn", "-af", "highpass=f=350,afftdn=nr=18:nf=-38", "-ar", str(R.SR), str(wav)], check=True)
    a, b = FACE[v["face"]][3]
    c3 = pl["parts"][-1][0] / FPS
    put(wav, c3 + a - SHOCK, a, b - a, -15.0)                                      # вздох ровно на своём кадре лица
    put(wav, end + 0.25, a, min(b - a, pl["n"] / FPS - end - 0.3), -14.0)
    for x, _ in pl["parts"][1:]:
        put(R.WHOOSH[x % 2], x / FPS - 0.2, 0.0, 0.8, -24.0)
    put(R.WHOOSH[0], end - 0.25, 0.0, 0.8, -20.0)
    put(BOOM, end + 0.1, 0.0, min(1.2, dur - end - 0.15), -18.0)
    fo = int(0.3 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


def render(no: int, v: dict, dest: Path) -> dict:
    pl = plan(v)
    fk = FACE[v["face"]]
    keep = WK / "keep"
    keep.mkdir(parents=True, exist_ok=True)
    wav = keep / f"{dest.stem}.wav"
    audio(v, pl, wav)
    ins, fc, k = [], [], 0

    def add(path, ss, nf, vf, lab):
        nonlocal k
        ins.extend(["-ss", f"{max(0.0, ss - 0.25 / FPS):.4f}", "-t", f"{nf / FPS + 0.2:.3f}", "-i", str(path)])
        fc.append(f"[{k}:v]setpts=PTS-STARTPTS,trim=end_frame={nf},{vf},setsar=1,format=yuv420p[{lab}]")
        k += 1

    full = v["rep"] == "full"
    for i, (p, s, nf, (x, y, cw, ch)) in enumerate(pl["g"]):
        add(p, s, nf, f"crop={cw}:{ch}:{x}:{y},scale={W}:{HG}:flags=lanczos", f"g{i}")
    fp = VEO / "veo_px" / f"{fk[0]}.mp4"
    fm = "hflip," if v.get("fmir") else ""
    for i, (s, nf, z) in enumerate(pl["f"]):
        if z == 1.0:
            add(fp, s, nf, f"{fm}crop={W}:{HF}:0:{fk[1]}", f"f{i}")
        elif full:                                                         # лицо на весь экран, на вскрике — резкое приближение
            zw, zh = even(W / 1.25), even(H / 1.25)
            fc.append(f"[{k}:v]setpts=PTS-STARTPTS,trim=end_frame={nf},{fm}split[qa][qb];[qb]crop={zw}:{zh}:{(W - zw) // 2}:{even(fk[1] - 330)},"
                      f"scale={W}:{H}:flags=lanczos[qz];[qa][qz]overlay=0:0:enable='gte(n,9)',setsar=1,format=yuv420p[f{i}]")
            ins.extend(["-ss", f"{max(0.0, s - 0.25 / FPS):.4f}", "-t", f"{nf / FPS + 0.2:.3f}", "-i", str(fp)])
            k += 1
        else:
            cw, ch = even(W / z), even(HF / z)
            add(fp, s, nf, f"{fm}crop={cw}:{ch}:{(W - cw) // 2}:{even(fk[1] + (HF - ch) * 0.55)},scale={W}:{HF}:flags=lanczos", f"f{i}")
    ng = len(pl["g"])
    if full:
        fc.append(f"[g{ng - 1}]nullsink")
        fc.append("".join(f"[g{i}]" for i in range(ng - 1)) + f"concat=n={ng - 1}:v=1:a=0,settb=1/30,setpts=N[gm]")
        fc.append("[f0][f1][f2]concat=n=3:v=1:a=0,settb=1/30,setpts=N[fm];[fm][gm]vstack=2[m0];[m0][f3]concat=n=2:v=1:a=0,settb=1/30,setpts=N[bg]")
    else:
        fc.append("".join(f"[g{i}]" for i in range(ng)) + f"concat=n={ng}:v=1:a=0,settb=1/30,setpts=N[gm]")
        fc.append("[f0][f1][f2][f3]concat=n=4:v=1:a=0,settb=1/30,setpts=N[fm];[fm][gm]vstack=2[bg]")
    # settb+setpts=N после каждой склейки: иначе метки лица и игры расходятся на 1 мкс и кадры теряются
    # слои: хук — на шве до конца первого момента; дальше на его месте подписи реакций; баннер — весь ролик
    lay = [(text_png(tuple(HOOK[v["hook"]]), 72, HF + 6, (WHITE, YEL), f"h{v['hook']}"), 0, pl["parts"][0][1])]
    for m, (a, b) in list(zip(v["mom"], pl["parts"]))[1:]:
        lay.append((text_png(tuple(M[m]["sub"]), 88, HF + 6, (WHITE, YEL), f"s_{m}"), a + 5, b))
    lay.append((text_png(tuple(AGAIN[v["again"]]), 88, 330 if full else HF + 6, (WHITE, YEL), f"r{v['again']}_{v['rep']}"), pl["end"] + 9, pl["n"]))
    cur = "bg"
    for j, ((png, x, y), a, b) in enumerate(lay):
        ins.extend(["-i", str(png)])
        yy = f"{y}+26*max(0\\,1-(n-{a})/4)" if a else str(y)               # короткий въезд снизу
        fc.append(f"[{cur}][{k}:v]overlay={x}:'{yy}':enable='between(n,{a},{b - 1})'[t{j}]")
        cur, k = f"t{j}", k + 1
    ins.extend(["-i", str(live_png()), "-stream_loop", "-1", "-i", str(banner()), "-i", str(wav)])
    fc.append(f"[{cur}][{k}:v]overlay=140:206[l1];[l1][{k + 1}:v]overlay=290:1408:shortest=1,trim=end_frame={pl['n']},format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{k + 2}:a", "-frames:v",
                        str(pl["n"]), "-r", "30", *G.NVENC, *R.LOUD, "-t", f"{pl['n'] / FPS:.3f}", *G.CLEAN, str(tmp)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-700:])
    tmp.replace(dest)
    return dict(sec=round(pl["n"] / FPS, 2), bad=G.bad_frames(dest))


# ---------------- партия 300 TT + 300 YT ----------------
N_PL = 300
OUTS = {p: ROOT / "output" / f"2705_onestate_korea_{CODE}_{p}_{N_PL}" for p in ("TT", "YT")}
CHASE = ["night", "speed", "patrol", "drone", "wall"]           # хук 1 — «смотрел погоню»
ANY = ["gang", "crew", "burn", "sneak", "rush", "block", "night", "speed"]
MID = ["crew", "gang", "block", "burn", "drone", "sneak", "rush", "wall", "patrol", "speed", "night"]
TOPS = ["p1", "box", "p3", "p2", "box", "p4"]
MUSIC += [ROOT / "downloads/yt_music_fix_1119/noCID" / n for n in ("trap_512482.mp3", "funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3")]


def plan_row(i: int, salt: int = 0) -> dict:
    rng = np.random.default_rng([2705, i, salt])
    hook = 1 + i // 3 % 2
    top = TOPS[(i // 6 + i % 6) % len(TOPS)]
    no = {"wall"} if top[0] == "p" else set()                   # паркур и стена — одна запись, вместе не ставим
    m1 = str(rng.choice([m for m in (CHASE if hook == 1 else ANY) if m not in no]))
    m2 = str(rng.choice([m for m in MID if m not in no | {m1}]))
    return dict(face="ABD"[i % 3], hook=hook, mom=[m1, m2, top], rep="full" if i // 6 % 2 else "split", again=int(rng.integers(2)),
                mus=int(rng.integers(len(MUSIC))), fmir=bool(rng.integers(2)))


def _gray(args: list) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "3", *args, "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 40, 60).astype(np.float32)


@functools.lru_cache(maxsize=400)
def _ref(p: str, s: float, nf: int, crop: tuple) -> np.ndarray:
    x, y, cw, ch = crop
    return _gray(["-ss", f"{max(0.0, s - 0.25 / FPS):.4f}", "-t", f"{nf / FPS + 0.2:.3f}", "-i", p, "-vf",
                  f"trim=end_frame={nf},crop={cw}:{ch}:{x}:{y},scale={W}:{HG}:flags=area,crop={W}:460:0:145,scale=60:40:flags=area"])


def verify(v: dict, f: Path) -> None:
    """Каждый кадр игры = кадр исходника по плану; повторы, пустые кадры, громкость."""
    pl = plan(v)
    out = _gray(["-i", str(f), "-vf", f"crop={W}:460:0:{HF + 145},scale=60:40:flags=area"])
    if len(out) != pl["n"]:
        raise RuntimeError(f"кадров {len(out)} из {pl['n']}")
    ref = np.concatenate([_ref(str(p), s, nf, c) for p, s, nf, c in (pl["g"] if v["rep"] == "split" else pl["g"][:-1])])
    o = out[:len(ref)]
    d = np.abs((o - o.mean((1, 2), keepdims=True)) - (ref - ref.mean((1, 2), keepdims=True))).mean((1, 2))
    if len(o) != len(ref) or (d > 7).any():
        raise RuntimeError(f"игра не совпала с исходником: {int((d > 7).sum())} кадров, макс {d.max():.1f}")
    dr = np.abs(np.diff(ref, axis=0)).mean((1, 2))
    bad = [b for b in G.bad_frames(f) if not (0 < b <= len(dr) and dr[max(0, b - 2):b + 1].min() < 0.4)]    # повтор самой записи — не брак
    if bad:
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    lu = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    if not -17 <= lu <= -12:
        raise RuntimeError(f"громкость {lu}")


def batch(jobs: int, rev: bool, upto: int, out: Path | None = None) -> int:
    from core.farm_node import Claims, Progress, local_dir
    cl = Claims(WK / ("claims" if out is None else "claims_smoke"))
    prog = Progress("build_2705_os_stream.py")
    banner(), live_png()
    td = local_dir(WK / "jobs")
    td.mkdir(parents=True, exist_ok=True)
    for p in OUTS.values():
        (out or p).mkdir(parents=True, exist_ok=True)
    rows = list(range(upto))
    made, t0 = [0], time.time()

    def one(i):
        pt = ("TT", "YT")[i % 2]
        key, dest = f"{i:04d}", (out or OUTS[pt]) / f"2705_onestate_korea_{pt.lower()}_{i // 2 + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        tmp = td / dest.name
        for salt in range(6):
            v = plan_row(i, salt)
            try:
                render(i, v, tmp)
                verify(v, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, v["mom"], v["rep"], str(e)[-240:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        part = dest.with_suffix(".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
        (WK / "keep" / f"{dest.stem}.wav").unlink(missing_ok=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, .01)
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2705 Ванстейт Корея: сборка и проверка ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if rev else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", nargs="*", type=int)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--smoke", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.batch or a.smoke:
        return batch(a.jobs, a.reverse, a.smoke or 2 * N_PL, WK / "qa" if a.smoke else None)
    if a.test is not None:
        out = WK / "test"
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        banner(), live_png()
        nos = a.test or list(TESTS)

        def one(no):
            v = TESTS[no]
            d = out / f"{ID}_{no}_{v['face']}_hook{v['hook']}_{'-'.join(v['mom'])}_{v['rep']}.mp4"
            try:
                return f"{d.name}: {json.dumps(render(no, v, d))}"
            except Exception as e:  # noqa: BLE001
                return f"{d.name}: ОШИБКА {str(e)[-700:]}"
        with ThreadPoolExecutor(3) as ex:
            for s in ex.map(one, nos):
                print(s, flush=True)
        print(f"{time.time() - t0:.0f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
