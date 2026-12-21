#!/usr/bin/env python3
"""1738 «Жизнь в Матрёшке» v2 (23.11, юзер: «соотношение поменьше как раньше… просто белый тт текст и всё на чёрном»).

Поверх build_1738_matreshka.py (моменты, субтитры, окна, банк, проверки — оттуда), меняется:
  - раскладка 1647: чёрный фон 1080×1920, окно игры 1:1 во всю ширину (1080×1080, y 440–1520);
  - хук — белый текст TikTok Sans без плашки над окном (y 200–416), мягкая тень;
  - субтитры внизу окна (y ~1290–1320), промо OTDUSHI — поверх верха окна, без затемнения (клиент 18.11);
  - моменты — только смешные по docs/HUMOR_ATTENTION.md (действие другого игрока/полиции + живая реакция), веса;
  - мем-звуки (юзер 23.11: «больше мемных, но чтоб не мешало»): главный — в паузе сразу после ударной реплики,
    второй (тише) — в другой паузе; никогда поверх голоса и не на плашке;
  - музыка — только одобренные треки (output/_work/1738/v2/tracks.json);
  - папки с промокодом: output/1738_matreshka_OTDUSHI_{TT,YT}_150.

  python build_1738_v2.py --test 6          # тесты → output/_work/1738/v2/test/1738 + qa_1738.jpg
  python build_1738_v2.py --batch --jobs 4 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import os

os.environ.setdefault("GPU_STAGGER", "1")            # 23.11 днём один проект: ночные ограничения (3 с, 3 распаковки) сняты
os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")
os.environ.setdefault("MR_DEC", "8")
os.environ.setdefault("MR_VRAM", "6300")
os.environ.setdefault("MR_SHADE", "2")               # светотень плотнее: окна момента одинаковые по времени

import numpy as np
from PIL import Image, ImageFilter

import build_1738_matreshka as B
from core import gpu_ffmpeg as G
from core.safe_zones import check_box

ROOT = B.ROOT
W, H = B.W, B.H
WY, WS = 440, 1080                                   # окно игры 1:1
CODE = "OTDUSHI"
V2 = B.WORK / "v2"
B.WORK = V2                                          # планы, банк, заявки, кэш прогнозов, тесты — отдельно от v1
B.STRIP = (WY + 60, 1230)                            # сверка/отпечатки: окно между верхом и субтитрами
B.SY0, B.SY1 = B.STRIP

TRACKS_JSON = V2 / "tracks.json"                     # одобренные юзером треки (имена файлов в music_funny)
B.TRACKS = (json.loads(TRACKS_JSON.read_text(encoding="utf-8")) if TRACKS_JSON.exists()
            else ["dustytrail_315882.mp3", "quirky_616896.mp3"])

# моменты: смешные по HUMOR_ATTENTION (вес = доля в партии); остальные 1738 — не берём
KEEP = {"g_look": 1.6, "g_stolen": 1.6, "f6_habib": 1.6, "f1_maski": 1.5, "g_zakryli": 1.4, "f1_ueb": 1.4,
        "f4_4500": 1.4, "f3_netprav": 1.1, "g_posidet": 1.1, "g_ogurcy": 1.0, "f3_alisher": 0.9, "f5_ekzamen": 0.9,
        "f6_mest": 0.9}
B._M[:] = [m for m in B._M if m[5] != "1738" or m[0] in KEEP]
# 23.11 юзер: «моменты заканчиваются на неудачных местах… мысль не завершается» — конец ролика только после
# законченной ударной фразы (k1) и не позже начала новой мысли (b); время — по словам demucs+whisper
ENDS = {"g_look": (3010.6, 3013.4), "g_stolen": (585.9, 586.5), "f6_habib": (163.1, 163.7), "f1_maski": (327.0, 327.6),
        "g_zakryli": (3369.9, 3370.5), "f1_ueb": (210.7, 211.3), "f4_4500": (74.0, 74.6), "f3_netprav": (567.9, 568.5),
        "g_posidet": (2032.55, 2032.75), "g_ogurcy": (1975.9, 1976.5), "f3_alisher": (462.0, 462.6),
        "f5_ekzamen": (568.7, 569.3), "f6_mest": (266.3, 266.9)}
B.FIX2.update({"g_ogurcy": dict(B.FIX2.get("g_ogurcy", {}), a=1962.0),       # без меню рейсов в начале (п.9)
               "f3_alisher": dict(B.FIX2.get("f3_alisher", {}), a=449.8),     # без экрана обмена
               # угон: без меню багажника в начале и в конце (тест v2: 21 с, начало и конец — меню)
               "g_stolen": dict(a=570.5, b=586.4, k0=571.1, k1=585.8, dur=(13.0, 16.2))})

# ---------------- мем-звуки ----------------
SM = ROOT / "downloads" / "matryoshka" / "sfx_meme"
SR = ROOT / "downloads" / "drops_beats" / "sfx_ref" / "meme"
SFX = {                                              # файл, начало звука, длина (без тишины и длинных хвостов)
    "boom": (SM / "boom_392646.mp3", 0.10, 1.15),
    "rip": (SM / "needlerip_100415.mp3", 0.60, 0.85),
    "scratch": (SM / "scratch_108233.mp3", 0.17, 0.70),
    "what": (SM / "what_388653.mp3", 0.02, 1.30),
    "fail": (SM / "fail_259683.mp3", 0.17, 1.90),
    "trombone": (SM / "trombone_6347.mp3", 0.29, 2.40),
    "ohno": (SM / "ohnoo_229612.mp3", 0.66, 2.20),
    **{f"b{i}": (SR / f"b{i}_v1.wav", 0.07, 1.15) for i in range(1, 6)},
}
BOOMS = ["boom", "b1", "b2", "b3", "b4", "b5"]
KIND = {                                             # (главный — после удара, второй — тише, в другой паузе)
    "g_look": (BOOMS, ["what", "rip"]), "g_stolen": (["ohno", "boom", "b2"], ["what", "scratch"]),
    "f6_habib": (BOOMS, ["what", "rip"]), "f1_maski": (["ohno", "trombone"], BOOMS),
    "g_zakryli": (["trombone", "ohno"], BOOMS), "f1_ueb": (BOOMS, ["what", "scratch"]),
    "f4_4500": (["what", "fail"], ["trombone"] + BOOMS[:2]), "f3_netprav": (["fail", "trombone"], ["what"]),
    "g_posidet": (["what"] + BOOMS[:2], ["scratch"]), "g_ogurcy": (["what", "ohno"], BOOMS[:3]),
    "f3_alisher": (["trombone", "fail"], ["what"]), "f5_ekzamen": (["fail", "boom"], ["what"]),
    "f6_mest": (BOOMS, ["what", "rip"]),
}
_SG: dict = {}


def sfx_gain(name: str, target: float) -> float:
    """Усиление куска звука до target дБ RMS (по звучащей части)."""
    if name not in _SG:
        p, st, ln = SFX[name]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{st}", "-t", f"{ln}", "-i", str(p), "-ac", "1",
                              "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32)
        fr = a[: len(a) // 160 * 160].reshape(-1, 160)
        rms = np.sqrt((fr ** 2).mean(1)) + 1e-9
        db = 20 * np.log10(rms)
        loud = rms[db > db.max() - 20]
        _SG[name] = float(20 * np.log10(np.sqrt((loud ** 2).mean())))
    return round(target - _SG[name], 2)


def plan_meme(m: dict, v: dict) -> list:
    """Паузы речи в ролике → главный мем-звук сразу после ударной реплики, второй (70 %) — в другой паузе."""
    rng = random.Random(v["shade"] ^ 0x5F17)
    S, Dv, P0 = v["S"], v["N"] / v["fps"], v["P0"]
    sp = sorted((a - S, b - S) for a, b in B.speech(m) if b > S and a < S + Dv)
    gaps, t = [], 0.0
    for a, b in sp:
        if a - t > 0:
            gaps.append((t, a))
        t = max(t, b)
    gaps.append((t, Dv))
    pr0, pr1 = P0 - 0.25, P0 + B.PROMO_LEN + 0.15

    def fit(g, min_len):
        a, b = g
        if b - a < min_len or a < 0.6 or a > Dv - 0.5:
            return None
        if a < pr1 and b > pr0:                          # пауза задевает плашку — берём кусок до неё / после
            if pr0 - a >= min_len:
                b = pr0
            elif b - pr1 >= min_len:
                a = pr1
            else:
                return None
        return a, b
    out = []
    k0, k1 = m["k0"] - S, m["k1"] - S
    main = [fit(g, 0.38) for g in gaps if k0 + 0.4 <= g[0] <= k1 + 2.5]
    main = [g for g in main if g]
    mk, sk = KIND.get(m["id"], (BOOMS, ["what"]))
    if m.get("button"):                                  # 1739: «кнопка» в тишине после удара — звук целиком
        qs, room = quiet_after(m)
        a_ = qs - S + 0.02
        tail = Dv - a_
        fits = [n_ for n_ in mk if SFX[n_][2] <= tail + 0.01] or [n_ for n_ in ("boom", "b2", "b4", "rip", "scratch")
                                                                  if SFX[n_][2] <= tail + 0.01]
        if fits:
            nm = rng.choice(fits)
            out.append(dict(n=nm, t=round(a_, 3), ln=SFX[nm][2], g=sfx_gain(nm, -13.5 + rng.uniform(-1, 1))))
        main = []
    if main:
        a, b = main[0]
        nm = rng.choice(mk)
        ln = min(SFX[nm][2], max(0.45, b - a + 0.12))     # хвост ≤ 0.12 с под следующим словом — с затуханием
        out.append(dict(n=nm, t=round(a + 0.05, 3), ln=round(ln, 3), g=sfx_gain(nm, -13.5 + rng.uniform(-1, 1))))
    for p_ in (0.85, 0.45):                              # ещё 1–2 акцента тише, в других паузах (юзер: «больше»)
        if rng.random() >= p_:
            continue
        sec = [fit(g, 0.35) for g in gaps]
        sec = [g for g in sec if g and all(abs(g[0] - o["t"]) > 1.5 for o in out)]
        if not sec:
            break
        a, b = rng.choice(sec)
        if m.get("button"):                              # 1739: второй мем — только если влезает целиком
            ok_ = [s for s in sk if SFX[s][2] <= b - a + 0.05 and s not in [o["n"] for o in out]]
            if not ok_:
                continue
            nm = rng.choice(ok_)
            out.append(dict(n=nm, t=round(a + 0.04, 3), ln=SFX[nm][2], g=sfx_gain(nm, -17.5 + rng.uniform(-1, 1))))
            continue
        nm = rng.choice([s for s in sk if s not in [o["n"] for o in out]] or sk)
        ln = min(SFX[nm][2], max(0.35, b - a + 0.1))
        out.append(dict(n=nm, t=round(a + 0.04, 3), ln=round(ln, 3), g=sfx_gain(nm, -17.5 + rng.uniform(-1, 1))))
    return sorted(out, key=lambda o: o["t"])


# ---------------- геометрия окна ----------------
def crop_cand(m: dict, rng: random.Random) -> tuple[int, int, int, int]:
    """Кроп 1:1: сторона 78–98 % высоты исходника, герой по центру ±14 % и на 42–62 % высоты окна."""
    sw, sh, _ = B.src_info(m["src"])
    s = int(rng.uniform(0.70, 1.0) * sh) // 2 * 2       # 23.11: окна у момента одинаковые — шире кроп (уникальность)
    cx = m["hx"] * sw + rng.uniform(-0.24, 0.24) * s
    x0 = int(min(max(cx - s / 2, 0), sw - s)) // 2 * 2
    hy = m["hy"] * sh
    lo, hi = max(0.0, hy - 0.62 * s), min(sh - s, hy - 0.42 * s)
    y0 = int(rng.uniform(lo, hi) if hi >= lo else min(max(hy - 0.5 * s, 0), sh - s)) // 2 * 2
    return x0, y0, s, s


def pred_bits(fr, k: float, c: tuple):
    torch, _ = B._torch()
    import torch.nn.functional as F
    x0, y0, w, h = c
    r0 = y0 + h * (B.SY0 - WY) / WS
    r1 = y0 + h * (B.SY1 - WY) / WS
    sub = fr[:, :, int(r0 / k):int(r1 / k), int(x0 / k):int((x0 + w) / k)].float()
    g = F.adaptive_avg_pool2d(sub, (16, 17))[:, 0]
    d = (g[:, :, 1:] > g[:, :, :-1]).reshape(len(fr), -1)
    gm = g.flip(-1)
    dm = (gm[:, :, 1:] > gm[:, :, :-1]).reshape(len(fr), -1)
    return d.to(fr.dtype) * 2 - 1, dm.to(fr.dtype) * 2 - 1


def _ref_run(v: dict) -> bytes:
    """Эталон сверки — распаковка ПРОЦЕССОРОМ (видеодекодер занят сборкой; заодно независимая проверка)."""
    fps, N = v["fps"], v["N"]
    q = 5
    y0, y1 = (B.SY0 - WY) // q, (B.SY1 - WY) // q
    x, y, cw, ch = v["crop"]
    if os.environ.get("MR_REF_GPU") == "1":
        inp = [*G.gpu_input(B.SRC[v["src"]], crop=tuple(v["crop"]), resize=(WS // q, WS // q))]
        pre = ""
    else:
        inp = ["-threads", "4", "-i", str(B.SRC[v["src"]])]
        pre = f"crop={cw}:{ch}:{x}:{y},scale={WS // q}:{WS // q}:flags=area,"
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{v['S']:.4f}", "-t", f"{N / fps + 0.4:.3f}", *inp,
                           "-vf", f"{pre}fps={fps},setpts=PTS-STARTPTS,trim=end_frame={N},crop=iw:{y1 - y0}:0:{y0},"
                                  f"scale={B.GW_}:{B.GH_}:flags=area,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True).stdout


def _ref_run_old(v: dict) -> bytes:
    fps, N = v["fps"], v["N"]
    q = 5
    y0, y1 = (B.SY0 - WY) // q, (B.SY1 - WY) // q
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{v['S']:.4f}", "-t", f"{N / fps + 0.4:.3f}",
                           *G.gpu_input(B.SRC[v["src"]], crop=tuple(v["crop"]), resize=(WS // q, WS // q)),
                           "-vf", f"fps={fps},setpts=PTS-STARTPTS,trim=end_frame={N},crop=iw:{y1 - y0}:0:{y0},"
                                  f"scale={B.GW_}:{B.GH_}:flags=area,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True).stdout


_shade_orig = B.shade_field


def shade_field(seed: int) -> np.ndarray:
    f = _shade_orig(seed).copy()                     # светотень только на окне игры (фон — чистый чёрный)
    f[:WY] = 0
    f[WY + WS:] = 0
    return f


def hook_white(lines: list[str]) -> tuple[Image.Image, tuple]:
    """Белый текст TikTok Sans без плашки над окном (полоса 200…WY−24), мягкая тень."""
    px = 68
    f = B.font(px, B.F_BLACK)

    def tall(p_, f_):
        a_, d_ = f_.getmetrics()
        return round(p_ * 1.18) * (len(lines) - 1) + a_ + d_ > WY - 24 - 204
    while px > 40 and (max(B.line_w(s, f, px) for s in lines) > 790 or tall(px, f)):
        px -= 2
        f = B.font(px, B.F_BLACK)
    asc, desc = f.getmetrics()
    adv = round(px * 1.18)
    th = adv * (len(lines) - 1) + asc + desc
    y0 = 200 + (WY - 24 - 200 - th) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i, s in enumerate(lines):
        B.draw_line(sh, W / 2, y0 + i * adv + asc + 4, s, f, px, (0, 0, 0, 160))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    for i, s in enumerate(lines):
        B.draw_line(img, W / 2, y0 + i * adv + asc, s, f, px, (255, 255, 255, 255))
    tw = max(B.line_w(s, f, px) for s in lines)
    return img, (round(W / 2 - tw / 2), y0, round(W / 2 + tw / 2), y0 + th)


def layers(v: dict, work: Path) -> tuple[list, list]:
    work.mkdir(parents=True, exist_ok=True)
    ins, ovs = [], []

    def add(img: Image.Image, box, name: str, t0=None, t1=None):
        assert not check_box(W, H, box), (name, check_box(W, H, box))
        bb = img.getbbox()
        x, y = bb[0] // 2 * 2, bb[1] // 2 * 2
        p = work / f"{name}.png"
        img.crop((x, y, bb[2], bb[3])).save(p, compress_level=1)
        ins.append(p)
        ovs.append((len(ins) - 1, x, y, t0, t1))

    if v.get("shade") is not None:
        p_ = work / "shade.png"
        B.shade_img(v["shade"]).save(p_, compress_level=1)
        ins.append(p_)
        ovs.append((len(ins) - 1, 0, 0, None, None))
    img, box = hook_white(B.HOOKS[v["key"]])
    add(img, box, "hook")
    for i, (a, b, txt) in enumerate(v["subs"]):
        im, bx = B.sub_img(txt, v["sub_y"], v["sub_px"])
        add(im, bx, f"s{i:02d}", a, b)
    return ins, ovs


def render(v: dict, dest: Path, work: Path, pdir: Path) -> None:
    fps, N = v["fps"], v["N"]
    Dv = N / fps
    x, y, cw, ch = v["crop"]
    ins, ovs = layers(v, work)
    pxy = B.promo_frames(pdir, v["proj"], fps, *v["promo"])
    P0 = v["P0"]
    fc = (f"[0:v]fps={fps},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
          f"pad={W}:{H}:0:{WY}:black[b0];")
    last = "b0"
    for j, (k, ox, oy, t0, t1) in enumerate(ovs):
        en = ""
        if t0 is not None:
            hi = Dv if t1 is None else t1
            en = f":enable='between(t,{t0:.3f},{hi - 0.001:.3f})'"
        fc += f"[{last}][{k + 1}:v]overlay={ox}:{oy}{en}[o{j}];"
        last = f"o{j}"
    pi = len(ins) + 1
    fc += f"[{pi}:v]setpts=PTS-STARTPTS+{P0:.3f}/TB[pr];[{last}][pr]overlay={pxy[0]}:{pxy[1]}:eof_action=pass[v];"
    mi = pi + 1

    def ms(t_: float) -> int:
        return max(0, round(t_ * 1000))
    gg = B.game_gain(v)
    mg = B.music_gain(v["track"], v["mus_db"])
    fc += (f"[0:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{Dv:.3f},asetpts=PTS-STARTPTS,"
           f"volume={gg}dB,alimiter=limit=0.9:attack=5:release=60,asplit[gn][gk];"
           f"[{mi}:a]aresample=48000,volume={mg}dB,{MUS_EQ},"
           f"atrim=0:{Dv:.3f},afade=t=in:d=0.25,afade=t=out:st={Dv - 0.6:.3f}:d=0.6[mu];[gk]anullsink;"
           f"[{mi + 1}:a]atrim=0:0.9,adelay={ms(P0 - 0.22)}|{ms(P0 - 0.22)},volume=0.42[wh];"
           f"[{mi + 2}:a]atrim=0:0.5,adelay={ms(P0)}|{ms(P0)},volume=0.55[pp];")
    mix = ["[gn]", "[mu]", "[wh]", "[pp]"]
    for j, e in enumerate(v.get("meme") or []):
        p, st, _ = SFX[e["n"]]
        fo = max(0.05, e["ln"] - 0.22)
        fc += (f"[{mi + 3 + j}:a]atrim={st:.3f}:{st + e['ln']:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
               f"aformat=channel_layouts=stereo,afade=t=out:st={fo:.3f}:d=0.2,volume={e['g']}dB,"
               f"adelay={ms(e['t'])}|{ms(e['t'])}[mm{j}];")
        mix.append(f"[mm{j}]")
    fc += (f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.89,"
           f"aresample=48000[a]")
    fcf = work / "fc.txt"
    fcf.write_text(fc, encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{Dv + 0.4:.3f}",
           *G.gpu_input(B.SRC[v["src"]], crop=(x, y, cw, ch), resize=(WS, WS))]
    for p in ins:
        cmd += ["-i", str(p)]
    cmd += ["-framerate", str(fps), "-i", str(pdir / "p_%03d.png"),
            "-ss", f"{v['m_ss']:.2f}", "-t", f"{Dv + 1:.2f}", "-i", str(B.MUSIC / v["track"]),
            "-i", str(B.WHOOSH[v["wi"]]), "-i", str(B.POP[v["wi"]])]
    for e in v.get("meme") or []:
        cmd += ["-i", str(SFX[e["n"]][0])]
    cmd += ["-filter_complex_script", str(fcf), "-map", "[v]", "-map", "[a]", "-t", f"{Dv:.4f}", "-r", str(fps),
            *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError("ffmpeg: " + r.stderr[-600:])


# эквалайзер музыки: место голосам (300 Гц–4 кГц) вырезано, низ и верх целые — музыка слышна и не мешает словам
MUS_EQ = ("equalizer=f=280:t=o:w=1.0:g=-2.5,equalizer=f=700:t=o:w=1.2:g=-6,equalizer=f=1700:t=o:w=1.4:g=-10,"
          "equalizer=f=3500:t=o:w=1.0:g=-6,bass=g=2.5:f=100,treble=g=2.5:f=8500")
MUS_DB = float(os.environ.get("MR_MUS_DB", "-18.5"))   # громкость музыки до эквалайзера (голоса −17 дБ RMS)

_make_orig = B.make_video


def make_video(row: dict, proj: str, att: int, crop=None) -> dict:
    v = _make_orig(row, proj, att, crop)
    rng = random.Random(row["seed"] * 37 + att)
    v["sub_y"] = rng.randrange(1290, 1322, 2)
    v["promo"][2] = rng.choice([640, 670, 700])          # плашка — по верху окна, не на герое (1647 R2)
    v["meme"] = plan_meme(B.MOMENTS[row["mid"]], v)
    v["mus_db"] = round(MUS_DB + rng.uniform(-1.0, 1.0), 2)
    return v


def out_path(proj: str, plat: str, n: int) -> Path:
    return ROOT / "output" / f"{proj}_matreshka_{CODE}_{plat}_150" / f"matreshka_{plat.lower()}_{n + 1:04d}_{proj}.mp4"


# ---------------- субтитры v2: слова demucs + whisper по слову (output/_work/1738/v2/asr_v2.py) ----------------
WV2 = json.loads((V2 / "words_v2.json").read_text(encoding="utf-8")) if (V2 / "words_v2.json").exists() else {}
FIX_V2 = {                                           # ошибки распознавания (имена, слова) — по цитатам клиента
    "g_stolen": [(r"запрыгался", "допрыгался"), (r"ваааа", "вааа!")],
    "f6_habib": [(r"нургмаймедов", "нурмагомедов"), (r"нурмагомедов", "нурмагомедов")],
    "g_zakryli": [(r"свагобой", "свэг бой"), (r"брата!", "братан!")],
    "g_posidet": [(r"свэкбой", "свэг бой"), (r"посетить", "посидеть"), (r"дождевой чест", "тут живой человек")],
    "g_ogurcy": [(r"бирзовой", "грузовой")],
    "f3_alisher": [(r"алиссор", "алишер")],
    "f4_4500": [(r"\bв охуели", "вы о***ли"), (r"\bты сняли", "сняли")],
}
DROP_V2 = {"g_zakryli": [(3369.4, 3373.0)], "g_ogurcy": [(1977.5, 1990.0)]}   # мусор распознавания
MANUAL_V2 = {"f1_maski"}                             # крики драки whisper не разобрал — текст клиента, время — по голосу
_VE: dict = {}


def vocal_env(mid: str):
    """Энергия голоса (demucs) по 10 мс и её «пол» — для привязки субтитров к началу/концу речи."""
    if mid not in _VE:
        f = V2 / "vocals" / f"{mid}.npy"
        if not f.exists():
            _VE[mid] = None
        else:
            a = np.load(f)
            fr = a[: len(a) // 160 * 160].reshape(-1, 160)
            env = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
            _VE[mid] = (env, float(np.percentile(env, 20)) + 12.0, B.MOMENTS[mid]["a"] - 1.0)
    return _VE[mid]


def snap_speech(mid: str, t0: float, t1: float) -> tuple[float, float]:
    """Начало — первый звук голоса в ±0.25 с от слова, конец — последний звук в −0.25…+0.3 с."""
    ve = vocal_env(mid)
    if ve is None:
        return t0, t1
    env, thr, a0 = ve
    i0, i1 = int((t0 - a0 - 0.25) * 100), int((t0 - a0 + 0.25) * 100)
    on = [i for i in range(max(0, i0), min(len(env), i1)) if env[i] > thr]
    s = a0 + on[0] / 100 if on else t0
    j0, j1 = int((t1 - a0 - 0.25) * 100), int((t1 - a0 + 0.3) * 100)
    off = [i for i in range(max(0, j0), min(len(env), j1)) if env[i] > thr]
    e = a0 + (off[-1] + 1) / 100 if off else t1
    return s, max(e, s + 0.2)


def refine(mid: str, ws: list) -> list:
    """whisper растягивает слово на соседнюю паузу («ни» 56.8–60.4 с, сказано в ~60.1): длинное слово сжимается к
    звучащему куску голоса — к концу, если следующее слово идёт вплотную, иначе к началу."""
    ve = vocal_env(mid)
    if ve is None:
        return ws
    env, thr, a0 = ve
    out = []
    for k, w in enumerate(ws):
        t0, t1 = w[0], w[1]
        exp = 0.075 * len(w[2]) + 0.15
        if t1 - t0 > 2 * exp + 0.3:
            i0, i1 = max(0, int((t0 - a0) * 100)), min(len(env), int((t1 - a0) * 100))
            vo = [i for i in range(i0, i1) if env[i] > thr]
            if vo:
                runs, st = [], vo[0]
                for p_, q_ in zip(vo, vo[1:] + [None]):
                    if q_ is None or q_ - p_ > 15:
                        runs.append((st, p_ + 1))
                        st = q_
                nxt = ws[k + 1][0] if k + 1 < len(ws) else None
                if nxt is not None and nxt - t1 < 0.15:
                    r0, r1 = runs[-1]
                    t0, t1 = a0 + r0 / 100, t1
                else:
                    r0, r1 = runs[0]
                    t0, t1 = t0, a0 + r1 / 100
                if t1 - t0 > 2 * exp + 0.3:
                    t0 = max(t0, t1 - (2 * exp + 0.3))
        out.append([round(t0, 3), round(max(t1, t0 + 0.08), 3), w[2]])
    return out


def words_v2(m: dict) -> list:
    mid = m["id"]
    ws = refine(mid, [list(w) for w in WV2.get(mid, [])])
    for d0, d1 in DROP_V2.get(mid, []):
        ws = [w for w in ws if not (d0 <= w[0] < d1)]
    if mid in MANUAL_V2 and m.get("lines"):              # текст клиента, время — по совпавшим словам распознавания
        return align_manual(m["lines"], ws)
    return ws


def _nw(s: str) -> str:
    return re.sub(r"[^\wё]", "", s.lower().replace("ё", "е"))


def align_manual(lines: list, ws: list) -> list:
    """Слова клиента по порядку сопоставляются со словами распознавания (совпадение/вхождение/похожесть ≥ 0.6,
    не дальше 1.5 с от строки); несовпавшие — между соседними якорями по доле знаков."""
    import difflib
    man = []
    for a_, b_, txt in lines:
        for w in txt.split():
            man.append([None, None, w, a_, b_])
    j = 0
    for x in man:
        best = None
        for k in range(j, len(ws)):
            if ws[k][0] > x[4] + 1.5:
                break
            if ws[k][0] < x[3] - 1.5:
                continue
            u, v = _nw(x[2]), _nw(ws[k][2])
            r = 1.0 if u and (u == v or (len(u) > 2 and (u in v or v in u))) else difflib.SequenceMatcher(None, u, v).ratio()
            if r >= 0.6 and (best is None or r > best[0]):
                best = (r, k)
                if r == 1.0:
                    break
        if best:
            k = best[1]
            x[0], x[1] = ws[k][0], ws[k][1]
            j = k + 1
    # несовпавшие — интерполяция внутри своей строки между якорями (или по границам строки)
    i = 0
    while i < len(man):
        if man[i][0] is not None:
            i += 1
            continue
        k = i
        while k < len(man) and man[k][0] is None and man[k][3] == man[i][3]:
            k += 1
        lo = man[i - 1][1] if i > 0 and man[i - 1][1] is not None and man[i - 1][3] == man[i][3] else man[i][3]
        hi = man[k][0] if k < len(man) and man[k][0] is not None and man[k][3] == man[i][3] else man[i][4]
        hi = max(hi, lo + 0.25 * (k - i))
        tot = sum(len(man[q][2]) + 1 for q in range(i, k))
        x0 = lo
        for q in range(i, k):
            d = (hi - lo) * (len(man[q][2]) + 1) / tot
            man[q][0], man[q][1] = x0, x0 + d * 0.92
            x0 += d
        i = k
    return [[x[0], x[1], x[2]] for x in man]


def subs_v2(m: dict, S: float, Dv: float) -> list[tuple[float, float, str]]:
    """Куски по 1–4 слова (≤ 26 знаков, пауза > 0.3 с или конец фразы — новый кусок); показ строго с началом голоса
    и до его конца (+0.15 с), не раньше слова и не дольше следующего куска."""
    ws = [w for w in words_v2(m) if S - 0.05 <= w[0] < S + Dv - 0.2 and w[0] <= m["k1"] + 0.05]
    chunks, cur = [], []
    for w in ws:
        if cur and (w[0] - cur[-1][1] > 0.3 or len(cur) >= 4 or len(" ".join(x[2] for x in cur + [w])) > 26
                    or cur[-1][2][-1:] in ".?!…"):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    fx = list(m.get("fix") or []) + FIX_V2.get(m["id"], [])
    items = []
    for c in chunks:
        txt = B.clean_sub(" ".join(x[2] for x in c), fx)
        if txt and re.search(r"\w", txt):
            s, e = snap_speech(m["id"], c[0][0], c[-1][1])
            items.append([max(0.0, s - S), e - S, txt])
    for k in range(1, len(items)):                      # начало не раньше конца слов прошлого куска
        items[k][0] = max(items[k][0], min(items[k - 1][1], items[k][0] + 0.15))
    out = []
    for k, (a, e, txt) in enumerate(items):
        nb = items[k + 1][0] if k + 1 < len(items) else Dv
        b = min(max(e + 0.15, a + 0.45), nb - 0.03, Dv)  # не дольше голоса и строго до следующего куска
        if b - a > 0.15:
            out.append((round(a, 3), round(b, 3), txt))
    return out


_speech_orig = B.speech


def speech(m: dict) -> list[tuple[float, float]]:
    """Речь момента — по новым словам (точные паузы для окна, мем-звуков и промо)."""
    if m["id"] not in WV2:
        return _speech_orig(m)
    if "_sp2" in m:
        return m["_sp2"]
    out: list = []
    for w in sorted(words_v2(m)):
        s, e = snap_speech(m["id"], w[0], w[1])
        if out and s - out[-1][1] < 0.3:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    m["_sp2"] = out
    return out


_ps_orig = B.phrase_starts


def phrase_starts(m: dict) -> list[float]:
    if m["id"] not in WV2:
        return _ps_orig(m)
    ws = sorted(words_v2(m))
    return [w[0] for k, w in enumerate(ws) if k == 0 or w[0] - ws[k - 1][1] >= 0.4 or ws[k - 1][2][-1:] in ".?!…"]


def choose_window(m: dict, proj: str, rng: random.Random) -> tuple[float, float, float]:
    """Ролик = начало фразы … законченная ударная фраза (k1 + 0.15–0.45 с, не позже b); длина 10.6–16.5 с;
    промо в середине и до удара, не на нём."""
    lo_d, hi_d = m.get("dur") or B.PROJ[proj]["dur"]
    fps = B.out_fps(m["src"])
    if m.get("button"):                                  # 1739: конец — в тишине голоса после удара + место на мем
        qs, room = quiet_after(m)
        E = qs + min(room - 0.05, BUTTON_MAX)
    else:
        E = min(m["k1"] + rng.uniform(0.15, 0.45), m["b"])
    sts = [s for s in phrase_starts(m) if m["a"] <= s <= m.get("s0", m["k0"]) + 0.35]
    ok = [s for s in sts if lo_d <= E - (s - 0.3) <= hi_d]
    if ok:                                           # самое раннее начало, что влезает: завязка целиком
        s0 = min(ok)
    elif sts:
        s0 = min(sts, key=lambda s: abs((E - s) - (lo_d + hi_d) / 2))
    else:
        s0 = E - lo_d
    S = s0 - rng.uniform(0.15, 0.4)
    if m.get("button"):                                  # старт — только в тишине голоса (не на чужом слове)
        S = quiet_before(m, s0, S)
    Dv = round((E - S) * fps) / fps
    kk = m["k0"] - S
    P0 = rng.uniform(0.35, 0.55) * Dv
    if P0 + B.PROMO_LEN > kk - 0.3:
        P0 = max(0.25 * Dv, kk - 0.3 - B.PROMO_LEN)
    return B.snap(S, m["src"]), Dv, round(P0 * fps) / fps


BUTTON_MAX = 2.45                                     # самый длинный мем «кнопкой» (тромбон 2.4 с)


def _voiced(m: dict):
    ve = vocal_env(m["id"])
    if ve is None:
        return None
    env, thr, a0 = ve
    # голос — громче «фона» стема (в demucs-голосах слышны чужие игроки и игра на +8…+13 дБ над полом):
    # порог от громкой речи момента (90-й перцентиль − 18 дБ), но не ниже прежнего
    lvl = max(thr, float(np.percentile(env, 90)) - 18.0)
    return env > lvl, a0


def quiet_after(m: dict) -> tuple[float, float]:
    """Первая тишина голоса ≥ 0.25 с после ударной фразы (k1) и её длина до следующего голоса (≤ 2.6 с)."""
    vv = _voiced(m)
    if vv is None:
        return m["k1"] + 0.05, 0.9
    v_, a0 = vv
    i = max(0, int((m["k1"] - 0.1 - a0) * 100))
    i_end = min(len(v_) - 20, i + 250)                   # тишину ищем до 2.5 с после удара
    while i < i_end and v_[i:i + 20].any():
        i += 1
    j = i
    while j < min(len(v_), i + 260) and not v_[j:j + 8].all():
        j += 1
    return a0 + i / 100, (j - i) / 100


def quiet_before(m: dict, s0: float, S: float) -> float:
    """Старт ролика: если на S ещё звучит чужая реплика — сдвинуть к началу тишины перед фразой (или к самой фразе)."""
    vv = _voiced(m)
    if vv is None:
        return S
    v_, a0 = vv
    i = int((S - a0) * 100)
    if i < 0 or not v_[max(0, i - 5):i + 5].any():
        return S
    k = int((s0 - a0) * 100) - 3
    while k > i and not v_[k]:
        k -= 1
    return a0 + (k + 2) / 100


def pick_window(m: dict, proj: str, seed: int, tries: int = 12):
    S, Dv, P0 = choose_window(m, proj, random.Random(seed * 7 + 1009))
    return S, Dv, P0, {"lead": 0, "gap": 0, "tail": 0, "ov": 0}


B.subs_for, B.speech, B.phrase_starts = subs_v2, speech, phrase_starts
B.choose_window, B.pick_window = choose_window, pick_window


def game_gain(v: dict) -> float:
    """Громкость по ГОЛОСАМ (demucs-стем момента), а не по всему звуку: голос −15 дБ RMS в каждом ролике."""
    mid = v["mid"]
    f = V2 / "vocals" / f"{mid}.npy"
    if not f.exists():
        return _gg_orig(v)
    a = np.load(f)
    a0 = B.MOMENTS[mid]["a"] - 1.0 if mid not in ENDS_A0 else ENDS_A0[mid]
    s = int(max(0.0, v["S"] - a0) * 16000)
    e = int(max(0.0, v["S"] + v["N"] / v["fps"] - a0) * 16000)
    x = a[s:e]
    fr = x[: len(x) // 160 * 160].reshape(-1, 160)
    if len(fr) == 0:
        return _gg_orig(v)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
    loud = fr[db > db.max() - 20]
    voc = float(20 * np.log10(np.sqrt((loud ** 2).mean()) + 1e-9))
    return round(min(18.0, max(-10.0, -15.0 - voc)), 2)


_gg_orig = B.game_gain
ENDS_A0: dict = {}                                   # начало окна распознавания (a−1 на момент запуска asr_v2)
B.game_gain = game_gain

def _dc_run(path: Path, g: Path, r: Path, h: Path) -> None:
    """Проверка готового ролика — распаковка ПРОЦЕССОРОМ (23.11: видеодекодер 99 %, процессор 48 % — узкое место)."""
    sc = f"crop=iw:{B.SY1 - B.SY0}:0:{B.SY0}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]{sc},scale={B.GW_}:{B.GH_}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]{sc},scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)


if os.environ.get("MR_CHECK_GPU") != "1":
    B._dc_run = _dc_run

_sub_orig = B.sub_img


def sub_img(txt: str, cy: int, px: int):
    """Одно длинное слово («присаживаемся,») — уменьшить кегль, чтобы влезло в 740 px (иначе перенос падал)."""
    if " " not in txt.strip():
        f = B.font(px)
        while px > 50 and f.getlength(txt) + 2 * max(4, round(px * 0.1)) > 735:
            px -= 2
            f = B.font(px)
    return _sub_orig(txt, cy, px)


B.sub_img = sub_img

def pick_crop(m: dict, proj: str, rng: random.Random, prefer=None, thr: int = 44, maxf: int = 0):
    """Как в v1, но если идеального окна нет — берём окно с НАИМЕНЬШИМ прогнозом совпадений (v1 брал первое —
    23.11: ~60 % таких роликов банк отклонял после полной сборки)."""
    torch, _ = B._torch()
    used = [tuple(c) for c in B.used_crops(proj).get(m["id"], set())]
    with B._PF_LOCK:
        busy = list(B._PENDING.get(m["id"], set()))
    taken = used + busy
    cands = [crop_cand(m, rng) for _ in range(400)]
    best = None
    with torch.no_grad():
        tb = [B._bits(m, c) for c in taken]
        if tb:
            B_ = torch.cat([b[0] for b in tb])
            BM_ = torch.cat([b[1] for b in tb])
        fr_, k_ = B._frames_cached(m)
        for c in cands:
            ha, hm = pred_bits(fr_, k_, tuple(c))
            score = 0
            if tb:
                T = len(ha)
                d = torch.minimum((256 - ha @ B_.T) / 2, (256 - ha @ BM_.T) / 2)
                near = (d <= thr).reshape(T, len(tb), T)
                score = max(int(near.any(2).sum(0).max()), int(near.any(0).sum(1).max()))
            if best is None or score < best[0]:
                best = (score, c)
            if score <= maxf:
                break
    with B._PF_LOCK:
        B._PENDING.setdefault(m["id"], set()).add(best[1])
    return list(best[1])


B.pick_crop = pick_crop

_bad_orig = B.bad_check


def bad_check(R: np.ndarray, exp: np.ndarray) -> list:
    """Пустые/чёрные кадры и повторы — только по окну игры (чёрный фон не считается «чёрным кадром»)."""
    r0, r1 = round(WY / H * R.shape[1]), round((WY + WS) / H * R.shape[1])
    return _bad_orig(np.ascontiguousarray(R[:, r0:r1]), exp)


B.crop_cand, B.pred_bits, B._ref_run, B.shade_field = crop_cand, pred_bits, _ref_run, shade_field
B.bad_check = bad_check
B.layers, B.render, B.make_video, B.out_path = layers, render, make_video, out_path


def variants() -> None:
    """Кандидаты кропа 1:1 по моменту (по 40) — ёмкость для плана партии; финальный выбор — pick_crop + банк."""
    vp = V2 / "variants.json"
    if vp.exists():
        return
    V2.mkdir(parents=True, exist_ok=True)
    out = {}
    for mid, m in B.MOMENTS.items():
        if m["proj"] != "1738":
            continue
        rng = random.Random(hash(mid) & 0xFFFF)
        out[mid] = [list(crop_cand(m, rng)) for _ in range(40)]
    vp.write_text(json.dumps(out), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    B.load_moments()
    for mid, w in KEEP.items():
        B.MOMENTS[mid]["w"] = w
        k1, b = ENDS[mid]
        mm = B.MOMENTS[mid]
        mm["k1"], mm["b"] = k1, b
        if mid == "f6_habib":                            # завязка — «так, я прям как Хабиб…», без долгой возни до
            mm["k0"] = 151.9
        lo, hi = mm.get("dur") or B.PROJ["1738"]["dur"]
        mm["dur"] = (min(lo, 10.6), max(hi, 16.5))
    variants()
    if a.test:
        B.test(["1738"], a.test, a.only)
        return 0
    if a.batch:
        B.batch("1738", a.jobs, a.reverse)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
