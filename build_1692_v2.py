#!/usr/bin/env python3
"""1692 OneState Корея v2 (23.11, юзер: «шаблоны просто ужасные — 0 гармонии и эстетики, и моменты пересмотреть по
новым правилам, что делали с матрёшками»).

Поверх build_1692_ko_stream.py (исходники, кадры 1/7.5, признаки, мемы, банк отпечатков, партия на двух машинах —
оттуда), меняется:
  • ШАБЛОНЫ — три, в одной гамме с плашкой STATEDQVH (почти чёрный с зелёным отливом, золото #C9A454, срезанные углы
    как у плашки), всё по одной сетке, без пустых полос посреди кадра:
      T1 «сплит»  — вебка во всю ширину сверху (1080×680–760), золотой шов, плашка 800 по центру шва, геймплей во всю
                    ширину до низа кадра;
      T2 «окно»   — плашка-шапка 800 (y 214–450), окно геймплея 1:1 во всю ширину (или карточка 960 со срезанными углами
                    для ролика ТЗ со вшитыми субтитрами), вебка — карточка 3:2 в верхнем углу окна;
      T3 «шапка»  — строка: вебка-карточка 400×266 + плашка 474 справа, ниже золотой шов и геймплей 1080×1400;
    лицо стримера видно с первого кадра и весь ролик; текст плашки и субтитры исходника — в безопасной рамке.
  • МОМЕНТЫ — новый банк output/_work/1692/v2/moments_v2.json (по войсу whisper по словам + глазами): только
    взаимодействие — другой игрок/полиция/банда что-то делает или говорит герою, живая реакция стримера; кусок
    начинается с начала фразы и заканчивается через 0,15–1,1 с после законченной ударной фразы (мысль не обрывается);
    чаще один цельный момент на ролик (две склеенные сцены слабее), если два — сильнейший первым; мем 1 с — сразу после
    ударной фразы (в паузе, не поверх голоса), не в последнюю секунду.

  python build_1692_v2.py --moments                    # банк моментов v2 (из asr + ручного списка)
  python build_1692_v2.py --test 6 --sec 15            # → output/_work/1692/v2/test (+ QA-лист)
  python build_1692_v2.py --capacity 600 --sec 15
  python build_1692_v2.py --both --tt 500 --yt 500 --jobs 6 --avoid s15 s21
  python farm_jobs.py run --hosts ttshop --copies 2 build_1692_v2.py --both --tt 500 --yt 500 --jobs 1 --avoid s15 s21
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GPU_STAGGER", "1")
V2 = ROOT / "output" / "_work" / "1692" / "v2"
os.environ["K1692_MOMENTS"] = str(V2 / "moments_v2.json")
import build_1692_ko_stream as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SW, SH = B.W, B.H, B.FPS, B.SW, B.SH
ID = B.ID
CODE = "STATEDQVH"
BGC = (10, 14, 12)
BG_HEX = "0x0A0E0C"
GOLD = (201, 164, 84)
B.MOMENTS = V2 / "moments_v2.json"
TAIL = (0.15, 1.1)                                         # (старое) конец ролика после ударной фразы, с
TPL_RAW = os.environ.get("K1692_TPL", "T4,T4,T5,T6").split(",")   # шаблоны записи стрима (T4 одобрен — вдвое чаще)
LONG = ROOT / "downloads" / "night_1122" / "1692_more" / "baedon_long_ND6wB6Xo5X4"   # полная запись стрима (2,5 ч)
NEW_SEGS_JSON = V2 / "new_segs.json"                         # новые куски записи v2: имя → [начало, длина] (с)
NEW_SEGS = json.loads(NEW_SEGS_JSON.read_text(encoding="utf-8")) if NEW_SEGS_JSON.exists() else {}
D_MORE = ROOT / "downloads" / "night_1122" / "1692_more"
# длинные записи: файл(ы), где вебка/«QR» (для разметки геймплея: у 박성주 — миникарта), окно игры по y, лицо
LONGS = {
    "F": dict(video=str(LONG) + ".video.mp4", audio=str(LONG) + ".audio.webm", streamer="baedon",
              cfg=dict(cam=(1490, 800, 420, 280), cam_face=(1705, 915), qr=(0, 0, 240, 240), x1_max=1540,
                       y0_min=0, y1_max=1080, face_box=(1480, 760, 440, 320))),
    # 박성주 SOOP: сверху чёрная полоса с чужим кодом (y < 108), игра y 108–972, вебка внизу справа поверх игры
    "P1": dict(video=str(D_MORE / "parksungju_soop_202044025_raw.mp4"), audio=None, streamer="parksungju",
               cfg=dict(cam=(1330, 760, 590, 320), cam_face=(1500, 880), qr=(30, 120, 310, 320), x1_max=1320,
                        y0_min=110, y1_max=970, face_box=(1240, 700, 640, 380), face_up=0.3)),
    "P2": dict(video=str(D_MORE / "parksungju_soop_204789815_raw.mp4"), audio=None, streamer="parksungju",
               cfg=dict(cam=(1330, 760, 590, 320), cam_face=(1600, 880), qr=(30, 120, 310, 320), x1_max=1320,
                        y0_min=110, y1_max=970, face_box=(1240, 700, 640, 380), face_up=0.3)),
}


def seg_long(k: str) -> str:
    v = NEW_SEGS[k]
    return v[2] if len(v) > 2 else "F"


for _k in NEW_SEGS:                                          # вебка в углу, без вшитых субтитров
    _lp = LONGS[seg_long(_k)]
    B.SOURCES[_k] = dict(file=f"{_k}.mp4", face_c=(960, 500), face_w=1020, y1_min=820, subs=False, sub_rows=(850, 1010),
                         streamer=_lp["streamer"], **_lp["cfg"])


def seg_table() -> dict:
    """Все куски длинных записей: имя → (запись, начало в записи, длина)."""
    t = {k: ("F", float(v[0]), float(v[1])) for k, v in B.RAW_SEGS.items()}
    t.update({k: (seg_long(k), float(v[0]), float(v[1])) for k, v in NEW_SEGS.items()})
    return t


def prep_new() -> None:
    """Заготовки новых кусков записи (AV1 60 к/с → h264 30 к/с GOP 15 без B, звук отдельно) + кадры 1/7.5 + признаки."""
    for name, v in NEW_SEGS.items():
        t0, dur = v[0], v[1]
        lp = LONGS[seg_long(name)]
        dst = B.PROXY / f"{name}.mp4"
        if not dst.exists():
            tmp = dst.with_name(dst.name + ".tmp.mp4")
            ain = ["-ss", f"{t0}", "-t", f"{dur}", "-i", lp["audio"]] if lp["audio"] else []
            amap = ["-map", "0:v", "-map", "1:a"] if lp["audio"] else ["-map", "0:v", "-map", "0:a"]
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t0}", "-t", f"{dur}", "-hwaccel", "cuda",
                                "-i", lp["video"], *ain,
                                *amap, "-vf", "fps=30", "-c:v", "h264_nvenc", "-preset", "p4", "-rc",
                                "vbr", "-cq", "20", "-g", "15", "-bf", "0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                                "-ac", "2", "-map_metadata", "-1", str(tmp)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(r.stderr[-500:])
            os.replace(tmp, dst)
            print(f"  заготовка {name}: {t0}+{dur} с", flush=True)
        B.fs_build(name)
        B.features(name)
        if seg_long(name).startswith("P"):                   # у 박성주 нет «QR»/вставок: всё — геймплей (меню — глазами)
            cf = B.WORK / f"classes_{name}.json"
            if not cf.exists():
                cf.write_text(json.dumps([[0, len(B.fs(name)), 0, 0, 0, 0]]), encoding="utf-8")
        B.build_classes(name)


# ---------------- выбор кусков ----------------
def quiet_lead(src: str, t: float, mx: float = 1.5) -> float:
    """Сколько секунд перед t нет речи (громкость ниже порога речи источника) — столько можно взять «вступления»."""
    e = envelope(src)
    thr = _THR.setdefault(src, float(np.percentile(e, 55)))
    i = int(t * 100)
    k = 0
    while k < mx * 100 and i - k - 1 >= 0 and e[i - k - 1] < thr:
        k += 1
    return k / 100


_THR: dict = {}


def piece_opts(m: dict, dur: float) -> list[tuple[float, float, float]]:
    """(начало a, конец a+dur, ударная p): начало — начало фразы или раньше него на тихий кусок (≤ 1.5 с без речи);
    конец — от конца ударной фразы p до p+1.3 с, но не дальше начала следующей фразы и границы момента."""
    out = []
    sts = m["starts"]
    for p in m["ends"]:
        nxt = min([x for x in sts if x > p + 0.05] + [m["e"]])
        e_lo, e_hi = p + 0.05, min(p + 1.3, nxt - 0.05, m["e"])
        if e_hi < e_lo:
            continue
        for st in sts:
            lead = quiet_lead(m["src"], st)
            lo, hi = max(st - lead, e_lo - dur), min(st, e_hi - dur)
            if lo <= hi and lo >= m["s"] - 1.5:
                a = round((lo + hi) / 2 if hi - lo < 0.2 else hi - 0.1, 3)
                out.append((a, round(a + dur, 3), p))
    return out


_OPT: dict = {}


def opts_cached(m: dict, dur: float) -> list:
    k = (m["id"], round(dur, 3))
    if k not in _OPT:
        _OPT[k] = piece_opts(m, dur)
    return _OPT[k]


def wt(m: dict, use: dict) -> float:
    return m["score"] ** 2 / (1.0 + use.get(m["id"], 0) / 8.0)


ONLY = set(filter(None, os.environ.get("K1692_ONLY", "").split(",")))   # тест: только эти моменты


def pick_pieces2(rng: random.Random, nf: int, src: str, use: dict) -> list[dict] | None:
    ms = [m for m in B.moments() if m["src"] == src and (not ONLY or m["id"] in ONLY)]
    if not ms:
        return None
    dur = nf / FPS
    pcs = None
    for _ in range(30):
        if rng.random() < 0.7:                              # один цельный момент
            cand = [(m, o) for m in ms for o in opts_cached(m, dur)]
            if not cand:
                continue
            ws = [wt(m, use) / len(opts_cached(m, dur)) for m, _o in cand]
            m, (a, end, p) = rng.choices(cand, ws)[0]
            pcs = [dict(mid=m["id"], a=round(a, 3), b=round(end, 3), p=p)]
            break
        # два: зацепка (сильнейший, 3–8 с до конца ударной фразы) + цельный второй
        hooks = [(m, a, p) for m in ms if m["score"] >= 4 for a in m["starts"] for p in m["ends"] if 3.0 <= p - a <= 8.0]
        if not hooks:
            continue
        m1, a1, p1 = rng.choices(hooks, [wt(h[0], use) for h in hooks])[0]
        b1 = p1 + rng.uniform(0.25, 0.6)
        rest = dur - (b1 - a1)
        cand = [(m, o) for m in ms if m["id"] != m1["id"] and m["score"] <= m1["score"] for o in opts_cached(m, rest)]
        if not cand:
            continue
        m2, (a2, end2, p2) = rng.choices(cand, [wt(m, use) / len(opts_cached(m, rest)) for m, _o in cand])[0]
        pcs = [dict(mid=m1["id"], a=round(a1, 3), b=round(b1, 3), p=p1), dict(mid=m2["id"], a=round(a2, 3),
                                                                             b=round(end2, 3), p=p2)]
        break
    if not pcs:
        return None
    out, f = [], 0
    for i, p in enumerate(pcs):
        k0 = max(0, round((p["a"] - 0.08) * FPS))
        n = (nf - f) if i == len(pcs) - 1 else round((p["b"] - p["a"] + 0.08) * FPS)
        out.append(dict(p, k0=k0, n=int(n)))
        f += n
    if any(p["n"] < 60 for p in out) or f != nf:
        return None
    n_src = len(B.fs(src))
    cl = B.cls(src)
    for p in out:
        if p["k0"] + p["n"] + 4 >= n_src or (cl[p["k0"]:p["k0"] + p["n"]] == 2).sum() > 8:
            return None
    return out


# ---------------- шаблоны ----------------
PH800 = B.plate_h(800)


def cam_box2(src: str, kind: int, face_k: int, cw_s: float, aspect: float, fyf: float,
             face: list | None = None, fz: float = 1.9) -> tuple[int, int, int, int]:
    """Окно вебки в исходнике с аспектом окна в ролике; лицо — на доле fyf высоты сверху. kind 1 — лицо из вставки
    «лицо на весь экран» (ролик ТЗ), выше вшитых субтитров."""
    c = B.src_cfg(src)
    if kind == 1:
        fx, fy, fh = B.face_of(src, face_k)
        w = min(1500.0, max(520.0, fh * 2.6))
        h = w / aspect
        lim = c["sub_rows"][0] - 14
        if h > lim:
            h = lim
            w = h * aspect
        cx, cy, ymax = fx, fy + fh * 0.05, lim - h
    elif face:                                              # лицо момента (Хаар по 10 кадрам): высота окна = fz × лицо
        fx, fy, fh = face
        fy -= c.get("face_up", 0.0) * fh                    # у 박성주 Хаар даёт центр ниже глаз — поднимаем
        h = min(SH * 0.5, fh * fz)
        w = h * aspect
        cx, cy, ymax = fx, fy + (0.5 - fyf) * h, SH - h
    else:
        fx, fy = c["cam_face"]
        w = cw_s
        h = w / aspect
        cx, cy, ymax = fx, fy + (0.5 - fyf) * h, SH - h
    w, h = G._even(w), G._even(h)
    x0 = G._even(min(SW - w, max(0, cx - w / 2)))
    y0 = G._even(min(ymax, max(0, cy - h / 2)))
    return x0, y0, w, h


def cam_segments2(src: str, pcs: list[dict], L: dict) -> list[list]:
    cl = B.cls(src)
    aspect = L["camw"] / L["camh"]
    mm = {m["id"]: m for m in B.moments()}
    segs = []
    for j, p in enumerate(pcs):
        cur = None
        face = mm[p["mid"]].get("face")
        inserts = src == "baedon1"                          # вставки «лицо на весь экран» есть только в ролике ТЗ
        for i in range(p["n"]):
            kind = 1 if (inserts and cl[p["k0"] + i] == 1) else 0
            box = cam_box2(src, kind, p["k0"] + i, L["cws"], aspect, L["fyf"], face, L.get("fz", 1.9))
            if cur and cur[3] == box:
                cur[2] = i + 1
            else:
                cur = [j, i, i + 1, box]
                segs.append(cur)
    changed = True                                          # короткие (< 8 кадров) вставки — к соседу
    while changed:
        changed = False
        for q in range(len(segs)):
            j, a, b, _box = segs[q]
            if b - a < 8 and len(segs) > 1:
                nb = q - 1 if q > 0 and segs[q - 1][0] == j else (q + 1 if q + 1 < len(segs) and segs[q + 1][0] == j else None)
                if nb is None:
                    continue
                segs[nb] = [j, min(a, segs[nb][1]), max(b, segs[nb][2]), segs[nb][3]]
                del segs[q]
                changed = True
                break
    return segs


def band_win(rng: random.Random, src: str, pcs: list[dict], aspect: float, ch_lo: float, ch_hi: float) -> dict | None:
    """Окно геймплея в исходнике (ширина/высота = aspect): без QR и без вебки исходника; со вшитыми субтитрами — они
    целиком внутри окна."""
    c = B.src_cfg(src)
    subs = c.get("subs", True)
    hw = max(B.sub_need(src, p["k0"], p["k0"] + p["n"]) for p in pcs) if subs else 0.0
    qx1, qy1 = c["qr"][2], c["qr"][3]
    for _ in range(60):
        ch = rng.uniform(ch_lo, min(ch_hi, SH))
        cw = ch * aspect
        if cw > SW:
            continue
        ch, cw = G._even(ch), G._even(cw)
        gy0, gy1 = c.get("y0_min", 0), c.get("y1_max", SH)
        if ch > gy1 - gy0:
            continue
        if subs:
            y_lo, y_hi = max(0.0, c["sub_rows"][1] + 12 - ch), min(SH - ch, c["sub_rows"][0] - 12)
        else:
            y_lo, y_hi = float(gy0), gy1 - ch
        if y_lo > y_hi:
            continue
        y0 = rng.uniform(y_lo, y_hi)
        x1max = c["x1_max"] if y0 + ch > c["cam"][1] + 30 else SW
        x_lo, x_hi = 0.0, x1max - cw
        if y0 < qy1:
            x_lo = max(x_lo, qx1)
        if subs:
            x_lo, x_hi = max(x_lo, 960 + hw + 16 - cw), min(x_hi, 960 - hw - 16)
        if x_lo > x_hi:
            continue
        x0 = rng.uniform(x_lo, x_hi)
        return dict(x0=G._even(x0), y0=G._even(y0), cw=cw, ch=ch, hw=round(hw))
    return None


def layout2(rng: random.Random, src: str, pcs: list[dict], tpl: str) -> dict | None:
    c = B.src_cfg(src)
    subs = c.get("subs", True)
    for _ in range(40):
        if tpl == "T1":
            camh = rng.choice([680, 720, 760])
            L = dict(tpl="T1", camw=W, camh=camh, xc=0, yc=0, cws=rng.uniform(380, 425), fyf=rng.uniform(0.5, 0.58),
                     xb=0, yb=camh, bw=W, bh=H - camh, pw=800, xp=140, yp=camh - PH800 // 2)
        elif tpl == "T2":
            yp = G._even(rng.uniform(214, 236))
            inset = subs
            bw = 960 if inset else W
            xb = (W - bw) // 2
            yb = yp + PH800 + (30 if inset else 26)
            camw = rng.choice([360, 390])
            camh = G._even(camw / 1.5)
            side = rng.choice(["l", "r"])
            m_ = 22
            xc = xb + m_ if side == "l" else xb + bw - m_ - camw
            L = dict(tpl="T2", inset=inset, camw=camw, camh=camh, xc=xc, yc=yb + m_, cws=rng.uniform(250, 330),
                     fyf=rng.uniform(0.42, 0.5), xb=xb, yb=yb, bw=bw, bh=bw, pw=800, xp=140, yp=yp, side=side)
        elif tpl == "T4":                                   # шапка-плашка + геймплей до низа + вебка-карточка в углу
            yb = rng.choice([440, 448])
            camw = rng.choice([390, 420, 450])
            camh = G._even(camw / 1.5)
            side = rng.choice(["l", "r"])
            xc = 24 if side == "l" else W - 24 - camw
            L = dict(tpl="T4", camw=camw, camh=camh, xc=xc, yc=yb + 24, cws=rng.uniform(250, 330),
                     fyf=rng.uniform(0.44, 0.5), fz=rng.uniform(1.75, 2.05), xb=0, yb=yb, bw=W, bh=H - yb, pw=800, xp=140, yp=yb - 22 - PH800,
                     side=side)
        elif tpl == "T5":                                   # как T4, вебка-карточка в НИЖНЕМ левом углу (над подписью)
            yb = rng.choice([440, 448])
            camw = rng.choice([390, 420, 450])
            camh = G._even(camw / 1.5)
            yc = G._even(rng.uniform(1480, 1500) - camh)
            L = dict(tpl="T5", camw=camw, camh=camh, xc=24, yc=yc, cws=rng.uniform(250, 330),
                     fyf=rng.uniform(0.44, 0.5), fz=rng.uniform(1.75, 2.05), xb=0, yb=yb, bw=W, bh=H - yb, pw=800, xp=140,
                     yp=yb - 22 - PH800, side="bl")
        elif tpl == "T6":                                   # симметричная шапка: вебка + плашка в одну строку (x 140–940)
            camw = rng.choice([360, 372])
            camh = G._even(camw / 1.5)
            pw = 940 - (140 + camw + 24)
            ph = B.plate_h(pw)
            yc = 214
            L = dict(tpl="T6", camw=camw, camh=camh, xc=140, yc=yc, cws=rng.uniform(250, 330), fyf=rng.uniform(0.44, 0.5),
                     fz=rng.uniform(1.75, 2.05), xb=0, yb=G._even(yc + camh + 26) // 8 * 8, pw=pw,
                     xp=140 + camw + 24, yp=yc + (camh - ph) // 2)
            L["bw"], L["bh"] = W, H - L["yb"]
        else:
            pw = 474
            L = dict(tpl="T3", camw=400, camh=266, xc=40, yc=214, cws=rng.uniform(280, 360), fyf=rng.uniform(0.42, 0.5),
                     xb=0, yb=520, bw=W, bh=1400, pw=pw, xp=466, yp=214 + (266 - B.plate_h(pw)) // 2)
        L["ph"] = B.plate_h(L["pw"])
        L["fam"] = tpl + ("i" if L.get("inset") else "")
        aspect = L["bw"] / L["bh"]
        lo = 1000 if (tpl == "T2" and L.get("inset")) else (960 if tpl in ("T4", "T5", "T6") else 860)
        gh = c.get("y1_max", SH) - c.get("y0_min", 0)            # у 박성주 игра 860 px по высоте
        bw_ = band_win(rng, src, pcs, aspect, min(lo, gh * 0.9), min(1080, gh))
        if not bw_:
            continue
        L.update(bw_)
        if check_box(W, H, (L["xp"], L["yp"], L["xp"] + L["pw"], L["yp"] + L["ph"])):
            continue
        if subs:                                            # вшитые субтитры — в безопасной рамке
            s = L["bh"] / L["ch"]
            sy0 = L["yb"] + (c["sub_rows"][0] - L["y0"]) * s
            sy1 = L["yb"] + (c["sub_rows"][1] - L["y0"]) * s
            sx0 = L["xb"] + (960 - L["hw"] - L["x0"]) * s
            sx1 = L["xb"] + (960 + L["hw"] - L["x0"]) * s
            if check_box(W, H, (int(sx0), int(sy0), int(sx1), int(sy1))):
                continue
            L["subs_out"] = (int(sy0), int(sy1))
        return L
    return None


# ---------------- слои: декор (плашка + золото + углы), маска вебки ----------------
def chamfer(size: tuple[int, int], c: int) -> list[tuple[float, float]]:
    w, h = size
    return [(c, 0), (w - c, 0), (w, c), (w, h - c), (w - c, h), (c, h), (0, h - c), (0, c)]


def decor_key(L: dict) -> str:
    keys = ("tpl", "inset", "camw", "camh", "xc", "yc", "xb", "yb", "bw", "bh", "pw", "xp", "yp")
    return hashlib.md5(json.dumps([L.get(k) for k in keys]).encode()).hexdigest()[:14]


def decor_img(L: dict) -> Image.Image:
    """Всё неподвижное поверх видео одним слоем: плашка, золотые швы/рамки, углы карточек цветом фона."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bgc = BGC + (255,)

    def card_frame(x, y, w, h, c, width=4, outer=True):
        if outer:                                           # углы вне среза — цветом фона (карточка лежит на фоне)
            for tri in ([(x - 1, y - 1), (x + c, y - 1), (x - 1, y + c)], [(x + w + 1, y - 1), (x + w - c, y - 1), (x + w + 1, y + c)],
                        [(x - 1, y + h + 1), (x + c, y + h + 1), (x - 1, y + h - c)],
                        [(x + w + 1, y + h + 1), (x + w - c, y + h + 1), (x + w + 1, y + h - c)]):
                d.polygon(tri, fill=bgc)
        pts = [(x + px, y + py) for px, py in chamfer((w, h), c)]
        d.line(pts + [pts[0]], fill=GOLD + (255,), width=width, joint="curve")
    t = L["tpl"]
    if t == "T1":
        d.rectangle((0, L["camh"] - 3, W, L["camh"] + 2), fill=GOLD + (255,))
    elif t == "T2":
        if L.get("inset"):
            card_frame(L["xb"], L["yb"], L["bw"], L["bh"], 26, 4, True)
        else:
            d.rectangle((0, L["yb"] - 4, W, L["yb"] - 1), fill=GOLD + (255,))
            d.rectangle((0, L["yb"] + L["bh"], W, L["yb"] + L["bh"] + 3), fill=GOLD + (255,))
        card_frame(L["xc"], L["yc"], L["camw"], L["camh"], 18, 4, False)
    elif t in ("T4", "T5"):
        d.rectangle((0, L["yb"] - 4, W, L["yb"] - 1), fill=GOLD + (255,))
        card_frame(L["xc"], L["yc"], L["camw"], L["camh"], 18, 4, False)
    elif t == "T6":
        card_frame(L["xc"], L["yc"], L["camw"], L["camh"], 18, 4, True)
        d.rectangle((0, L["yb"] - 4, W, L["yb"] - 1), fill=GOLD + (255,))
    else:
        card_frame(L["xc"], L["yc"], L["camw"], L["camh"], 18, 4, True)
        d.rectangle((0, L["yb"] - 4, W, L["yb"] - 1), fill=GOLD + (255,))
    pl = Image.open(B.plate_png(L["pw"])).convert("RGBA")
    im.alpha_composite(pl, (L["xp"], L["yp"]))
    return im


