#!/usr/bin/env python3
"""
Skinive 2000 — партия (20.11): 4 хита × (250 YouTube + 250 TikTok), одобренные шаблоны из build_skinive2000 (test2/3):
  1635 (×2 ссылки) «подруга и фото»: подруга делает селфи в кафе (IMG_6994) + вырезанная реакция справа снизу | ответ на
       комментарий;
  1454 «POV: родинка странная»: родинка → приложение + вырезанная реакция | ответ на комментарий;
  1463 «врач только в марте»: по шагам (лицо → рука с кружками → приложение) | рука → приложение + вырезанная реакция.
Брюнетку (Face reactions/2) не берём (юзер 20.11). Реакции: девушка с пучком (Face reactions/3), девушка из хита 1463
(skinive3), девушка в кепке (skinive10).

Каждый ролик — новый по смыслу кадра и по пикселям: свой кусок хука и приближение, свои куски реакции (место по лицу,
мимо кнопок TikTok), своя подпись/вопрос, раскладка экранов, волны света, звук. YouTube 7–8 с, TikTok 9–10 с.
Приём: покадровая сверка основы с исходником (build_skinive10.frame_check) + сверка готового с основой (без сдвигов) +
bad_frames + ≤ 2 общих кадров (каждый кадр, весь кадр, dHash ≤ 40, с зеркалом) с любым принятым и с любым из 2763
прошлых skinive (output/_work/skinive2000/old_all.npz). Две машины: заявки, общий банк acc/*.npy под acc/.bank.lock.

  python skinive2000_batch.py --jobs 5            (ПК)
  python farm_jobs.py run --hosts ttshop --copies 1 skinive2000_batch.py --jobs 3 --reverse
  python skinive2000_batch.py --test 6            → output/_work/skinive2000/btest (без приёма в банк)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "skinive2000"
N_EACH = 250
LINKS = [  # (ключ папки, семейство)
    ("1454", "B"), ("1463", "C"), ("1635_v1", "A"), ("1635_v2", "A")]
FACE3 = "copy_C9D09E69-1675-4B0B-86B4-24EF5AAF998F"
SHOCK10 = "copy_77260044-1E87-4860-96A3-E5CA1B202C79"
# куски реакций (вырезаны RVM в output/_work/skinive2000/matte): (имя, от, до)
REACT = {
    "bun": [("fr_IMG_8077", 0.1, 4.3), ("fr_IMG_8079", 0.2, 5.5), ("fr_IMG_8084", 0.2, 5.3), ("fr_IMG_8085", 0.2, 5.4),
            ("fr_IMG_8087", 0.2, 4.8)],
    "f3": [(FACE3, 0.5, 8.0), (FACE3, 11.0, 26.0), (FACE3, 29.5, 36.8)],
    "cap": [(SHOCK10, 0.1, 7.3)],
}
REACT_BY_FAM = {"A": ["cap", "bun", "f3"], "B": ["bun", "f3", "cap"], "C": ["f3", "bun"]}
SPANS_MOLE = [("IMG_6984", 0.8, 10.2), ("IMG_6984", 15.0, 20.0), ("IMG_6985", 0.2, 13.3), ("IMG_6988", 0.2, 4.4),
              ("IMG_6989", 0.2, 14.8), ("IMG_6991", 2.2, 7.4), ("IMG_6992", 1.8, 7.4), ("IMG_6993", 0.9, 8.1)]
SPANS_SELFIE = [("IMG_6994", 0.3, 15.4), ("IMG_6994", 18.2, 23.6), ("IMG_6994", 26.2, 33.6)]
SPANS_ARM = [("IMG_6378", 0.3, 8.9), ("IMG_6381", 0.3, 6.8), ("IMG_6382", 0.3, 11.7)]   # руки с кружками/стрелкой
SPANS_FACE_C = [(FACE3, 0.5, 8.0), (FACE3, 11.0, 26.0), (FACE3, 29.5, 36.8), ("fr_IMG_8077", 0.1, 4.3),
                ("fr_IMG_8079", 0.2, 5.5), ("fr_IMG_8084", 0.2, 5.3), ("fr_IMG_8085", 0.2, 5.4)]

CAP_A = [
    ["meine freundin wollte", "nur ein süßes selfie machen.", "dann hat sie", "auf ihr muttermal gezoomt",
     "und das selfie war erstmal egal 😅"],
    ["wir wollten das beste selfie", "von meiner freundin aussuchen.", "jetzt haben wir 14 screenshots",
     "von ihrem muttermal 😭"],
    ["meine freundin:", "„welches selfie soll ich posten?“", "fünf minuten später", "checken wir ihr muttermal",
     "bei Skinive 💀"],
    ["sie wollte nur ein foto für insta.", "dann hat sie reingezoomt", "und gefragt:", "„war das schon immer so?“ 👀"],
    ["meine freundin beim fotos aussuchen:", "zoomt auf ihr muttermal", "statt auf ihr outfit 😭"],
]
CAP_B = [
    ["POV: du merkst, dass dein muttermal", "irgendwie komisch aussieht,", "lädst es bei Skinive hoch",
     "und siehst DAS 👇"],
    ["POV: dein muttermal sieht heute", "irgendwie anders aus", "und du willst nicht", "bis zum termin warten 👇"],
    ["POV: du siehst dein muttermal", "plötzlich im zoom und denkst", "„war das schon immer so?“ 👀"],
    ["POV: du checkst dein muttermal", "einfach mal kurz mit Skinive", "und siehst DAS 👇"],
]
C1 = [["POV: du merkst, dass dein muttermal", "irgendwie komisch aussieht 👀"],
      ["POV: dein muttermal sieht", "irgendwie anders aus 👀"]]
C1_ARM = [["POV: dein muttermal sieht komisch aus", "und du rufst beim hautarzt an"]]
C2 = [["du rufst beim hautarzt an"]]
C3 = [["nächster termin: MÄRZ 😑"], ["nächster termin: MÄRZ 😑"], ["nächster termin: JUNI 😑"],
      ["nächster termin: in 4 monaten 🙃"], ["wartezeit: 5 monate 😑"]]
C4 = [["du scannst es mit Skinive", "und siehst DAS 👇"]]
REPLY_Q = {"A": ["wie checkt ihr eure muttermale? 👀", "welche app nehmt ihr für muttermale?? 👀",
                 "kann man muttermale selbst checken? 🤔"],
           "B": ["ist das normal?? 😳", "sieht mein muttermal komisch aus?? 😭", "wie erkennt man ein komisches muttermal? 👀"]}
USERS = ["mia.lnx", "jule.hmm", "lena.kx", "sophie.mrz", "emma.lou", "lara.vbs", "nina.ksp", "hanna.rx", "marie.jsl",
         "clara.vn"]
TEMPLATES = {"A": [("cut", 0.8), ("reply", 0.2)], "B": [("cut", 0.7), ("reply", 0.3)],
             "C": [("stages", 0.5), ("cut", 0.5)]}
ACC_MAX, OLD_MAX = 2, 2


def out_path(link: str, plat: str, n: int) -> Path:
    return ROOT / "output" / f"skinive_{link}_{plat}_{N_EACH}" / f"skinive_{link}_{plat.lower()}_{n:03d}.mp4"


def slots() -> list[tuple[str, str, str, int]]:
    out = []
    for n in range(1, N_EACH + 1):                        # вперемешку, чтобы обе машины шли по всем папкам
        for link, fam in LINKS:
            for plat in ("YT", "TT"):
                out.append((f"{link}_{plat}_{n:03d}", link, plat, n))
    return out


# ---------------- план ролика ----------------
def plan(link: str, plat: str, seed: int) -> dict:
    import build_skinive2000 as B
    fam = dict(LINKS)[link]
    rng = random.Random(seed)
    tpl = rng.choices([t for t, _ in TEMPLATES[fam]], weights=[w for _, w in TEMPLATES[fam]])[0]
    yt = plat == "YT"
    p = dict(link=link, plat=plat, fam=fam, tpl=tpl, seed=seed)
    L = rng.uniform(2.3, 2.6) if yt else rng.uniform(2.7, 3.3)

    def span_pick(spans, ln):
        ok = [s for s in spans if s[2] - s[1] >= ln + 0.1]
        nm, a, b = rng.choices(ok, weights=[s[2] - s[1] - ln for s in ok])[0]
        return nm, round(rng.uniform(a, b - ln), 3)

    if fam == "A":
        nm, t = span_pick(SPANS_SELFIE, L)
        zr = (1.32, 1.6) if tpl == "reply" else (1.0, 1.35)
        p["intro"] = dict(src=nm, t=t, len=round(L, 3), z=round(rng.uniform(*zr), 4),
                          fx=round(rng.uniform(0.1, 0.9), 4), fy=round(rng.uniform(0.55, 1.0), 4),
                          mirror=rng.random() < 0.5)
        p["cap"] = rng.randrange(len(CAP_A))
    elif fam == "B":
        nm, t = span_pick(SPANS_MOLE, L)
        p["intro"] = dict(src=nm, t=t, len=round(L, 3), z=round(rng.uniform(1.08, 1.45), 4),
                          fx=round(rng.uniform(0.1, 0.9), 4), fy=round(rng.uniform(0.0, 1.0), 4),
                          mirror=rng.random() < 0.5)
        p["cap"] = rng.randrange(len(CAP_B))
    else:
        p["c3"] = rng.randrange(len(C3))
        if tpl == "stages":
            lf = rng.uniform(1.5, 1.8) if yt else rng.uniform(2.1, 2.5)
            la = rng.uniform(1.4, 1.7) if yt else rng.uniform(2.0, 2.3)
            fn, ft = span_pick(SPANS_FACE_C, lf)
            an, at = span_pick(SPANS_ARM, la)
            p["parts"] = [(fn, ft, round(lf, 3)), (an, at, round(la, 3))]
            p["intro"] = dict(src="J", t=0.0, len=round(lf + la, 3), z=round(rng.uniform(1.1, 1.35), 4),
                              fx=round(rng.uniform(0.2, 0.8), 4), fy=round(rng.uniform(0.2, 0.8), 4), mirror=False)
            p["c1"] = rng.randrange(len(C1))
        else:
            nm, t = span_pick(SPANS_ARM, L)
            p["intro"] = dict(src=nm, t=t, len=round(L, 3), z=round(rng.uniform(1.0, 1.25), 4),
                              fx=round(rng.uniform(0.2, 0.8), 4), fy=round(rng.uniform(0.2, 0.8), 4), mirror=False)
    if tpl == "reply":
        p["user"] = rng.choice(USERS)
        p["q"] = rng.randrange(len(REPLY_Q[fam]))
    if tpl == "cut":
        kind = rng.choice(REACT_BY_FAM[fam])
        segs, tries = [], 0
        while len(segs) < 3 and tries < 30:
            tries += 1
            nm, a, b = rng.choice(REACT[kind])
            ln = rng.uniform(2.6, 3.8)
            if b - a < ln + 0.1:
                ln = b - a - 0.1
            t0 = round(rng.uniform(a, b - ln), 3)
            fx, fy, fh = B.face_box(nm, t0 + min(1.0, ln / 2))
            if not (0.28 <= fx <= 0.72) or fh < 0.08:      # лицо у края кадра / не нашлось — не берём
                continue
            segs.append((nm, t0, round(ln, 3)))
        if not segs:                                       # не нашлось кусков с лицом в середине — проверенные
            segs = {"bun": [("fr_IMG_8077", 0.2, 3.8)], "f3": [(FACE3, 32.0, 3.6)], "cap": [(SHOCK10, 0.3, 3.4)]}[kind]
        p["cut"] = dict(segs=segs, mirror=rng.random() < 0.5, fx=rng.randint(740, 800), fy=rng.randint(1270, 1360),
                        kind=kind)
        p["app_scale"] = round(rng.uniform(0.53, 0.59), 3)
    p["end"] = "gauge" if (fam == "B" and rng.random() < (0.15 if yt else 0.4)) else "erg"
    p["cap_px"] = rng.randint(44, 52)
    p["yt_store"] = round(rng.uniform(0.8, 0.95), 3)
    p["yt_res"] = round(rng.uniform(1.1, 1.3), 3)
    return p


# ---------------- один проход (20.11, юзер: «ускорь до 30–40/мин»): основа + подписи + наклейка + вырез — одна сборка,
# одна распаковка готового на все проверки. Было: основа (сборка) → распаковка → подписи и вырез (вторая сборка) →
# две распаковки сверки → ещё одна для отпечатков; начало читалось с начала записи (до 30 с впустую), «по шагам» —
# ещё и отдельная склейка лицо+рука. SK2000_OLD=1 — прежний путь.
FUSED = os.environ.get("SK2000_OLD", "") != "1"
BAND = {"on": False}                                       # вырез справа снизу: сверка с исходником — полоса x<400, y<1000


def _torch_stub() -> None:
    """Сборщику torch не нужен (банки — в главном процессе), но его тянут импорты (uniq_fast, build_skinive10):
    ~550 МБ памяти на процесс. Ноутбук упирается в память (4 сборки ≈ 13 из 15.6 ГБ) → заглушка вместо torch,
    сборок больше. Включается без NVIDIA или SK2000_NO_TORCH=1; ничего из torch в сборщике не вызывается."""
    import sys as _s
    import types
    if "torch" in _s.modules:
        return
    from core import hw
    if hw.mode() == "nvidia" and os.environ.get("SK2000_NO_TORCH") != "1":
        return

    class _D:
        def __getattr__(self, k):
            if k.startswith("__") and k.endswith("__"):
                raise AttributeError(k)
            return _D()

        def __call__(self, *a, **k):
            return _D()

        def __bool__(self):
            return False

        def __mro_entries__(self, bases):
            return (object,)

    class _M(types.ModuleType):
        def __getattr__(self, k):
            if k.startswith("__") and k.endswith("__"):
                raise AttributeError(k)
            return _D()
    for name in ("torch", "torch.nn", "torch.nn.functional", "torch.cuda", "torchvision", "torchvision.ops",
                 "torchvision.transforms"):
        m = _M(name)
        m.__path__ = []
        _s.modules[name] = m


def _install_fast_paths() -> None:
    """В процессе-сборщике: ffprobe по файлу — один раз; полоса сверки мимо выреза."""
    import functools
    import build_skinive10 as S10
    from core import gpu_ffmpeg as G
    if getattr(G.probe, "_cached", False):
        return
    G.probe = functools.lru_cache(maxsize=256)(G.probe)
    G.probe._cached = True
    orig_gray = S10._gray

    def gray_cuvid(cmd, w, h):
        # исходники сверки — распаковщик видеокарты только при SK2000_CHECK_GPU=1: кадры побитно те же, но распаковщик
        # и так загружен на 99 % (20.11), а процессор — 88 %. setpts=PTS-STARTPTS перед fps НЕ ставить: после -ss
        # первым иногда приходит кадр до метки → ложные «сдвиги −2/−3» в половине роликов (замер 20.11)
        if os.environ.get("SK2000_CHECK_GPU") == "1" and G._hw.nvidia() and "-ss" in cmd and "-c:v" not in cmd:
            i = cmd.index("-i")
            cmd = cmd[:i] + ["-c:v", "h264_cuvid"] + cmd[i:]
        if "-ss" not in cmd and "-vf" in cmd and "-i" in cmd:
            # точная пересверка (fast=False) читала исходник С НАЧАЛА файла (до 30 с) — теперь с секунды до нужного места:
            # -ss до входа + trim от этой точки (выбор кадров по меткам времени тот же). Ложные тревоги быстрой сверки
            # (узкая полоса у выреза, медленный кадр родинки) ~25 % роликов — это была самая дорогая часть проверки
            j = cmd.index("-vf") + 1
            m = re.match(r"trim=start=([\d.]+):", cmd[j])
            if m and float(m.group(1)) > 1.5:
                st = float(m.group(1))
                pre = st - 1.0
                i = cmd.index("-i")
                vf = cmd[j].replace(m.group(0), f"trim=start={st - pre:.4f}:", 1)
                cmd = cmd[:i] + ["-ss", f"{pre:.4f}"] + cmd[i:j] + [vf] + cmd[j + 1:]
        return orig_gray(cmd, w, h)
    S10._gray = gray_cuvid
    orig = S10.rect_of

    def rect_band(p, pp, last):
        r = orig(p, pp, last)
        if r is None or not BAND["on"]:
            return r
        x0, y0, x1, y1 = r
        x1, y1 = min(x1, 400) // 8 * 8, min(y1, 1000) // 8 * 8
        return (x0, y0, x1, y1) if x1 - x0 >= 64 and y1 - y0 >= 64 else None
    S10.rect_of = rect_band


def render_fused(c: dict, parts: list | None, layers: list, cut: dict | None, keep: Path, dest: Path) -> dict:
    import build_skinive2000 as B
    import build_skinive10 as S10
    from core import gpu_ffmpeg as G
    from core.gpu_slots import gpu_slot
    pp = S10.prepare(c, keep)
    pcs = pp["pieces"]
    if parts:                                              # C «по шагам»: лицо и рука — два куска начала, без склейки
        intro = [dict(pcs[0], src=str(B.clip(nm)), t=a, n=round(ln * FPS)) for nm, a, ln in parts]
        pcs = intro + pcs[1:]
        pp["pieces"] = pcs
        pp["n_in"] = sum(q["n"] for q in intro)
    for q in pcs:                    # начало куска — кадр k (как trim=start: первый ≥ t); t = k − ¼ кадра: и -ss сборки,
        k = math.ceil(q["t"] * FPS - 1e-6)                 # и -ss сверки — между кадрами; ½ кадра давало в быстрой сверке
        q["t"] = (k - 0.25) / FPS if k > 0 else 0.0        # ничью округления fps → ложный «сдвиг» и медленная пересверка
    nf = pp["nf"] = sum(q["n"] for q in pcs)
    pp["total"] = total = nf / FPS
    n_in = pp["n_in"]
    inputs, fc = [], []
    share = S10.SHARE_IN if S10.SHAREDEV else []
    for i, q in enumerate(pcs):
        gi = G.gpu_input(Path(q["src"]), crop=q["crop"], resize=q["size"], ss=q["t"] or None)
        gi[-2:-2] = ["-t", f"{(q['n'] * q['rate'] + 8) / FPS:.4f}"]   # распаковка только своего куска
        inputs += share + gi
        head = (f"[{i}:v]setpts=PTS-STARTPTS," + (f"setpts=PTS/{q['rate']}," if q["rate"] != 1 else "")
                + f"fps={FPS},format=yuv420p,")             # метка входа обязательна: по ней hw.py ставит обрезку ноутбука
        if q["mirror"]:
            head += "hflip,"
        if q["pad"]:
            head += f"pad={W}:{H}:{q['pos'][0]}:{q['pos'][1]}:color={q['pad']},"
        fc.append(head + f"setsar=1,tpad=stop_mode=clone:stop={q['n'] + 2},trim=end_frame={q['n']},setpts=PTS-STARTPTS[s{i}]")
    # 20.11: все потоки — на одних часах (кадр N, шаг 1/30): иначе основа и вырез приходили в overlay с разницей в 1 мкс
    # (1/30 с в микросекундах округляется по-разному) и на каждом 3-м кадре выходил прошлый кадр основы — «повтор»
    TBN = f"settb=1/{FPS},setpts=N"
    fc.append("".join(f"[s{i}]" for i in range(len(pcs))) + f"concat=n={len(pcs)}:v=1:a=0,format=yuv420p,{TBN}[b0]")
    idx, cur = len(pcs), "b0"
    i_st = next(i for i, q in enumerate(pcs) if q["kind"] == "store")
    a_ph, n_ph = sum(q["n"] for q in pcs[:i_st + 1]), pcs[i_st + 1]["n"]
    from PIL import Image
    disc = Image.open(keep / "disc.png")
    db = disc.getbbox()
    disc.crop(db).save(keep / "disc_c.png")
    for png, a0, n, (ox, oy) in ((keep / "layer_intro.png", 0, n_in, (0, 0)),
                                 (keep / "layer_main.png", n_in, nf - n_in, (0, 0)),
                                 (keep / "layer_photo.png", a_ph, n_ph, (0, 0)),
                                 (keep / "disc_c.png", nf - FPS, FPS, db[:2])):
        inputs += ["-i", str(png)]
        fc.append(f"[{idx}:v]format=yuva420p,loop=loop={n - 1}:size=1:start=0,settb=1/{FPS},setpts=N+{a0}[l{idx}]")
        fc.append(f"[{cur}][l{idx}]overlay={ox}:{oy}:eof_action=pass:format=yuv420[o{idx}]")
        cur, idx = f"o{idx}", idx + 1
    if cut:                                                # реакция без фона, куски подряд до конца ролика
        segs, have = [], 0.0
        while total + 0.1 - have > 0.05:                  # 20.11: было «have < total+0.1» — остаток ≤ 0.05 с крутил вечно
            for nm, t0, ln in cut["segs"]:
                ln = min(ln, total + 0.1 - have)
                if ln <= 0.05:
                    break
                segs.append((nm, t0, ln))
                have += ln
        boxes = [B.face_box(nm, t0 + min(1.0, ln / 2)) for nm, t0, ln in segs]
        fh_med = sorted(b_[2] for b_ in boxes)[len(boxes) // 2]
        sc = cut.get("s") or min(0.62, max(0.42, 300 / max(1.0, fh_med * H)))
        cw, chh = round(W * sc / 2) * 2, round(H * sc / 2) * 2
        gpu = G._hw.nvidia()
        fgs, als = "", ""
        # 20.11: человек+маска одним уменьшенным файлом (matte_stack.py) — одна распаковка 670×2380 вместо двух 1080×1920
        stack = os.environ.get("SK2000_STACK", "1") == "1" and all((B.MATTE / f"{nm}_stack.mp4").exists() for nm, _, _ in segs)
        for j, (nm, t0, ln) in enumerate(segs):
            if stack:
                src = B.MATTE / f"{nm}_stack.mp4"
                inputs += ["-ss", f"{t0:.3f}", "-t", f"{ln + 0.2:.3f}",
                           *(G.gpu_input(src, resize=(cw, 2 * chh)) if gpu else ["-i", str(src)])]
                sz = "" if gpu else f"scale={cw}:{2 * chh},"
                nfs = round(ln * FPS)
                fc.append(f"[{idx}:v]setpts=PTS-STARTPTS,fps={FPS},{sz}trim=end_frame={nfs},setpts=PTS-STARTPTS,split=2[sx{j}][sy{j}]")
                fc.append(f"[sx{j}]crop={cw}:{chh}:0:0,format=yuv420p[cf{j}]")
                fc.append(f"[sy{j}]crop={cw}:{chh}:0:{chh},format=gray[ca{j}]")
                fgs += f"[cf{j}]"
                als += f"[ca{j}]"
                idx += 1
                continue
            for suf in ("fg", "a"):
                src = B.MATTE / f"{nm}_{suf}.mp4"
                inputs += ["-ss", f"{t0:.3f}", "-t", f"{ln + 0.2:.3f}",
                           *(G.gpu_input(src, resize=(cw, chh)) if gpu else ["-i", str(src)])]
            sz = "" if gpu else f"scale={cw}:{chh},"
            nfs = round(ln * FPS)
            # 20.11: без перевода в RGB (вырез сразу yuv → yuva, overlay без пересчёта цвета) — −1.3 ядро-с
            fc.append(f"[{idx}:v]setpts=PTS-STARTPTS,fps={FPS},{sz}trim=end_frame={nfs},setpts=PTS-STARTPTS,format=yuv420p[cf{j}]")
            fc.append(f"[{idx + 1}:v]setpts=PTS-STARTPTS,fps={FPS},{sz}trim=end_frame={nfs},setpts=PTS-STARTPTS,format=gray[ca{j}]")
            fgs += f"[cf{j}]"
            als += f"[ca{j}]"
            idx += 2
        xs, ys, t_acc, bounds = [], [], 0.0, []
        for (nm, t0, ln), (ffx, ffy, _) in zip(segs, boxes):
            xs.append(int(min(max(cut.get("fx", 780) - ffx * cw, W - cw - 40), W - cw * 0.35)) // 2 * 2)
            ys.append(int(max(cut.get("fy", 1320) - ffy * chh, H - chh)) // 2 * 2)
            t_acc += ln
            bounds.append(t_acc)

        def piecewise(vals):
            e = str(vals[-1])
            for tb, v in zip(reversed(bounds[:-1]), reversed(vals[:-1])):
                e = f"if(lt(t,{tb:.3f}),{v},{e})"
            return e
        flip = ",hflip" if cut.get("mirror") else ""
        fc.append(f"{fgs}concat=n={len(segs)}:v=1:a=0{flip}[cfa]")
        fc.append(f"{als}concat=n={len(segs)}:v=1:a=0{flip}[caa]")
        fc.append(f"[cfa][caa]alphamerge,{TBN}[cut]")
        fc.append(f"[{cur}]{TBN}[cm]")
        fc.append(f"[cm][cut]overlay='{piecewise(xs)}':'{piecewise(ys)}':eof_action=pass:format=yuv420,{TBN}[cu]")
        cur = "cu"
    for j, (img, a, b) in enumerate(layers):               # подписи / наклейка: обрезанные картинки со своим временем
        a0, b0 = max(0, round(a * FPS)), min(nf, round(b * FPS))
        if b0 <= a0:
            continue
        bb = img.getbbox()
        pth = keep / f"ov_{j}.png"
        img.crop(bb).save(pth, compress_level=1)
        inputs += ["-i", str(pth)]
        fc.append(f"[{idx}:v]format=yuva420p,loop=loop={b0 - a0 - 1}:size=1:start=0,settb=1/{FPS},setpts=N+{a0}[t{j}]")
        fc.append(f"[{cur}][t{j}]overlay={bb[0]}:{bb[1]}:eof_action=pass:format=yuv420[c{j}]")
        cur, idx = f"c{j}", idx + 1
    fc.append(f"[{cur}]format=yuv420p[v]")
    mus = keep / "music.wav"
    S10.U.music(mus, total, random.Random(c["seed"] + 1))
    inputs += ["-i", str(mus)]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2",       # 10 сборок × 20 потоков мешали друг другу
           *(S10.SHARE_PRE if S10.SHAREDEV else []), *inputs, "-filter_complex_script",
           str(keep / "graph.txt"), "-map", "[v]", "-map", f"{idx}:a", "-frames:v", str(nf), "-r", str(FPS), *G.NVENC,
           "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", *G.CLEAN, str(dest)]
    (keep / "cmd.json").write_text(json.dumps(cmd, ensure_ascii=False), encoding="utf-8")
    t0 = time.time()
    with gpu_slot():
        t1 = time.time()
        for attempt in range(2):
            try:
                subprocess.run(cmd, check=True, timeout=300, capture_output=True)
                break
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                if attempt == 1:
                    raise RuntimeError(f"ffmpeg: {getattr(e, 'stderr', b'')[-400:]!r}")
    pp["_t"] = dict(wait=t1 - t0, ff=time.time() - t1)
    return pp


def decode_final(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка готового (видеокартой): серые 1/8 — сверка, RGB 54×96 — пустые/повторы, 17×16 — отпечатки."""
    import build_skinive10 as S10
    from core import gpu_ffmpeg as G
    q = S10.Q8
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    # 20.11: распаковщик видеокарты (cuvid) + 2 потока фильтров: 4.8 ядро-с вместо 8.0
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2",
                    *(["-c:v", "h264_cuvid"] if G._hw.nvidia() else []), "-i", str(path),
                    "-filter_complex", f"[0:v]split=3[a][b][c];[a]scale={W // q}:{H // q}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // q, W // q).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


