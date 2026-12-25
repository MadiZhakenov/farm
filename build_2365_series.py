#!/usr/bin/env python3
"""POST-2365 — рекламные ролики сериалов клиента «нашими форматами» (юзер 15.12: «делаем как в последний раз, правила те
же» = 2132): ≤ 30 с, весь текст белый с чёрной обводкой, хук/переход сверху, субтитры снизу (в 50/50 — ровно на стыке),
зум ≤ 1,3 с дрейфом, цвет, концовка-CTA. Кадры — torch на видеокарте → NVENC; покадровая сверка с исходником +
bad_frames + preflight.

v2 (юзер 15.12 на тесты: «в начале напряжения музыки, переходы нужны; переход с мужика на девушку резкий, нет ощущения
разных времён, кадр остаётся с момента еды»; «музыки не хватает»; «она есть у материалов и неоченьская — можешь лучше,
главное чтобы не каша при наложении»):
  • звук: голоса отделены от музыки исходника (demucs) → своя напряжённая музыка, приглушается под речью
    (sidechain), удар на первом кадре, свист/удар на каждом переходе;
  • переходы: «перемотка» (сначала жесть → начало), «рывок» (та же сцена), «затемнение» (другое время, с подписью),
    «вспышка» (сила/поворот);
  • границы кусков сами прилипают к склейкам исходника (нет кадра чужого плана в конце/начале куска).

  .venv/Scripts/python.exe build_2365_series.py [glut eof bill]   # → output/_work/2365/test/2365_<key>.mp4
"""
from __future__ import annotations

import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2132_dramifly as B  # noqa: E402
import build_2132_var10 as X  # noqa: E402
from core.ban_words import replace_text  # noqa: E402

W, H, FPS, DEV = 1080, 1920, 30, B.DEV
SRC = ROOT / "downloads" / "2365" / "src"
TOPX = ROOT / "downloads" / "2365" / "top_x"
SLIME = ROOT / "downloads" / "2365" / "slime"
WORK = ROOT / "output" / "_work" / "2365"
SEP = WORK / "sep" / "out" / "htdemucs"
OUT = WORK / "test"
CTA_D = 2.0
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
MUS = ROOT / "downloads" / "yt_music_fix_1119"


def srt(p: Path, shift: float = 0.0) -> list[tuple[float, float, str]]:
    def ts(s):
        h, m, r = s.strip().split(":")
        sec, ms = r.split(",")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000
    out = []
    for blk in re.split(r"\r?\n\r?\n", p.read_text(encoding="utf-8-sig").strip()):
        ln = blk.splitlines()
        if len(ln) >= 3 and "-->" in ln[1]:
            a, b = (ts(x) + shift for x in ln[1].split("-->"))
            t = " ".join(ln[2:]).strip()
            if not t.startswith("["):
                out.append((a, b, t))
    return out


def merge_short(subs, max_chars: int = 200):
    """Короткие куски SRT (по 2–3 слова) склеиваем в предложения (потом делятся на строки по ~34 знака)."""
    out, cur = [], None
    for a, b, t in subs:
        if cur and a - cur[1] < 0.35 and len(cur[2]) + 1 + len(t) <= max_chars and cur[2][-1:] not in ".?!":
            cur = (cur[0], b, cur[2] + " " + t)
        else:
            if cur:
                out.append(cur)
            cur = (a, b, t)
    out += [cur] if cur else []
    res = []                                   # внутри склейки — режем по концам предложений (время — по доле знаков)
    for a, b, t in out:
        parts = [p for p in re.split(r"(?<=[.?!])\s+", t) if p]
        tot, acc = sum(len(p) for p in parts), 0
        for p in parts:
            res.append((a + (b - a) * acc / tot, a + (b - a) * (acc + len(p)) / tot, p))
            acc += len(p)
    return res


EP = {f"{k}{e:02d}": name.format(e) for k, name, eps in (
    ("glut", "From Gluttony to Glory - {:02d}", (1, 2, 4)), ("eof", "EOF - {}", (1, 2, 3)),
    ("bill", "The Billionaire I Never Wanted - {}", (1, 2, 3)), ("gob", "Goblet of wealth - {}", (1, 2, 3)),
    ("leg", "Legend They Mocked - {}", (1, 2, 3)), ("bg", "Unexpected Bodyguard - {}", (1, 2, 3)),
    ("pw", "Perfect Wife Revenge - {}", (1,)),
    # ×100 (16.12): ещё 4 сериала 1080×1920 30 к/с
    ("sm", "Shadow Matriarch - {:02d}", (1, 2, 3)), ("now", "New Ocean's wife - {:02d}", (1, 2, 3)),
    ("wof", "Waves of fortune - {:02d}", (1, 2, 3)), ("alpha", "Alpha with a Gentle Heart -{}", (1, 2))) for e in eps}
TITLE = {"glut": "From Gluttony to Glory", "eof": "Eye of Fortune", "bill": "The Billionaire I Never Wanted",
         "gob": "Goblet of Wealth", "leg": "Legend They Mocked", "bg": "Unexpected Bodyguard",
         "pw": "The Perfect Wife's Revenge", "sm": "Shadow Matriarch", "now": "New Ocean's Wife", "wof": "Waves of Fortune",
         "alpha": "Alpha with a Gentle Heart"}