def decor_png(L: dict) -> Path:
    d = B.layer_dir()
    out = d / f"v2dec_{decor_key(L)}.png"
    if not out.exists():
        tmp = out.with_name(out.name + f".{os.getpid()}.png")
        decor_img(L).save(tmp, compress_level=2)
        try:
            os.replace(tmp, out)
        except OSError:
            tmp.unlink(missing_ok=True)
    return out


def cam_mask_png(w: int, h: int, c: int = 18) -> Path:
    d = B.layer_dir()
    out = d / f"v2mask_{w}x{h}_{c}.png"
    if not out.exists():
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).polygon(chamfer((w - 1, h - 1), c), fill=255)
        tmp = out.with_name(out.name + f".{os.getpid()}.png")
        m.save(tmp)
        try:
            os.replace(tmp, out)
        except OSError:
            tmp.unlink(missing_ok=True)
    return out


_DG: dict = {}


def decor_gray4(L: dict) -> tuple[np.ndarray, np.ndarray]:
    k = decor_key(L)
    if k not in _DG:
        a = np.asarray(decor_img(L).resize((W // 4, H // 4), Image.Resampling.BOX), np.float32)
        lum = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
        _DG[k] = (lum, a[..., 3] / 255.0)
    return _DG[k]


_DA8: dict = {}


def decor_alpha8(L: dict) -> np.ndarray:
    k = decor_key(L)
    if k not in _DA8:
        a = np.asarray(decor_img(L).getchannel("A").resize((W // 8, H // 8), Image.Resampling.BOX), np.float32) / 255.0
        _DA8[k] = a
    return _DA8[k]


# ---------------- план ----------------
def meme_zone(L: dict) -> tuple[int, int, int, int]:
    """Место стикера мема: внутри полосы геймплея, не на вебке/плашке/вшитых субтитрах, выше подписи площадки."""
    x0, x1 = L["xb"] + 24, L["xb"] + L["bw"] - 24
    y0, y1 = L["yb"] + 24, min(L["yb"] + L["bh"] - 24, 1500)
    if L["tpl"] == "T1":
        y0 = max(y0, L["yp"] + L["ph"] + 24)
    if L["tpl"] in ("T2", "T4"):
        y0 = max(y0, L["yc"] + L["camh"] + 28)
    if L["tpl"] == "T5":
        y1 = min(y1, L["yc"] - 24)
    if "subs_out" in L:
        y1 = min(y1, L["subs_out"][0] - 12)
    return x0, y0, x1, y1


def plan2(rng: random.Random, nf: int, src: str, use: dict) -> dict | None:
    pcs = None
    for _ in range(10):
        pcs = pick_pieces2(rng, nf, src, use)
        if pcs:
            break
    if not pcs:
        return None
    subs = B.src_cfg(src).get("subs", True)
    tpl = "T2" if subs else rng.choice(TPL_RAW)
    L = layout2(rng, src, pcs, tpl)
    if not L:
        return None
    mm = {m["id"]: m for m in B.moments()}
    f, cands = 0, []                                        # мем — сразу после ударной фразы, целиком внутри ролика
    for p in pcs:
        m = mm[p["mid"]]
        for hot in m.get("hot", []):
            ff = f + round((hot - p["a"] + 0.08) * FPS) + 2
            if 24 <= ff <= nf - B.MEME_N - 2 and ff < f + p["n"] - 6:
                cands.append((ff, m.get("meme") or "laughing_meme"))
        f += p["n"]
    if not cands:                                           # удар в конце — мем после другой законченной фразы (пауза)
        f = 0
        for p in pcs:
            m = mm[p["mid"]]
            for pz in m.get("pauses", []):
                ff = f + round((pz - p["a"] + 0.08) * FPS) + 2
                if 24 <= ff <= nf - B.MEME_N - 2 and ff < f + p["n"] - 6:
                    cands.append((ff, m.get("meme") or "laughing_meme"))
            f += p["n"]
    if not cands:
        return None
    mf, cat = rng.choice(cands)
    clip = rng.choice(B.meme_clips(cat) or B.meme_clips("laughing_meme"))
    zx0, zy0, zx1, zy1 = meme_zone(L)
    side = rng.choice([360, 400, 440])
    mw, mh = B.meme_size(side, clip)
    while (mh > (zy1 - zy0) * 1.05 or mw > zx1 - zx0) and side > 260:
        side -= 40
        mw, mh = B.meme_size(side, clip)
    my = G._even(rng.uniform(zy0 - mh * 0.06, max(zy0 - mh * 0.06, zy1 - mh * 0.94)))
    mx = G._even(rng.uniform(zx0, max(zx0, zx1 - mw)))
    pp = dict(src=src, nf=nf, pcs=pcs, L=L, meme=dict(clip=str(clip.relative_to(ROOT)), side=side, f=mf, x=mx, y=my,
                                                     w=mw, h=mh, boom=str(rng.choice(B.BOOMS).relative_to(ROOT))))
    pp["cam"] = cam_segments2(src, pcs, L)
    pp["_zone"] = (zx0, zy0, zx1, zy1)
    return pp


def finalize_meme2(pp: dict) -> None:
    me = pp["meme"]
    _d, w, h = B.meme_frames(ROOT / me["clip"], me["side"])
    zx0, zy0, zx1, zy1 = pp.pop("_zone")
    cx, cy = me["x"] + me["w"] / 2, me["y"] + me["h"] / 2
    y = min(max(cy - h / 2, zy0 - h * 0.06), max(zy0 - h * 0.06, zy1 - h * 0.94))
    x = min(max(cx - w / 2, zx0 - w * 0.05), max(zx0 - w * 0.05, zx1 - w * 0.95))
    me.update(w=w, h=h, x=G._even(max(0, min(W - w, x))), y=G._even(max(0, min(H - h, y))))


# ---------------- прогноз отпечатков (план, видеокарта) ----------------
def predict2(pps: list[dict], dev: str):
    import torch
    import torch.nn.functional as F
    from torchvision.ops import roi_align
    out = []
    q = 4
    cw4, ch4 = W // q, H // q
    bgl = BGC[0] * 0.299 + BGC[1] * 0.587 + BGC[2] * 0.114
    for pp in pps:
        src, L = pp["src"], pp["L"]
        a = B.fs(src)
        fl, ks, cb = [], [], []
        f = 0
        for j, p in enumerate(pp["pcs"]):
            for i in range(p["n"]):
                if (f + i) % B.PRED_STEP == 0:
                    fl.append(f + i)
                    ks.append(p["k0"] + i)
                    cb.append(next(s_[3] for s_ in pp["cam"] if s_[0] == j and s_[1] <= i < s_[2]))
            f += p["n"]
        ks = np.asarray(ks)
        x = torch.from_numpy(np.ascontiguousarray(a[ks])).to(dev).float()[:, None]
        n = len(ks)
        ar = torch.arange(n, device=dev, dtype=torch.float32)[:, None]
        FSS = B.FSS
        bb = torch.tensor([[L["x0"] / FSS, L["y0"] / FSS, (L["x0"] + L["cw"]) / FSS, (L["y0"] + L["ch"]) / FSS]],
                          device=dev).repeat(n, 1)
        band = roi_align(x, torch.cat([ar, bb], 1), (L["bh"] // q, L["bw"] // q), 1.0, 2, True)[:, 0]
        cbt = torch.tensor([[bx / FSS, by / FSS, (bx + bw) / FSS, (by + bh_) / FSS] for bx, by, bw, bh_ in cb],
                           device=dev, dtype=torch.float32)
        cam = roi_align(x, torch.cat([ar, cbt], 1), (L["camh"] // q, L["camw"] // q), 1.0, 2, True)[:, 0]
        can = torch.full((n, ch4, cw4), bgl, device=dev)
        yb, xb = L["yb"] // q, L["xb"] // q
        hb, wb = band.shape[1:]
        hb2, wb2 = min(hb, ch4 - yb), min(wb, cw4 - xb)
        can[:, yb:yb + hb2, xb:xb + wb2] = band[:, :hb2, :wb2]
        yc, xc = L["yc"] // q, L["xc"] // q
        hh, ww = cam.shape[1:]
        can[:, yc:yc + hh, xc:xc + ww] = cam[:, :ch4 - yc, :cw4 - xc]
        lum, al = decor_gray4(L)
        lum_t = torch.from_numpy(lum).to(dev)[None]
        al_t = torch.from_numpy(al.astype(np.float32)).to(dev)[None]
        can = can * (1 - al_t) + lum_t * al_t
        st = can[:, B.STRIP[0] // q:B.STRIP[1] // q][:, None]
        g = F.adaptive_avg_pool2d(st, (16, 17))[:, 0]
        hd = (g[:, :, 1:] > g[:, :, :-1]).reshape(n, -1)
        gm = torch.flip(g, (2,))
        hm = (gm[:, :, 1:] > gm[:, :, :-1]).reshape(n, -1)
        out.append(torch.cat([hd, hm], 1).half() * 2 - 1)
        del x, band, cam, can
    return out


# ---------------- сборка ----------------
def render2(pp: dict, dest: Path, keep: Path) -> None:
    """Куски: h264_cuvid с вырезом общей рамки (кадры в память) → split: геймплей crop/scale и вебка по отрезкам →
    concat → фон (цвет) + геймплей + вебка (маска срезанных углов) + декор + мем обычным overlay → NVENC."""
    keep.mkdir(parents=True, exist_ok=True)
    B.build_audio(pp, keep / "a.wav")
    L, src = pp["L"], pp["src"]
    proxy = B.PROXY / B.SOURCES[src]["file"]
    nf = pp["nf"]
    pcs = pp["pcs"]
    dec = decor_png(L)
    md, _mw, _mh = B.meme_frames(ROOT / pp["meme"]["clip"], pp["meme"]["side"])
    mask = cam_mask_png(L["camw"], L["camh"]) if L["tpl"] != "T1" else None
    import contextlib as _cl
    es = _cl.ExitStack()
    gpu_dec = es.enter_context(B.dec_slot(len(pcs), wait=False)) if os.environ.get("K1692_CPU_DEC") != "1" else False
    ins, fc = [], []
    for j, p in enumerate(pcs):
        ss = max(0.0, (p["k0"] - 0.5) / FPS)
        segs = [s for s in pp["cam"] if s[0] == j]
        ux0 = min([L["x0"]] + [b_[0] for *_r, b_ in segs]) // 2 * 2
        uy0 = min([L["y0"]] + [b_[1] for *_r, b_ in segs]) // 2 * 2
        ux1 = min(SW, max([L["x0"] + L["cw"]] + [b_[0] + b_[2] for *_r, b_ in segs]) + 1) // 2 * 2
        uy1 = min(SH, max([L["y0"] + L["ch"]] + [b_[1] + b_[3] for *_r, b_ in segs]) + 1) // 2 * 2
        if gpu_dec:
            gi = G.gpu_input(proxy, crop=(ux0, uy0, ux1 - ux0, uy1 - uy0))
            gi[2:2] = ["-surfaces", "8"]
            ins += ["-ss", f"{ss:.4f}", "-t", f"{p['n'] / FPS + 0.6:.4f}", *gi]
            pre = ""
        else:
            ins += ["-threads", "3", "-ss", f"{ss:.4f}", "-t", f"{p['n'] / FPS + 0.6:.4f}", "-i", str(proxy)]
            pre = f"crop={ux1 - ux0}:{uy1 - uy0}:{ux0}:{uy0},"
        fc.append(f"[{j}:v]{pre}setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=4,trim=end_frame={p['n']},"
                  f"setpts=PTS-STARTPTS,split={1 + len(segs)}[pb{j}]" + "".join(f"[pc{j}_{q}]" for q in range(len(segs))))
        fc.append(f"[pb{j}]crop={L['cw']}:{L['ch']}:{L['x0'] - ux0}:{L['y0'] - uy0},scale={L['bw']}:{L['bh']}:"
                  f"flags=bicubic,format=yuv420p,setsar=1[b{j}]")
        for q, (_j, a, b, (bx, by, bw, bh_)) in enumerate(segs):
            fc.append(f"[pc{j}_{q}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,crop={bw}:{bh_}:{bx - ux0}:"
                      f"{by - uy0},scale={L['camw']}:{L['camh']}:flags=bicubic,format=yuv420p,setsar=1[c{j}_{q}]")
    allc = [f"[c{j}_{q}]" for j in range(len(pcs)) for q in range(len([s for s in pp["cam"] if s[0] == j]))]
    fc.append("".join(f"[b{j}]" for j in range(len(pcs))) + f"concat=n={len(pcs)}:v=1:a=0,setpts=N/{FPS}/TB[band]")
    fc.append("".join(allc) + f"concat=n={len(allc)}:v=1:a=0,setpts=N/{FPS}/TB[cam]")
    k = len(pcs)
    i_dec, i_meme, i_aud, i_bg = k, k + 1, k + 2, k + 3
    ins += ["-i", str(dec), "-framerate", str(FPS), "-i", str(md / "m_%03d.png"), "-i", str(keep / "a.wav"),
            "-f", "lavfi", "-i", f"color=c={BG_HEX}:s={W}x{H}:r={FPS}:d={nf / FPS + 0.2:.3f}"]
    if mask:
        ins += ["-i", str(mask)]
    me = pp["meme"]
    fc.append(f"[{i_bg}:v]format=yuv420p[bg]")
    fc.append(f"[bg][band]overlay={L['xb']}:{L['yb']}:shortest=1[v0]")
    if mask:
        fc.append(f"[{k + 4}:v]format=gray,loop=loop={nf - 1}:size=1:start=0,setpts=N/{FPS}/TB[mk]")
        fc.append("[cam]format=yuva420p[ca];[ca][mk]alphamerge[cm]")
        fc.append(f"[v0][cm]overlay={L['xc']}:{L['yc']}[v1]")
    else:
        fc.append(f"[v0][cam]overlay={L['xc']}:{L['yc']}[v1]")
    fc.append(f"[{i_dec}:v]format=yuva420p,loop=loop={nf - 1}:size=1:start=0,setpts=N/{FPS}/TB[dc]")
    fc.append("[v1][dc]overlay=0:0[v2]")
    fc.append(f"[{i_meme}:v]format=rgba,setpts=PTS-STARTPTS+{me['f']}/{FPS}/TB[mm]")
    fc.append(f"[v2][mm]overlay={me['x']}:{me['y']}:eof_action=pass,format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", f"{i_aud}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    tw = time.time()
    with es, gpu_slot():
        tf = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        B.TIMES.update(wait=round(tf - tw, 1), ff=round(time.time() - tf, 1), gpu_dec=bool(gpu_dec))
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])


# ---------------- проверка: одна распаковка готового ----------------
def decode_checks2(path: Path, pp: dict, keep: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    L = pp["L"]
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    q = 4
    bw8, bh8 = L["bw"] // 8, L["bh"] // 8
    s0, s1 = B.STRIP[0] // q, B.STRIP[1] // q
    from core.gpu_slots import gpu_slot
    graph = (f"split=3[a][b][c];[a]crop={L['bw'] // q}:{L['bh'] // q}:{L['xb'] // q}:{L['yb'] // q},"
             f"scale={bw8}:{bh8}:flags=area,format=gray[g];"
             f"[b]scale=54:96,format=rgb24[r];[c]crop={W // q}:{s1 - s0}:0:{s0},scale=17:16:flags=area,format=gray[h]")
    outs = ["-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r), "-map", "[h]", "-f",
            "rawvideo", str(h)]
    with B.dec_slot(wait=False) as dec_ok, gpu_slot(wait=False) as hw_ok:
        hw_ok = hw_ok and dec_ok
        if hw_ok:
            rr = subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path, resize=(W // q, H // q)),
                                 "-filter_complex", "[0:v]" + graph, *outs], capture_output=True, text=True, timeout=300)
    if not hw_ok:
        rr = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-i", str(path), "-filter_complex",
                             f"[0:v]scale={W // q}:{H // q}:flags=area," + graph, *outs], capture_output=True, text=True,
                            timeout=300)
    if rr.returncode:
        raise RuntimeError("проверка: " + rr.stderr[-400:])
    return (np.fromfile(g, np.uint8).reshape(-1, bh8, bw8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def expected_band2(pp: dict) -> tuple[np.ndarray, np.ndarray]:
    """Эталон полосы геймплея (1/8) для КАЖДОГО кадра плана ±3 кадра исходника; маска: декор (плашка, золото, углы),
    окошко вебки, мем."""
    L, src = pp["L"], pp["src"]
    a = B.fs(src)
    FSS = B.FSS
    w8, h8 = L["bw"] // 8, L["bh"] // 8
    box = (L["x0"] / FSS, L["y0"] / FSS, (L["x0"] + L["cw"]) / FSS, (L["y0"] + L["ch"]) / FSS)
    cache: dict = {}

    def one(k: int) -> np.ndarray:
        if k not in cache:
            k2 = min(max(k, 0), len(a) - 1)
            cache[k] = np.asarray(Image.fromarray(np.asarray(a[k2])).resize((w8, h8), Image.Resampling.BILINEAR, box=box),
                                  np.float32)
        return cache[k]
    nf = pp["nf"]
    exp = np.zeros((nf, 7, h8, w8), np.float32)
    f = 0
    for p in pp["pcs"]:
        for i in range(p["n"]):
            for d in range(-3, 4):
                exp[f + i, d + 3] = one(p["k0"] + i + d)
        f += p["n"]
    da = decor_alpha8(L)[L["yb"] // 8:L["yb"] // 8 + h8, L["xb"] // 8:L["xb"] // 8 + w8]
    m0 = np.ones((h8, w8), np.float32)
    m0[:da.shape[0], :da.shape[1]][da > 0.02] = 0
    m0[:1] = 0
    m0[-1:] = 0
    m0[:, :1] = 0
    m0[:, -1:] = 0
    if L["tpl"] in ("T2", "T4", "T5"):                      # окошко вебки поверх геймплея
        r0, r1 = (L["yc"] - 6 - L["yb"]) // 8 - 1, (L["yc"] + L["camh"] + 6 - L["yb"]) // 8 + 1
        c0, c1 = (L["xc"] - 6 - L["xb"]) // 8 - 1, (L["xc"] + L["camw"] + 6 - L["xb"]) // 8 + 1
        m0[max(0, r0):max(0, r1), max(0, c0):max(0, c1)] = 0
    mask = np.repeat(m0[None], nf, 0)
    me = pp["meme"]
    r0, r1 = (me["y"] - L["yb"]) // 8 - 1, (me["y"] + me["h"] - L["yb"]) // 8 + 1
    c0, c1 = (me["x"] - L["xb"]) // 8 - 1, (me["x"] + me["w"] - L["xb"]) // 8 + 1
    mask[me["f"]:me["f"] + B.MEME_N + 1, max(0, r0):max(0, r1), max(0, c0):max(0, c1)] = 0
    return exp, mask


def work2(key: str, pp: dict, keep: str) -> dict:
    """Ролик в отдельном процессе: сборка → одна распаковка → bad_frames + покадровая сверка → отпечатки."""
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        if "_zone" in pp:
            finalize_meme2(pp)
        render2(pp, tmp, keep)
        t1 = time.time()
        G_, R_, H_ = decode_checks2(tmp, pp, keep)
        fr, exp = B.frame_check(pp, G_)
        bad = B.real_bad(G.bad_frames_arr(R_), R_, exp) if len(R_) == pp["nf"] else ["кадров", len(R_)]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]} (всего {len(fr)})", tmp=str(tmp),
                        t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(B.hash01(H_), axis=1), t=time.time() - t0,
                    t_render=t1 - t0, plan=pp, times=dict(B.TIMES))
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-500:]}", tmp=str(tmp),
                    t=time.time() - t0)


def src_weights2() -> dict:
    w: dict = {}
    for m in B.moments():
        if not ONLY or m["id"] in ONLY:
            w[m["src"]] = w.get(m["src"], 0.0) + (m["e"] - m["s"]) * m["score"]
    return w


B.src_weights = src_weights2
# подмена в модуле прошлой версии (партия, план, проверки берут функции оттуда по имени)
B.plan = plan2
B.predict = predict2
B.render = render2
B.decode_checks = decode_checks2
B.expected_band = expected_band2
B.finalize_meme = finalize_meme2
B.work = work2


# ---------------- банк моментов v2 ----------------
ASRD = V2 / "asr"


def words(src: str) -> list:
    return json.loads((ASRD / f"{src}.json").read_text(encoding="utf-8"))


_ENV: dict = {}


def envelope(src: str) -> np.ndarray:
    """Громкость войса по 10 мс (кэш v2/env_<src>.npy) — подтянуть границы фраз whisper (шаг ~1 с) к паузам."""
    if src not in _ENV:
        cf = V2 / f"env_{src}.npy"
        if not cf.exists():
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(B.PROXY / B.SOURCES[src]["file"]), "-vn", "-ac", "1",
                                  "-ar", "8000", "-f", "f32le", "-"], capture_output=True).stdout
            a = np.frombuffer(raw, np.float32)
            r = np.sqrt((a[: len(a) // 80 * 80].reshape(-1, 80) ** 2).mean(1) + 1e-9)
            np.save(cf, np.convolve(r, np.ones(5) / 5, "same").astype(np.float32))
        _ENV[src] = np.load(cf)
    return _ENV[src]


def snap(src: str, t: float, lo: float, hi: float) -> float:
    """Самое тихое место (10 мс) в [t+lo, t+hi]."""
    e = envelope(src)
    i0, i1 = max(0, int((t + lo) * 100)), min(len(e) - 1, int((t + hi) * 100))
    if i1 <= i0:
        return t
    return round((i0 + int(np.argmin(e[i0:i1 + 1]))) / 100, 2)


def phrase_starts(src: str, a: float, b: float) -> list[float]:
    """Начала фраз whisper в [a, b), подтянутые к паузе перед словом."""
    out = []
    for s0, _s1, _t in words(src):
        if a - 0.3 <= s0 < b:
            t = snap(src, s0, -0.6, 0.25)
            if a - 0.05 <= t < b and (not out or t - out[-1] >= 0.8):
                out.append(t)
    return out


def pauses_of(src: str, a: float, b: float) -> list[float]:
    """Концы законченных фраз в [a, b], после которых пауза ≥ 0.35 с — запасное место мема."""
    ws = words(src)
    out = []
    for i, (_s0, s1, _t) in enumerate(ws):
        nxt = ws[i + 1][0] if i + 1 < len(ws) else s1 + 2
        if a <= s1 <= b and nxt - s1 >= 0.35:
            out.append(snap(src, s1, -0.25, 0.4))
    return sorted(set(out))


def face_of_moment(src: str, a: float, b: float) -> list | None:
    """Середина и высота лица стримера в углу-вебке (Хаар по 10 кадрам момента, медиана), px исходника."""
    import io
    import cv2
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    x0, y0, fw, fh_ = B.SOURCES[src].get("face_box", (1480, 760, 440, 320))
    pts = []
    for t in np.linspace(a + 0.5, b - 0.5, 10):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(B.PROXY / B.SOURCES[src]["file"]),
                              "-frames:v", "1", "-vf", f"crop={fw}:{fh_}:{x0}:{y0}", "-f", "image2pipe", "-vcodec", "png", "-"],
                             capture_output=True).stdout
        if not raw:
            continue
        g = np.asarray(Image.open(io.BytesIO(raw)).convert("L"))
        r = casc.detectMultiScale(g, 1.1, 5, minSize=(60, 60))
        if len(r):
            x, y, w, h = max(r, key=lambda q: q[2] * q[3])
            pts.append((x0 + x + w / 2, y0 + y + h / 2, h))
    if len(pts) < 3:
        return None
    return [round(float(v), 1) for v in np.median(np.asarray(pts), 0)]


def make_moments2() -> None:
    """moments_v2.json из ручного списка MOMENTS_V2 (output/_work/1692/v2/moments_list.py): начала — паузы войса,
    концы — конец ударных фраз (подтянут к паузе после слова), мем — сразу после них."""
    sys.path.insert(0, str(V2))
    from moments_list import MOMENTS_V2
    out = []
    segs = seg_table()
    for row in MOMENTS_V2:
        mid, src, a, b, punches, score, meme, about = row[:8]
        extra = row[8] if len(row) > 8 else []              # доп. места мема (удар внутри, не конец ролика)
        if src in LONGS:                                    # время длинной записи → кусок, где момент целиком
            hit = [(k, t0) for k, (lg, t0, d) in segs.items() if lg == src and t0 + 1 <= a and b <= t0 + d - 1]
            if not hit:
                print(f"  {mid}: нет куска для {a}–{b} с записи — пропуск", flush=True)
                continue
            src, t0 = hit[0]
            a, b, punches, extra = a - t0, b - t0, [x - t0 for x in punches], [x - t0 for x in extra]
            if not (B.PROXY / f"{src}.mp4").exists():
                print(f"  {mid}: заготовки {src} нет — пропуск", flush=True)
                continue
        st = phrase_starts(src, a, b - 2.5)
        pe = [snap(src, p, -0.25, 0.5) for p in punches]
        hot = sorted(pe + [snap(src, p, -0.25, 0.5) for p in extra])
        out.append(dict(id=mid, src=src, s=float(a), e=float(b), starts=st or [float(a)], ends=pe, score=score,
                        meme=meme, hot=hot, about=about, face=face_of_moment(src, a, b), pauses=pauses_of(src, a, b)))
        print(f"  {mid} {src} {a}–{b} с: начал {len(st)}, ударные {pe} — {about}", flush=True)
    for m in out:                                           # лицо не нашлось — медиана лиц того же стримера
        if not m.get("face"):
            fs_ = [x["face"] for x in out if x.get("face") and B.streamer(x["src"]) == B.streamer(m["src"])]
            m["face"] = [round(float(v), 1) for v in np.median(np.asarray(fs_), 0)] if fs_ else None
    (V2 / "moments_v2.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def slots_of2(sec: int, tt: int, yt: int) -> list:
    out = []
    nf = sec * FPS
    for tag, n in (("tt", tt), ("yt", yt)):
        if not n:
            continue
        d = ROOT / "output" / f"{ID}_ko_stream{sec}_{CODE}_{tag.upper()}_{n}"
        out += [(f"v{sec}_{tag}_{i + 1:04d}", nf, str(d / f"ko_stream{sec}_{tag}_{i + 1:04d}_{ID}.mp4")) for i in range(n)]
    out.sort(key=lambda s: (s[0][-4:], s[0]))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--moments", action="store_true")
    ap.add_argument("--prep", action="store_true", help="новые куски записи (new_segs.json): заготовки + кадры + признаки")
    ap.add_argument("--test", type=int, default=None)
    ap.add_argument("--capacity", type=int, default=None)
    ap.add_argument("--sec", type=int, default=15)
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--both", action="store_true")
    ap.add_argument("--avoid", nargs="*", default=None)
    a = ap.parse_args()
    if a.prep:
        prep_new()
        return 0
    if a.moments:
        make_moments2()
        return 0
    if a.capacity:
        B.capacity(a.capacity, a.sec * FPS)
        return 0
    if a.test is not None:
        out = V2 / "test"
        run = f"vt{a.sec}"
        for d_ in (B.WORK / f"acc_{run}", B.WORK / "plans" / run):
            shutil.rmtree(d_, ignore_errors=True)
        out.mkdir(parents=True, exist_ok=True)
        for f_ in out.glob(f"ko_stream{a.sec}_test_*"):
            f_.unlink()
        slots = [(f"{run}_{k + 1:02d}", a.sec * FPS, str(out / f"ko_stream{a.sec}_test_{k + 1:02d}_{ID}.mp4"))
                 for k in range(a.test)]
        B.batch(slots, a.jobs, run, test=True)
        files = sorted(out.glob(f"ko_stream{a.sec}_test_*.mp4"))
        if files:
            B.qa_sheet(files, V2 / f"test_qa_{a.sec}.jpg")
            print(f"QA-лист: {V2 / f'test_qa_{a.sec}.jpg'}", flush=True)
        return 0
    if a.both:
        slots = slots_of2(15, a.tt, a.yt) + slots_of2(21, a.tt, a.yt)
        n = B.batch(slots, a.jobs, "v1521", avoid=a.avoid)
    else:
        slots = slots_of2(a.sec, a.tt, a.yt)
        n = B.batch(slots, a.jobs, f"v{a.sec}", avoid=a.avoid)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