# ---------------- сборка одного кандидата (в отдельном процессе) ----------------
def work(slot_key: str, link: str, plat: str, seed: int, keep_s: str) -> dict:
    t0 = time.time()
    keep = Path(keep_s)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "final.mp4"
    try:
        _torch_stub()
        import build_skinive2000 as B
        import build_skinive10 as S10
        from core import gpu_ffmpeg as G
        p = plan(link, plat, seed)
        fam, tpl = p["fam"], p["tpl"]
        rng = random.Random(seed + 1)
        # подписи / наклейка → высота, под которую встают экраны
        layers = []
        top = 214
        if tpl == "reply":
            st, sbb = B.reply_png(p["user"], REPLY_Q[fam][p["q"]], 214)
            layers.append((st, 0, 99))
            top = sbb[3] + 24
        if fam == "A":
            im, bb = B.cap_png(CAP_A[p["cap"]], p["cap_px"] - (4 if tpl == "reply" else 0), top)
            layers.append((im, 0, 99))
            reserve = bb[3] - 214 + 20
        elif fam == "B":
            im, bb = B.cap_png(CAP_B[p["cap"]], p["cap_px"] - (4 if tpl == "reply" else 0), top)
            layers.append((im, 0, 99))
            reserve = bb[3] - 214 + 20
        else:
            reserve = 200
        # основа
        intro = dict(p["intro"])
        if FUSED:
            return work_fused(p, intro, layers, reserve, keep, tmp, rng, t0)
        if intro["src"] == "J":                           # лицо + рука одним началом (на диске этой машины)
            jn = keep / "joined.mp4"
            ins, fc = [], ""
            for i, (src, a, ln) in enumerate(p["parts"]):
                ins += ["-ss", f"{a:.3f}", "-t", f"{ln + 0.2:.3f}", "-i", str(B.clip(src))]
                fc += (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                       f"trim=end_frame={round(ln * FPS)},setpts=PTS-STARTPTS[v{i}];")
            fc += "".join(f"[v{i}]" for i in range(len(p["parts"]))) + f"concat=n={len(p['parts'])}:v=1:a=0[v]"
            subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", *G.NVENC,
                            "-g", "15", "-an", str(jn)], check=True)
            intro["src"] = "J:" + str(jn)
        S10.PROJ[90] = dict(spans=[(intro["src"], 0.0, 30.0)], texts=[["x"]], zoom=(1.0, 1.0), oy=(0.5, 0.5))
        c = S10.candidate(rng, 90, 0)
        c["intro"] = dict(c["intro"], **intro)
        c["end"] = p["end"]
        if p["end"] == "gauge":
            g0, g1 = S10.SW.GAUGE
            c["r_len"] = round((g1 - g0) / 2, 3)
            c["scale"] = min(c["scale"], 0.64)
        c["cap_top"] = 214
        if reserve > 340:
            c["scale"] = min(c["scale"], 0.62)
        if p.get("app_scale"):
            c["scale"], c["xj"], c["yj"] = p["app_scale"], -1, 0.0
        if plat == "YT":                                  # YouTube 7–8 с: стор ~0.85 с, результат ~1.2 с
            c["s0"] = round(S10.SW.STORE_END - p["yt_store"], 3)
            if p["end"] == "erg":
                c["r_len"] = p["yt_res"]
        B.RESERVE["h"] = reserve
        bk = keep / "b"
        bk.mkdir(exist_ok=True)
        base_mp4 = keep / "base.mp4"
        for k in range(3):                                 # экран не влез под текст — меньше
            try:
                pp = S10.render(c, base_mp4, bk)
                break
            except RuntimeError as e:
                if "помещается" not in str(e) or k == 2:
                    raise
                c["scale"] = round(c["scale"] - 0.05, 3)
        # проверка основы: каждый кадр = кадр исходника по плану
        G_, R_, _ = S10.decode_checks(base_mp4, bk)
        bad = G.bad_frames_arr(R_)
        fr = [] if bad else S10.frame_check(pp, base_mp4, bk, full=G_)
        if fr:
            fr = S10.frame_check(pp, base_mp4, bk, full=G_, fast=False)
        if bad or fr:
            return dict(ok=False, why=f"основа: bad {bad[:4]} сверка {fr[:4]}", tmp=str(tmp))
        # подписи по шагам (C)
        if fam == "C":
            tt = B.times(pp)
            px = p["cap_px"]
            l4, _ = B.cap_png(C4[0], px, 214)
            l3, _ = B.cap_png(C3[p["c3"]], px + 6, 214)
            if tpl == "stages":
                lf = p["parts"][0][2]
                l1, _ = B.cap_png(C1[p["c1"]], px, 214)
                l2, _ = B.cap_png(C2[0], px + 4, 214)
                a_mid = lf + (tt[1] - lf) * 0.45
                layers += [(l1, 0, lf), (l2, lf, a_mid), (l3, a_mid, tt[1]), (l4, tt[1], 99)]
            else:
                l1, _ = B.cap_png(C1_ARM[0], px - 4, 214)
                a_mid = tt[1] * 0.55
                layers += [(l1, 0, a_mid), (l3, a_mid, tt[1]), (l4, tt[1], 99)]
        B.compose(base_mp4, tmp, keep, layers, cut=p.get("cut"), nf=pp["nf"])
        # готовый = основа + слои: тот же счёт кадров, без сдвигов (полоса слева посередине — мимо слоёв)
        why = compose_check(tmp, base_mp4, pp["nf"])
        if why:
            return dict(ok=False, why=why, tmp=str(tmp))
        raw = subprocess.run(["ffmpeg", "-v", "error", *(["-hwaccel", "cuda"] if G._hw.nvidia() else []), "-i", str(tmp),
                              "-filter_complex",
                              "[0:v]split=2[a][b];[a]scale=17:16:flags=area,format=gray[h];[b]scale=54:96,format=rgb24[r]",
                              "-map", "[h]", "-f", "rawvideo", str(keep / "h.raw"), "-map", "[r]", "-f", "rawvideo",
                              str(keep / "r.raw")], capture_output=True)
        H_ = np.fromfile(keep / "h.raw", np.uint8).reshape(-1, 16, 17).astype(np.int16)
        R2 = np.fromfile(keep / "r.raw", np.uint8).reshape(-1, 96, 54, 3)
        bad2 = G.bad_frames_arr(R2)
        if bad2:
            return dict(ok=False, why=f"готовый: bad {bad2[:4]}", tmp=str(tmp))
        h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
        m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
        h01 = np.concatenate([h, m], 1).astype(np.uint8)
        dur = len(H_) / FPS
        p["total"] = round(dur, 2)
        return dict(ok=True, tmp=str(tmp), h=np.packbits(h01, axis=1), plan=p, t=time.time() - t0)
    except Exception as e:  # noqa: BLE001
        import traceback
        return dict(ok=False, why="ошибка " + traceback.format_exc()[-600:], tmp=str(tmp))