class _Subs(dict):
    """Субтитры серии: английский SRT клиента (1-е серии), иначе — строки по словам whisper (output/_work/2365/prep30.py)."""
    SRT = {"eof01": (TOPX / "Eye of fortune - 1" / "EYE_OF_FORTUNE_EP01_EN.srt", False),
           "glut01": (TOPX / "From gluttony to glory - 1" / "From_Gluttony_to_Glory_-_01.srt", False),
           "bill01": ("sinclair-1_eng.srt", True),
           "gob01": (TOPX / "Goblet of wealth - 1" / "Goblet_of_wealth_-_1.srt", True),
           "leg01": (TOPX / "Legend They Mocked - 1" / "Legend_They_Mocked_-_1.srt", True),
           "bg01": (TOPX / "UNEXPECTED BODYGUARD 1" / "UNEXPECTED_BODYGUARD_EP01_EN.srt", True),
           "pw01": ("The_Perfect_Wife’s_Revenge-001-Daddy's_Hero.srt", True)}

    def __missing__(self, ep):
        if ep in self.SRT:
            f, m = self.SRT[ep]
            f = f if isinstance(f, Path) else next(TOPX.rglob(f))
            v = merge_short(srt(f)) if m else srt(f)
        else:
            import json
            v = [tuple(x) for x in json.loads((WORK / "words" / f"{ep}.lines.json").read_text(encoding="utf-8"))]
        self[ep] = v
        return v


SUBS = _Subs()
# серия 2 без SRT — слова whisper (окно 0–28 с), проверено на тесте
# glut02 — теперь строки по словам whisper (words/glut02.lines.json), как у остальных серий без SRT

# кусок: (серия, начало, конец[, хвост голоса]); переход ВХОДА в кусок: rewind | whip | dip | flash (+ подпись)
V = {
    # c1 «сначала жесть»: свекровь из 2-й серии → перемотка «Here's how it all started…» → стрим → муж → «застала с
    # любовницей» (другое время — затемнение) → «верну всё»
    "glut": dict(title="From Gluttony to Glory", pieces=[
        ("glut02", 25.13, 29.25),
        ("glut01", 0.40, 8.68),
        ("glut01", 19.00, 23.60, 0.30),
        ("glut01", 103.20, 113.10)],
        tr=[None, ("rewind", "Here's how it all started…"), ("whip", None), ("dip", "Then she caught him cheating…")],
        # музыка по настроению куска (юзер 15.12: «почему музыка играла, когда она ела — там настроение норм»):
        # свекровь — напряжение; стрим с едой — лёгкая фоновая; муж врывается — обрыв на рывке и снова напряжение;
        # больница/клятва — пианино
        music=[(0, MUS / "noCID" / "drama_491632.mp3", 0.0, 0), (1, MUS / "noCID" / "lofi_568156.mp3", 0.0, -5),
               (2, MUS / "noCID" / "drama_491632.mp3", 10.0, 0), (3, MUS / "noCID" / "piano_508963.mp3", 0.0, 0)],
        cta=["Will she get it all back?", "Watch the full series", "on Nextale"],
        sub=("sub", 60, 1400), font="serif", seed=1),
    # хук сверху: мусорщика бьют → вспышка «глаз открылся» → осколок за $700,000
    "eof": dict(title="Eye of Fortune", pieces=[
        ("eof01", 20.60, 26.85),
        ("eof01", 39.30, 47.30),
        ("eof01", 63.10, 75.95)],
        tr=[None, ("whip", None), ("flash", "Then his blind eye opened…")],
        hook=["They beat him for", "digging in their trash"],
        # травля — тихая пульсирующая часть трейлера; вспышка «глаз открылся» — громкая часть
        music=[(0, MUS / "1633_epic_hollywood_trailer.mp3", 20.0, -1), (2, MUS / "1633_epic_hollywood_trailer.mp3", 52.0, 1)],
        cta=["What will he see next?", "Watch the full series", "on Nextale"],
        sub=("ttSB", 58, 1340), font="ttB", seed=2),
    # 50/50: сверху сериал, снизу слайм, субтитры на стыке, маленький заголовок сверху
    "bill": dict(title="The Billionaire I Never Wanted", pieces=[
        ("bill01", 3.65, 16.75, 0.0, "nosnap"),            # края проверены глазами: 3.53 склейка, 16.8–17.0 наплыв
        ("bill01", 86.55, 98.60)],
        tr=[None, ("dip", "Later that night…")],
        hook=["She smashed a cake", "in a billionaire's face"],
        # история с тортом — игривая mystery; ночь в баре — драма
        music=[(0, ROOT / "downloads" / "1815" / "music" / "04_mystery_story_251259.mp3", 0.0, -3),
               (1, MUS / "noCID" / "drama_491632.mp3", 0.0, 0)],
        cta=["What happens next?", "Watch the full series", "on Nextale"], c2="WtCJdPkM-yE", sub=("sub", 58, 960), font="serif", seed=3),
}
FIX = {"motherfucker": "jerk", "fuck this up": "mess this up", "fuck up": "mess up", "Ah fuck": "Ah, damn",
       "breakfast Here": "breakfast.", "goddamn": "damn", "Goddamn": "Damn",
       # ×100: ослышки распознавания в субтитрах Goblet
       "Appreciation Valet": "Appreciation Gala", "worth Adam's": "worth Aiden's", "duplipates": "duplicates",
       # Waves of Fortune: дочь — Wren
       "Rin's": "Wren's", "wind's burning up": "Wren's burning up", "feed him for a week": "feed them for a week",
       "tie dragged in": "tide dragged in", "Narwhan's": "narwhal's", "Tide's tearar": "Tide's Tear", "Tides's tear": "Tide's Tear"}
FIX_RE = [(r"(\d) ,(\d)", r"\1,\2"), (r"(\$?\d+) \.(\d)", r"\1.\2"), (r"(\w) '(\w)", r"\1'\2"), (r"(\w) -(\w)", r"\1-\2"),
          (r"(?i)\bgod ?damn", "damn"), (r"(?i)\bmother ?fuck\w*", "jerk"), (r"(?i)\bthe fuck\b", "the hell"), (r"(?i)\bfuck(ing|in')? ", ""),
          (r"(?i)\bfuck\w*", "damn"), (r"(?i)\bholy shit\b", "holy crap"), (r"(?i)\bbullshit\b", "nonsense"),
          (r"(?i)\bshit\w*", "crap"), (r"(?i)\bbitch\w*", "witch"), (r"(?i)\bbastard\w*", "jerk"),
          (r"(?i)\bass ?hole\w*", "jerk"), (r"(?i)\bdick\w*", "jerk"), (r"(?i)\bslut\w*", "liar"), (r"(?i)\bwhore\w*", "liar")]
for _k in V:
    V[_k]["dest"] = OUT / f"2365_{_k}.mp4"

# ×30 (юзер 15.12 «делай 30»): сценарии из output/_work/2365/specs/*.json → output/_work/2365/b30/<key>.mp4
LAYOUT = {"full_serif": dict(sub=("sub", 60, 1400), font="serif"), "full_bold": dict(sub=("ttSB", 58, 1340), font="ttB"),
          "slime": dict(sub=("sub", 58, 960), font="serif")}
SLIMES = ["WtCJdPkM-yE", "ejHLysj6Mlw", "gq1dACGWzV8", "Pjg6LmejNPk", "se9TcgmcVnc", "tKrC7ADCKh0"]


def _mus(p: str) -> Path:
    return ROOT / "downloads" / "1815" / "music" / p[5:] if p.startswith("1815:") else MUS / p


import os as _os
SET = _os.environ.get("S2365_SET", "30")                    # ×100 (16.12): S2365_SET=100 → specs100/*.json → b100/
SPEC_DIR, B_DIR = (WORK / "specs100", WORK / "b100") if SET == "100" else (WORK / "specs", WORK / "b30")


def load_specs() -> None:
    import json
    n_sl = 0
    for f in sorted(SPEC_DIR.glob("*.json")):
        try:
            _load_file(f, json, n_sl)
        except Exception as e:  # noqa: BLE001  (недописанный файл одного подборщика не ломает остальных)
            print(f"⚠ {f.name}: {e!r}", file=sys.stderr)
        n_sl += 3


def _load_file(f: Path, json, n_sl: int) -> None:
    if True:
        for i, s in enumerate(json.loads(f.read_text(encoding="utf-8"))):
            d = dict(title=TITLE[s["series"]], pieces=[tuple(p) for p in s["pieces"]],
                     tr=[tuple(t) if t else None for t in s["tr"]], hook=s.get("hook") or None,
                     music=[(m[0], _mus(m[1]), float(m[2]), float(m[3])) for m in s["music"]],
                     cta=[s["cta_q"], "Watch the full series", "on Nextale"],
                     seed=10 + sum(map(ord, s["key"])), dest=B_DIR / f"{s['key']}.mp4", **LAYOUT[s["layout"]],
                     comment=s.get("comment"), freeze=s.get("freeze"))
            if s["layout"] == "slime":
                d["c2"] = s.get("slime") or SLIMES[(n_sl + int(_os.environ.get("S2365_SLIME_SHIFT", "0"))) % len(SLIMES)]
                n_sl += 1
            assert len(d["tr"]) == len(d["pieces"]) and d["tr"][0] is None, s["key"]
            assert d["music"][0][0] == 0 and all(_mus(m[1]).exists() for m in s["music"]), s["key"]
            assert all(p[0] in EP for p in d["pieces"]), s["key"]
            V[s["key"]] = d


load_specs()
TR_OUT = {"rewind": 0, "whip": 4, "dip": 5, "flash": 3}     # кадров эффекта в конце прошлого куска
TR_IN = {"rewind": 6, "whip": 4, "dip": 6, "flash": 6}      # … и в начале следующего
GAP = {"rewind": 10, "dip": 4}                              # вставные кадры: перемотка / тёмная пауза


def clean(t: str) -> str:
    for a, b in FIX.items():
        t = t.replace(a, b)
    for a, b in FIX_RE:
        t = re.sub(a, b, t)
    t = t[:1].upper() + t[1:]                                  # строки whisper бывают со строчной буквы
    return replace_text(t).replace("  ", " ").strip()


def src_cuts(ep: str) -> list[int]:
    """Склейки серии (номер первого кадра нового плана): одиночный всплеск разницы кадров (не быстрое движение)."""
    p = WORK / f"cuts_{ep}.npy"
    if p.exists():
        return list(np.load(p))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC / f"{EP[ep]}.mp4"), "-vf", "scale=96:96,format=gray",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    v = np.frombuffer(raw, np.uint8).reshape(-1, 96, 96).astype(np.float32)
    d = np.abs(np.diff(v, axis=0)).mean((1, 2))
    thr = max(12.0, 5 * float(np.median(d)))
    c = [i + 1 for i in range(1, len(d) - 1)                # всплеск среди спокойных соседей (±4), не ходьба/рывок
         if d[i] > thr and d[i] > 2.5 * float(np.median(np.r_[d[max(0, i - 4):i], d[i + 1:i + 5]]))]
    np.save(p, np.array(c, dtype=np.int64))
    return c