def work_fused(p: dict, intro: dict, layers: list, reserve: int, keep: Path, tmp: Path, rng: random.Random,
               t0: float) -> dict:
    """Один проход: план → одна сборка (основа + слои + вырез) → одна распаковка → покадровая сверка с исходниками
    (полоса мимо выреза), пустые/повторы, отпечатки."""
    import build_skinive2000 as B
    import build_skinive10 as S10
    from core import gpu_ffmpeg as G
    _install_fast_paths()
    fam, tpl, plat = p["fam"], p["tpl"], p["plat"]
    parts = p.get("parts") if intro["src"] == "J" else None
    if parts:
        intro["src"] = parts[0][0]                        # заглушка: куски начала подставит render_fused
        n_in = sum(round(ln * FPS) for _, _, ln in parts)
    else:
        n_in = round(intro["len"] * FPS)
    S10.PROJ[90] = dict(spans=[(intro["src"], 0.0, 30.0)], texts=[["x"]], zoom=(1.0, 1.0), oy=(0.5, 0.5))
    c = S10.candidate(rng, 90, 0)
    c["intro"] = dict(c["intro"], **intro)
    c["end"] = p["end"]
    if p["end"] == "gauge":
        g0, g1 = S10.SW.GAUGE
        c["r_len"] = round((g1 - g0) / 2, 3)
        c["scale"] = min(c["scale"], 0.64)
    c["cap_top"] = 214
    if reserve > 340:
        c["scale"] = min(c["scale"], 0.62)
    if p.get("app_scale"):
        c["scale"], c["xj"], c["yj"] = p["app_scale"], -1, 0.0
    if plat == "YT":
        c["s0"] = round(S10.SW.STORE_END - p["yt_store"], 3)
        if p["end"] == "erg":
            c["r_len"] = p["yt_res"]
    B.RESERVE["h"] = reserve
    if fam == "C":                                        # подписи по шагам: границы — по кадрам начала
        t_in = n_in / FPS
        px = p["cap_px"]
        l4, _ = B.cap_png(C4[0], px, 214)
        l3, _ = B.cap_png(C3[p["c3"]], px + 6, 214)
        if tpl == "stages":
            lf = round(parts[0][2] * FPS) / FPS
            l1, _ = B.cap_png(C1[p["c1"]], px, 214)
            l2, _ = B.cap_png(C2[0], px + 4, 214)
            a_mid = lf + (t_in - lf) * 0.45
            layers += [(l1, 0, lf), (l2, lf, a_mid), (l3, a_mid, t_in), (l4, t_in, 99)]
        else:
            l1, _ = B.cap_png(C1_ARM[0], px - 4, 214)
            a_mid = t_in * 0.55
            layers += [(l1, 0, a_mid), (l3, a_mid, t_in), (l4, t_in, 99)]
    bk = keep / "b"
    bk.mkdir(exist_ok=True)
    for k in range(3):                                    # экран не влез под текст — меньше
        try:
            pp = render_fused(c, parts, layers, p.get("cut"), bk, tmp)
            break
        except RuntimeError as e:
            if "помещается" not in str(e) or k == 2:
                raise
            c["scale"] = round(c["scale"] - 0.05, 3)
    t_r = time.time()
    (bk / "pieces.json").write_text(json.dumps([{k: v for k, v in q.items() if k != "crop"} | {"crop": list(q["crop"])}
                                                for q in pp["pieces"]], ensure_ascii=False, default=str), encoding="utf-8")
    G_, R_, H_ = decode_final(tmp, bk)
    if len(G_) != pp["nf"]:
        return dict(ok=False, why=f"кадров: {len(G_)} из {pp['nf']}", tmp=str(tmp))
    bad = G.bad_frames_arr(R_)
    if bad:
        return dict(ok=False, why=f"готовый: bad {bad[:4]}", tmp=str(tmp))
    BAND["on"] = bool(p.get("cut"))
    fr = S10.frame_check(pp, tmp, bk, full=G_)
    if fr:
        try:                                              # учёт ложных тревог быстрой сверки (дорогая пересверка)
            with open(WORK / f"fastcheck_{os.environ.get('COMPUTERNAME', '')}.log", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(dict(plan=p.get("tpl"), flags=fr[:6], pieces=[(q["kind"], round(q["t"], 4), q["n"], q["rate"])
                                                                                 for q in pp["pieces"]]), ensure_ascii=False) + "\n")
        except OSError:
            pass
        fr = S10.frame_check(pp, tmp, bk, full=G_, fast=False)
    if fr:
        return dict(ok=False, why=f"сверка {fr[:4]}", tmp=str(tmp))
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    h01 = np.concatenate([h, m], 1).astype(np.uint8)
    p["total"] = round(len(H_) / FPS, 2)
    p["_t"] = dict(prep_render=round(t_r - t0, 1), ff=round(pp["_t"]["ff"], 1), wait=round(pp["_t"]["wait"], 1),
                   check=round(time.time() - t_r, 1))
    return dict(ok=True, tmp=str(tmp), h=np.packbits(h01, axis=1), plan=p, t=time.time() - t0)


def compose_check(final: Path, base: Path, nf: int) -> str:
    """Кадры готового = кадры основы (те же номера): полоса x 60–400, y 600–1000 (экраны приложения и хук, мимо подписи,
    наклейки и выреза справа снизу). → '' или причина."""
    from core import gpu_ffmpeg as G
    hw = ["-hwaccel", "cuda"] if G._hw.nvidia() else []

    def rd(p):
        raw = subprocess.run(["ffmpeg", "-v", "error", *hw, "-i", str(p), "-vf", "crop=340:400:60:600,scale=34:40:flags=area,"
                              "format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 40, 34).astype(np.float32)
    a, b = rd(final), rd(base)
    if len(a) != nf or len(b) != nf:
        return f"кадров: готовый {len(a)}, основа {len(b)}, план {nf}"
    shifts = 0
    for i in range(nf):
        d = {k: float(np.abs(a[i] - b[i + k]).mean()) for k in (-2, -1, 0, 1, 2) if 0 <= i + k < nf}
        best = min(d, key=d.get)
        if best != 0 and d[0] - d[best] > 1.0:
            shifts += 1
    return f"готовый ≠ основа: сдвигов {shifts}" if shifts else ""


# ---------------- партия (главный процесс: банк на видеокарте, приём под общим замком) ----------------
def batch(jobs: int, reverse: bool, test: int = 0) -> int:
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
    import torch
    from build_vibecity import Bank, _save_npy
    from core import farm_node as NODE
    NODE.tee_remote_log(__file__)
    prog = NODE.Progress(Path(__file__).name)
    acc = WORK / "acc"
    acc.mkdir(parents=True, exist_ok=True)
    cand = NODE.local_dir(WORK / "cand")
    cand.mkdir(parents=True, exist_ok=True)
    claims = NODE.Claims(WORK / "claims" / "b2000")
    t0 = time.time()
    all_slots = slots()
    if test:
        all_slots = [s for s in all_slots if s[3] == 1][:test]
    if reverse:
        all_slots = all_slots[::-1]
    prog("Skinive 2000: подготовка — банк 2763 прошлых skinive", 0, len(all_slots))
    old = Bank(760000)
    d = np.load(WORK / "old_all.npz", allow_pickle=True)["d"].item()
    for k, v in d.items():
        old.add((np.asarray(v[0])[:, 0] > 0).astype(np.uint8), Path(k).name)
    del d
    bank = Bank(len(all_slots) * 300 + 20000)
    loaded: set[str] = set()

    def sync() -> None:
        for f in acc.glob("*.npy"):
            if f.name not in loaded:
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
                    loaded.add(f.name)
                except (OSError, ValueError):
                    pass
    sync()
    log_path = WORK / f"batch_{NODE.HOST}.log"

    def say(s: str) -> None:
        print(s, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + s + "\n")
        except OSError:
            pass
    say(f"машина {NODE.HOST}: прошлых {old.nv} роликов ({old.n} кадров), принятых {bank.nv} ({time.time() - t0:.0f} с)")

    def ready(s) -> bool:
        dest = out_path(s[1], s[2], s[3])
        return dest.exists() and (acc / f"{dest.name}.npy").exists()
    todo = [s for s in all_slots if not ready(s)] if not test else all_slots
    total, done0 = len(all_slots), len(all_slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, old=0, err=0)
    att: dict = {}
    srng = random.Random(int(time.time()) ^ os.getpid())
    queue = list(todo)
    live = {}
    t_build = time.time()
    ctx = __import__("multiprocessing").get_context("spawn")
    with ProcessPoolExecutor(jobs, mp_context=ctx) as ex:
        while queue or live:
            while queue and len(live) < jobs:
                s = queue.pop(0)
                key, link, plat, n = s
                if not test and key not in claims.held:
                    if ready(s) or not claims.take(key):
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                seed = (zlib.crc32(key.encode()) * 1000003 + srng.randrange(10 ** 9)) % (2 ** 31)
                live[ex.submit(work, key, link, plat, seed, str(cand / f"{key}_{k}"))] = s
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                s = live.pop(fu)
                key, link, plat, n = s
                dest = out_path(link, plat, n) if not test else WORK / "btest" / f"{key}.mp4"
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 14
                if not r["ok"]:
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} (попытка {att[key]}): {r['why'][:500]}")
                    if r.get("tmp"):
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                    if retry:
                        queue.insert(0, s)
                    elif not test:
                        claims.drop(key)
                    continue
                h = np.unpackbits(r["h"], axis=1)[:, :512]
                with NODE.shared_lock(acc / ".bank.lock"):
                    sync()
                    nn, nm = bank.pair_hits(h)
                    no, om = old.pair_hits(h, rev=False)
                    if (nn > ACC_MAX or no > OLD_MAX) and not test:
                        st["sim" if nn > ACC_MAX else "old"] += 1
                        say(f"  похож {key} ({r['plan']['tpl']}, попытка {att[key]}): с новыми {nn} ({nm}), "
                            f"с прошлыми {no} ({om})")
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, s)
                        else:
                            claims.drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)
                    if not test:
                        NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: _save_npy(t_, r["h"]))
                        loaded.add(f"{dest.name}.npy")
                        bank.add(h[:, :256], dest.name)
                (WORK / "plans").mkdir(parents=True, exist_ok=True)
                (WORK / "plans" / f"{dest.stem}.json").write_text(
                    json.dumps(dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1), sim_new=nn, sim_old=no),
                               ensure_ascii=False), encoding="utf-8")
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims.done(key)
                done += 1
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} ({r['plan']['tpl']}, попытка {att[key]}, с новыми {nn}, "
                    f"с прошлыми {no}, {r['plan']['total']:.1f} с, сборка {r['t']:.0f} с) {el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"Skinive 2000: сборка + проверка каждого кадра {st}", done, total)
            if not queue and not live and not test:            # сосед бросил свои — забрать
                left = [x for x in all_slots if not claims.is_done(x[0]) and att.get(x[0], 0) < 14]
                if left and not all(claims.busy_elsewhere(x[0]) for x in left):
                    queue = [x for x in left if not claims.busy_elsewhere(x[0])]
            torch.cuda.empty_cache() if torch.cuda.is_available() else None
    prog.close()
    say(f"готово: {done} из {total} (эта машина {done - done0}), {st}, {(time.time() - t0) / 60:.1f} мин")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--test", type=int, default=0)
    a = ap.parse_args()
    return batch(a.jobs, a.reverse, a.test)


if __name__ == "__main__":
    raise SystemExit(main())