def snap(ep: str, a: float, b: float) -> tuple[int, int]:
    """Кадры куска [a_f, b_f): склейка исходника в первых/последних 0,6 с → граница куска на ней."""
    a0, b0 = round(a * FPS), round(b * FPS)
    cs = src_cuts(ep)
    st = [c for c in cs if a0 < c <= a0 + 18]
    en = [c for c in cs if b0 - 18 <= c < b0]
    return (max(st) if st else a0), (min(en) if en else b0)


def trim_dup_end(ep: str, a_f: int, b_f: int) -> int:
    """Последний кадр куска — повтор 24→30 (смешать не с чем: дальше склейка) → кусок на кадр короче (иначе «фриз»)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{(b_f - 4) / FPS:.4f}", "-i", str(SRC / f"{EP[ep]}.mp4"),
                          "-frames:v", "4", "-vf", "scale=54:96", "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.float32).mean(3)
    if len(fr) < 4:
        return b_f
    d = np.abs(np.diff(fr, axis=0)).mean((1, 2))
    return b_f - 1 if d[2] < 0.35 and d[1] > 0.6 else b_f


def floor_dark(fr: torch.Tensor) -> torch.Tensor:
    """Затемнение перехода на тёмной сцене не опускаем ниже ~0.045 средней яркости (иначе «чёрный кадр» в проверке)."""
    m = float(fr.float().mean())
    return fr * (0.045 / max(m, 1e-3)) if m < 0.045 else fr


def params(spec: dict) -> dict:
    rng = np.random.default_rng(2365_00 + spec["seed"])
    base = float(rng.uniform(1.0, 1.12))
    zs = []
    for i, _ in enumerate(spec["pieces"]):
        z0 = min(1.3, base + (0.08 if (i + spec["seed"]) % 2 else 0.0))       # рывок через склейку
        z1 = min(1.3, z0 + float(rng.uniform(-0.03, 0.05)))
        cs = [(float(rng.uniform(-0.5, 0.5)) * (1 - 1 / z), float(rng.uniform(-0.6, 0.1)) * (1 - 1 / z)) for z in (z0, z1)]
        zs.append((z0, z1, cs[0], cs[1]))
    grade = dict(b=float(rng.uniform(-0.02, 0.02)), c=float(rng.uniform(0.98, 1.06)),
                 s=float(rng.uniform(0.95, 1.08)), w=float(rng.uniform(-0.025, 0.025)))
    return dict(zs=zs, grade=grade)


def piece_frames(ep: str, a_f: int, n: int) -> list[np.ndarray]:
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{a_f / FPS:.4f}", "-i", str(SRC / f"{EP[ep]}.mp4"),
                          "-frames:v", str(n), "-vf", f"scale={W}:{H}", "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    sz, out = W * H * 3, []
    for _ in range(n):
        buf = bytearray(sz)
        got = p.stdout.readinto(buf)
        while got and got < sz:
            g2 = p.stdout.readinto(memoryview(buf)[got:])
            if not g2:
                break
            got += g2
        if got < sz:
            break
        out.append(np.frombuffer(buf, np.uint8).reshape(H, W, 3))
    p.stdout.close()
    p.wait()
    # серии клиента — 24 к/с, растянутые до 30 повтором каждого 5-го кадра: на движении это «фриз» → повтор заменяем
    # смесью соседних (один план; сразу после вспышки/склейки — только медленное движение, иначе NVENC выдаёт копию)
    sm = np.stack([f_[::20, ::20].mean(2) for f_ in out])
    d = np.abs(np.diff(sm, axis=0)).mean((1, 2))
    # двойной повтор посреди движения (3 почти одинаковых кадра подряд) → два средних — по прямой к следующему кадру
    dbl = set()
    for i in range(1, len(d) - 2):
        if d[i] < 0.15 and d[i + 1] < 0.3 and d[i - 1] > 0.6 and 0.6 < d[i + 2] < 30 and not dbl & {i, i + 1}:
            a0, a3 = out[i].astype(np.float32), out[i + 3].astype(np.float32)
            for q in (1, 2):
                out[i + q] = (a0 + (a3 - a0) * (q / 3) + 0.5).astype(np.uint8)
            dbl |= {i + 1, i + 2}
    dup = {i + 1 for i in range(len(d) - 1)
           if d[i] < 0.35 and 0.25 < d[i + 1] < 30 and (i == 0 or d[i - 1] < 30 or d[i + 1] < 8)
           and not dbl & {i, i + 1, i + 2}}
    for m in sorted(dup):
        out[m] = ((out[m - 1].astype(np.uint16) + out[m + 1]) // 2).astype(np.uint8)
    dup |= dbl
    # повтор сразу ПОСЛЕ склейки внутри куска → 4 своих кадра (без повтора) растягиваем на 5 мест вперёд
    for i in range(1, len(d) - 4):
        m = i + 1
        if d[i] < 0.35 and d[i - 1] >= 30 and m not in dup and max(d[i + 1:i + 4]) < 30:
            u = [out[q].astype(np.float32) for q in (i, i + 2, i + 3, i + 4)]
            for s in range(1, 4):
                x = s * 0.75
                lo = int(x)
                w = x - lo
                out[i + s] = (u[lo] * (1 - w) + u[lo + 1] * w + 0.5).astype(np.uint8)
            dup.add(m)
    # повтор прямо перед склейкой/рывком внутри куска (смешать не с чем) → 4 своих кадра растягиваем на 5 мест
    for i in range(4, len(d) - 1):
        m = i + 1
        if d[i] < 0.35 and d[i + 1] >= 30 and d[i - 1] > 0.6 and m not in dup:
            u = [out[q].astype(np.float32) for q in range(m - 4, m)]
            for s in range(1, 5):
                x = s * 0.75
                lo = min(int(x), 2)
                w = x - lo
                out[m - 4 + s] = (u[lo] * (1 - w) + u[lo + 1] * w + 0.5).astype(np.uint8)
    return out


def zoomed(fr: torch.Tensor, zz, extra: float = 1.0, blur: bool = False) -> torch.Tensor:
    z, cx, cy = zz
    if blur:                                                   # «рывок»: зум + радиальное размытие (3 зума)
        acc = 0
        for s in (0.6, 1.0, 1.4):
            zs = max(1.0, z * (1 + (extra - 1) * s))
            acc = acc + F.grid_sample(fr[None], X.grid(H, W, zs, cx, cy, False, fr.dtype), mode="bilinear",
                                      padding_mode="border", align_corners=False)[0]
        return acc / 3
    z = z * extra
    if z <= 1.001:
        return fr
    return F.grid_sample(fr[None], X.grid(H, W, z, cx, cy, False, fr.dtype), mode="bilinear",
                         padding_mode="border", align_corners=False)[0]


def build_audio(spec: dict, segs, events, dur: float, dest: Path, cues, runner=None) -> None:
    """segs: (серия, a_f, b_f, хвост, t_вых) голоса; events: (t, sfx-файл, громкость) + перемотка (t, 'rewind', (серия, a, b))."""
    ins, fc, vox = [], [], []
    for i, (ep, a_f, b_f, tail, t0) in enumerate(segs):
        a, d = a_f / FPS, (b_f - a_f) / FPS + tail
        ins += ["-ss", f"{a:.4f}", "-t", f"{d:.4f}", "-i", str(SEP / ep / "vocals.wav")]
        fc.append(f"[{len(ins) // 6 - 1}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.02,"
                  f"afade=t=out:st={d - 0.05:.3f}:d=0.05,adelay={int(t0 * 1000)}|{int(t0 * 1000)}[v{i}];")
        vox.append(f"[v{i}]")
    k = len(ins) // 6
    sfx = []
    for j, (t, f, vol) in enumerate(events):
        if f == "rewind":
            ep, a, d = vol
            ins += ["-ss", f"{a:.4f}", "-t", f"{d:.4f}", "-i", str(SEP / ep / "vocals.wav")]
            fc.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,areverse,atempo=2,atempo=2,atempo=1.75,"
                      f"volume=0.6,adelay={int(t * 1000)}|{int(t * 1000)}[r{j}];")
            vox.append(f"[r{j}]")
        else:
            ins += ["-i", str(f)]
            fc.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol},"
                      f"adelay={int(max(0, t) * 1000)}|{int(max(0, t) * 1000)}[s{j}];")
            sfx.append(f"[s{j}]")
        k += 1
    total = dur + CTA_D
    # голос: ровная громкость; музыка: своя, громче в первые 1,5 с, под речью приглушается (sidechain), в конце — затухание
    fc.append("".join(vox) + f"amix=inputs={len(vox)}:normalize=0:duration=longest,apad,atrim=0:{total:.3f},"
              "highpass=f=80,equalizer=f=3000:t=o:w=1.5:g=2,loudnorm=I=-16:TP=-2:LRA=7,"
              "acompressor=threshold=-22dB:ratio=3:attack=8:release=120,asplit=2[vo][sc];")
    mus = []
    for c, (t_s, t_e, mf, off, gdb, fi, fo) in enumerate(cues):      # отрезки музыки по настроению кусков
        ln = t_e - t_s
        ins += ["-stream_loop", "-1", "-ss", f"{off:.2f}", "-t", f"{ln + 0.3:.3f}", "-i", str(mf)]   # длинные (2581) — по кругу
        boost = ",volume='1+0.35*max(0,1-t/1.6)':eval=frame" if c == 0 else ""
        fc.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,loudnorm=I=-24:TP=-4,"
                  # юзер 15.12: «музыка громкая, речь перебивает — играйся с эквалайзером»: в музыке вырезана полоса голоса
                  "equalizer=f=400:t=o:w=1.4:g=-4,equalizer=f=1400:t=o:w=1.4:g=-8,equalizer=f=3200:t=o:w=1.4:g=-6,"
                  f"volume={gdb}dB{boost},atrim=0:{ln:.3f},afade=t=in:d={fi:.3f},afade=t=out:st={ln - fo:.3f}:d={fo:.3f},"
                  f"adelay={int(t_s * 1000)}|{int(t_s * 1000)}[m{c}];")
        mus.append(f"[m{c}]")
        k += 1
    fc.append("".join(mus) + f"amix=inputs={len(mus)}:normalize=0:duration=longest,apad,atrim=0:{total:.3f}[mu0];"
              "[mu0][sc]sidechaincompress=threshold=0.02:ratio=8:attack=10:release=400[mu];")
    fc.append("[vo]asplit=2[vo][vod];[mu]asplit=2[mu][mud];")          # дорожки отдельно — для замера
    fc.append("[vo][mu]" + "".join(sfx) + f"amix=inputs={2 + len(sfx)}:normalize=0:duration=first,"
              f"atrim=0:{total:.3f},loudnorm=I=-14:TP=-1.5:LRA=9[out]")
    fcf = dest.with_suffix(".txt")
    fcf.write_text("".join(fc), encoding="utf-8")
    (runner or subprocess.run)(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(fcf), "-map", "[out]",
                    "-ar", "48000", str(dest), "-map", "[vod]", "-ar", "48000", str(dest.with_name(dest.stem + "_vo.wav")),
                    "-map", "[mud]", "-ar", "48000", str(dest.with_name(dest.stem + "_mu.wav"))], check=True)


def render(key: str):
    spec, P = V[key], params(V[key])
    c2 = spec.get("c2")
    pcs = []
    for pc in spec["pieces"]:
        ep, a, b = pc[:3]
        a_f, b_f = (round(a * FPS), round(b * FPS)) if len(pc) > 4 and pc[4] == "nosnap" else snap(ep, a, b)
        if (a_f, b_f) != (round(a * FPS), round(b * FPS)):
            print(f"  {key}: {ep} {a:.2f}–{b:.2f} → {a_f / FPS:.2f}–{b_f / FPS:.2f} (склейки исходника)", flush=True)
        b_f = trim_dup_end(ep, a_f, b_f)
        pcs.append((ep, a_f, b_f, pc[3] if len(pc) > 3 else 0.0))
    # раскладка по времени: куски + вставки переходов
    starts, t = [], 0
    for i, (ep, a_f, b_f, _) in enumerate(pcs):
        tr = spec["tr"][i]
        t += GAP.get(tr[0], 0) if tr else 0
        starts.append(t)
        t += b_f - a_f
    fz = spec.get("freeze")
    n_fz = FPS if fz else 0                                   # стоп-кадр на пике 1 с (концепция «обрыв»)
    n_pieces = t
    n_main = t + n_fz
    dur = n_main / FPS
    total = dur + CTA_D
    assert total <= 30.05, (key, total)
    n_out = int(round(total * FPS))
    dest = Path(spec["dest"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    aud = dest.parent / f"_a_{key}.wav"
    vtmp = dest.parent / f"_v_{key}.mp4"
    events = [(0.0, SFX / "boom" / "impact03_294435.mp3", 0.45)]
    for i, tr in enumerate(spec["tr"]):
        if not tr:
            continue
        seam = starts[i] / FPS
        if tr[0] == "rewind":
            ep, a_f, b_f, _ = pcs[i - 1]
            g = GAP["rewind"] / FPS
            events += [(seam - g, "rewind", (ep, max(a_f / FPS, b_f / FPS - g * 7), min((b_f - a_f) / FPS, g * 7))),
                       (seam - g - 0.1, SFX / "whoosh" / "epic_478371.mp3", 0.4)]
        elif tr[0] == "whip":
            events.append((seam - 0.25, SFX / "whoosh" / "swing_487667.mp3", 0.28))
        elif tr[0] == "dip":
            events += [(seam - 0.45, SFX / "whoosh" / "cinematic_376875.mp3", 0.18),
                       (seam - 0.05, SFX / "boom" / "sub1_302682.mp3", 0.25)]
        elif tr[0] == "flash":
            events += [(seam - 0.9, SFX / "riser" / "sharp_327342.mp3", 0.3), (seam - 0.02, SFX / "boom" / "impact05_352465.mp3", 0.4)]
    if fz:
        events.append((n_pieces / FPS - 0.02, SFX / "boom" / "impact05_352465.mp3", 0.4))
    events.append((dur - 0.15, SFX / "whoosh" / "cinematic_376875.mp3", 0.35))
    FI = {None: 0.05, "whip": 0.03, "rewind": 0.05, "dip": 0.4, "flash": 0.02}           # вход новой музыки
    FO = {"whip": 0.06, "rewind": GAP["rewind"] / FPS + 0.1, "dip": 0.5, "flash": 0.05}   # уход старой к стыку
    cues = []
    for c, (pi, mf, off, gdb) in enumerate(spec["music"]):
        t_s = starts[pi] / FPS if pi else 0.0
        nxt = spec["music"][c + 1][0] if c + 1 < len(spec["music"]) else None
        t_e = starts[nxt] / FPS if nxt is not None else total
        tr_in = spec["tr"][pi][0] if spec["tr"][pi] else None
        fo = FO[spec["tr"][nxt][0]] if nxt is not None else 0.8
        cues.append((t_s, t_e, mf, off, gdb, FI[tr_in], fo))
    import threading
    aud_err = []

    def _aud():
        try:
            build_audio(spec, [(ep, a_f, b_f, tail, starts[i] / FPS) for i, (ep, a_f, b_f, tail) in enumerate(pcs)],
                        events, dur, aud, cues)
        except Exception as e:  # noqa: BLE001
            aud_err.append(e)
    th_aud = threading.Thread(target=_aud, daemon=True)
    th_aud.start()                                            # звук собирается параллельно с кадрами (×100, 16.12)
    # слои текста
    sf, spx, sy = spec["sub"]
    fsub = ImageFont.truetype(str(X.FN[sf]), spx)
    lays = []
    for i, (ep, a_f, b_f, tail) in enumerate(pcs):
        a, b, t0 = a_f / FPS, b_f / FPS + tail, starts[i] / FPS
        for x0, x1, s in SUBS[ep]:
            ws = clean(s).split()
            nch = max(1, math.ceil(len(" ".join(ws)) / 34))              # длинная реплика → куски по ~34 знака
            cuts = [round(len(ws) * q / nch) for q in range(nch + 1)]
            for q in range(nch):
                part = ws[cuts[q]:cuts[q + 1]]
                if not part:
                    continue
                y0 = x0 + (x1 - x0) * q / nch
                y1 = x0 + (x1 - x0) * (q + 1) / nch
                o0, o1 = max(y0, a), min(y1, b)
                if o1 - o0 >= 0.3:
                    lays.append(B.Layer(X.T(B.balance(" ".join(part), fsub, 740), X.FN[sf], spx), sy,
                                        t0 + o0 - a, t0 + o1 - a, fade=0.06))
    hf = X.FN[spec["font"]]
    hy = 276 if c2 else 360
    if spec.get("hook"):
        L = spec["hook"]
        lays.append(B.Layer(X.T(L, hf, X.fit(L, hf, 50 if c2 else 70)), hy, 0.0, min(3.0, starts[1] / FPS), fade=0.15))
    for i, tr in enumerate(spec["tr"]):
        if tr and tr[1]:
            s, tf = tr[1], X.FN["serif"]
            lays.append(B.Layer(X.T([s], tf, X.fit([s], tf, 60 if c2 else 84)), hy, starts[i] / FPS - 0.05,
                                min(starts[i] / FPS + 2.3, dur), fade=0.2))
    if spec.get("comment"):                                   # карточка «Reply to …'s comment» сверху (концепция c08)
        from core.comment_sticker import render_reply_sticker
        cm = spec["comment"]
        im = render_reply_sticker(cm["nick"], cm["text"], body_px=46 if not c2 else 40, column_px=600 if not c2 else 560)
        lays.append(B.Layer(im, max((hy + 40) if not c2 else hy, 222 + im.height // 2), 0.15, min(float(cm.get("until", 3.0)), starts[1] / FPS if len(starts) > 1 else dur),
                            fade=0.15))
    if fz:
        L = [fz.get("text") or "What happens next?"]
        lays.append(B.Layer(X.T(L, hf, X.fit(L, hf, 84 if c2 else 100)), 600 if c2 else 960, n_pieces / FPS, dur, fade=0.08))
    cl = [spec["title"]] + spec["cta"]
    cta = B.Layer(X.T(cl, hf, X.fit(cl, hf, 100)), 960 if c2 else 900, dur, total + 1, fade=0.25)
    slime = None
    if c2:
        slime = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-stream_loop", "-1", "-i", str(SLIME / f"{c2}.mp4"),
                                  "-vf", f"fps={FPS},scale={W}:-2,crop={W}:{H - X.TOP}:0:(ih-{H - X.TOP})/2",
                                  "-frames:v", str(n_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-map", "0:v",
                            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-an",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact",
                            "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=",
                            "-t", f"{n_out / FPS:.4f}", str(vtmp)],
                           stdin=subprocess.PIPE)
    refs, plan, k = [], [], 0
    WHITE = torch.ones(3, 1, 1, device=DEV, dtype=torch.float16)

    def emit(fr, j, zz):
        nonlocal k
        if c2:
            bot = torch.from_numpy(np.frombuffer(slime.stdout.read(W * (H - X.TOP) * 3), np.uint8)
                                   .reshape(H - X.TOP, W, 3).copy()).to(DEV).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([fr[:, X.Y0:X.Y0 + X.TOP, :], bot], 1)
        t = k / FPS
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        cta.draw(fr, t)
        plan.append((j, rows, zz))
        enc.stdin.write((fr * 255 + 0.5).clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy())
        k += 1
        if k % 150 == 0:
            X.progress(f"2365 сборка {dest.name}", k, n_out)

    last = None
    for si, (ep, a_f, b_f, _) in enumerate(pcs):
        n = b_f - a_f
        frs = piece_frames(ep, a_f, n)
        assert len(frs) == n, (ep, a_f, len(frs), n)
        tr_in = spec["tr"][si]
        tr_out = spec["tr"][si + 1] if si + 1 < len(pcs) else None
        z0, z1, c0, c1 = P["zs"][si]
        if tr_in and tr_in[0] in GAP:                         # вставка перед куском
            g = GAP[tr_in[0]]
            if tr_in[0] == "rewind":                          # перемотка прошлого куска назад (каждый 7-й кадр), к белому
                for q in range(g):
                    fr = rw[min(len(rw) - 1, q)]
                    w8 = max(0.0, (q - (g - 5)) / 4)
                    emit(fr * (1 - w8) + WHITE * w8, -1, None)
            else:                                             # тёмная пауза: последний кадр гаснет
                for q in range(g):
                    emit(floor_dark(zoomed(last, (1.0, 0.0, 0.0), 1 + 0.025 * (q + 1)) * (0.92 - 0.06 * q)), -1, None)
        for m, u8 in enumerate(frs):
            x = torch.from_numpy(u8).to(DEV).permute(2, 0, 1).half() / 255.0
            refs.append(F.interpolate(x[None].float().mean(1, keepdim=True), size=(192, 108), mode="area")[0, 0] * 255)
            fr = X.grade_t(x, P["grade"])
            pp = m / max(1, n - 1)
            zz = (z0 + (z1 - z0) * pp, c0[0] + (c1[0] - c0[0]) * pp, c0[1] + (c1[1] - c0[1]) * pp)
            j, eff = len(refs) - 1, False
            ni, no = TR_IN.get(tr_in[0], 0) if tr_in else 0, TR_OUT.get(tr_out[0], 0) if tr_out else 0
            if tr_in and m < ni:                              # вход
                p = 1 - m / ni
                eff = True
                if tr_in[0] == "whip":
                    fr = zoomed(fr, zz, 1 + 0.25 * p, blur=True)
                elif tr_in[0] in ("rewind", "flash"):
                    fr = zoomed(fr, zz)
                    fr = fr * (1 - p) + (WHITE if tr_in[0] == "rewind" else torch.tensor([0.85, 1.0, 0.85], device=DEV,
                                                                                       dtype=fr.dtype).view(3, 1, 1)) * p
                else:                                         # dip: из темноты
                    fr = floor_dark(zoomed(fr, zz) * (0.2 + 0.8 * (1 - p)))
            elif tr_out and m >= n - no:                      # выход
                p = (m - (n - no) + 1) / no
                eff = True
                if tr_out[0] == "whip":
                    fr = zoomed(fr, zz, 1 + 0.25 * p, blur=True)
                elif tr_out[0] == "flash":
                    fr = zoomed(fr, zz)
                    fr = fr * (1 - p) + torch.tensor([0.85, 1.0, 0.85], device=DEV, dtype=fr.dtype).view(3, 1, 1) * p
                else:                                         # dip: в темноту
                    fr = floor_dark(zoomed(fr, zz) * (1 - 0.78 * p))
            else:
                fr = zoomed(fr, zz)
            last = fr.clone()
            emit(fr, -1 if eff else j, None if eff else zz)
        if si + 1 < len(pcs) and spec["tr"][si + 1] and spec["tr"][si + 1][0] == "rewind":
            idx = list(range(n - 8, -1, -7))[:GAP["rewind"]]  # кадры перемотки этого куска (с тем же цветом/зумом)
            rw = []
            for q in idx:
                x = torch.from_numpy(frs[q].copy()).to(DEV).permute(2, 0, 1).half() / 255.0
                pp = q / max(1, n - 1)
                zz = (z0 + (z1 - z0) * pp, c0[0] + (c1[0] - c0[0]) * pp, c0[1] + (c1[1] - c0[1]) * pp)
                rw.append(zoomed(X.grade_t(x, P["grade"]), zz))
        del frs
    if fz:                                                    # стоп-кадр: последний кадр, медленный наезд
        base = last.clone()
        for q in range(n_fz):
            last = zoomed(base, (1.0, 0.0, 0.0), 1 + 0.045 * (q + 1) / n_fz)
            emit(last, -1, None)
    assert k == n_main, (k, n_main)
    while k < n_out:                                          # концовка: последний кадр темнеет под CTA
        t = k / FPS
        emit(last * (1 - 0.5 * min(1.0, (t - dur) / 0.3 + 1 / 9)), -1, None)
    enc.stdin.close()
    enc.wait()
    if slime:
        slime.kill()
    th_aud.join()
    if aud_err:
        raise aud_err[0]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vtmp), "-i", str(aud), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                    "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0",
                    "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)], check=True)
    vtmp.unlink(missing_ok=True)
    aud.unlink(missing_ok=True)
    ref = torch.stack(refs)
    grey = X.grade_t(ref[:, None].expand(-1, 3, -1, -1) / 255.0, P["grade"]).mean(1) * 255
    rs = np.cumsum([0] + [b_f - a_f for _, a_f, b_f, _ in pcs])
    return dest, plan, grey, bool(c2), rs


def check_out(dest: Path, ref: torch.Tensor, plan, c2: bool, rs) -> list[str]:
    """Каждый кадр ролика ближе всего к своему кадру исходника (±3 соседа того же куска) вне текста + bad_frames."""
    from core import gpu_ffmpeg as G
    sw, sh, f = 108, 192, 10
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", f"scale={sw}:{sh}:flags=area",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    out = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, sh, sw).copy()).to(DEV).float()
    errs = [] if len(out) == len(plan) else [f"кадров {len(out)} / план {len(plan)}"]
    for k, (j, rows, zz) in enumerate(plan[:len(out)]):
        if j < 0:
            continue
        si = int(np.searchsorted(rs, j, side="right") - 1)
        g = X.grid(sh, sw, *zz, False, torch.float32)
        m = torch.ones(sh, sw, device=DEV)
        for a, b in rows:
            m[max(0, a // f - 1):b // f + 1] = 0
        if c2:
            m[X.TOP // f - 1:] = 0
        if m.sum() < 400:
            continue
        jj = list(range(max(int(rs[si]), j - 3), min(int(rs[si + 1]), j + 4)))
        e = F.grid_sample(ref[jj].float()[:, None], g.expand(len(jj), -1, -1, -1), mode="bilinear",
                          padding_mode="border", align_corners=False)[:, 0]
        if c2:
            e = torch.cat([e[:, X.Y0 // f:(X.Y0 + X.TOP) // f], torch.zeros(len(jj), sh - X.TOP // f, sw, device=DEV)], 1)
        d = ((out[k][None] - e).abs() * m).sum((1, 2)) / m.sum()
        near = dict(zip(jj, d.tolist()))
        best = min(near.values())
        if near[j] > 14 or (near[j] > 3 and near[j] > 1.6 * best + 0.5):
            errs.append(f"кадр {k}: свой {j} {near[j]:.1f}, лучший {min(near, key=near.get)} {best:.1f}")
    bad = G.bad_frames(dest)

    def _src_rep(k: int) -> bool:                             # повтор есть в самом исходнике (24→30 к/с) — не наш брак
        j = plan[k][0] if k < len(plan) else -1
        return 0 < j < len(ref) and float((ref[j] - ref[j - 1]).abs().mean()) < 0.6
    bad = [k for k in bad if not _src_rep(k)]
    return errs + ([f"bad_frames {bad[:10]}"] if bad else [])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    keys = sys.argv[1:] or list(V)
    bad = 0
    for key in keys:
        with torch.no_grad():
            p, plan, ref, c2, rs = render(key)
            errs = check_out(p, ref, plan, c2, rs)
        torch.cuda.empty_cache()
        bad += bool(errs)
        print("ok" if not errs else "БРАК", p.name, f"{len(plan) / FPS:.1f}s", errs[:8], flush=True)
    X.progress("2365 готово", len(keys), len(keys))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
