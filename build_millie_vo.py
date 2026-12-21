#!/usr/bin/env python3
"""Millie Moon — 100 видео под озвучку ElevenLabs (юзер 27.11: один голос Amelia, 20 текстов VO_SCRIPTS_ElevenLabs.md).
20 озвучек (downloads/millie_moon/vo/vo_NN.wav, нарезаны из одного файла по словам) × 5 разных монтажей = 100.

Монтаж: кадры по смыслу слов (owl → сова, wipes → салфетки, storybooks → книжки, box → коробка, dog → собака, остальное —
торт/распаковка/вручение); говорящие лица креаторов не берём (губы не совпадут с озвучкой); склейки на стыках фраз,
каждый кусок внутри одной сцены исходника (scenes.json — без «25-го кадра»). Субтитры по словам снизу (нативные плашки),
тихая спокойная музыка под голос. 9:16, 30 к/с.

  python build_millie_vo.py --test          → output/_work/millie/vo_test (5 роликов) + лист
  python build_millie_vo.py --batch         → output/millie_moon_VO_100
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_millie_v2 as V  # noqa: E402  (tt_layer — нативные плашки с эмодзи; in_scene)
import build_millie as M  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

VO = ROOT / "downloads" / "millie_moon" / "vo"
W, H, FPS = 1080, 1920, 30
SUB_CY = 1330
MUS = [M.MUSIC["piano"], M.MUSIC["acoustic"], M.MUSIC["autumn"], M.MUSIC["jazz"]]

# библиотека кадров по смыслу: (клип, с, по) — без крупных говорящих лиц (по листам sheets/all_*.jpg)
LIB = {
    "cake": [("v05", 0, 5.2), ("v14", 0, 10.2), ("v16", 0, 8.5), ("v17", 0, 4.1), ("v19", 2.0, 3.5), ("v20", 6.3, 9.4),
             ("v15", 38.0, 44.4), ("v28", 12.0, 14.5), ("v02", 8.0, 10.0), ("v13", 6.8, 8.1)],
    "owl": [("v08", 0, 4.3), ("v12", 2.6, 4.3), ("v15", 23.5, 27.5), ("v18", 7.7, 10.1), ("v02", 4.0, 6.0), ("v13", 11.0, 12.4)],
    "wipes": [("v07", 0, 3.0), ("v12", 4.3, 6.0), ("v13", 9.7, 11.0)],
    "books": [("v06", 0, 3.9), ("v12", 6.0, 7.2), ("v02", 6.0, 8.0)],
    "box": [("v04", 0, 2.3), ("v10", 0, 7.5), ("v11", 0, 4.1), ("v03", 0, 5.2), ("v20", 0, 2.3), ("v13", 4.9, 6.8)],
    "gift": [("v09", 0, 3.7), ("v09", 5.9, 7.7), ("v09", 7.8, 10.3), ("v03", 0, 5.2)],
    "dog": [("v18", 0, 4.0)],
    "unbox": [("v19", 3.5, 8.5), ("v20", 9.4, 16.1), ("v12", 1.4, 2.6), ("v15", 2.0, 22.0)],
}
KEY = [("dog", r"\bdog|buddy"), ("owl", r"\bowl"), ("wipes", r"\bwipes"), ("books", r"storybook|books"),
       ("box", r"\bbox|registry|cost|\$|99|ninety"), ("gift", r"walked in|showed up|send|friend|gift guide|aunt|partner|brought it"),
       ("unbox", r"open|unbox|inside|look closer"), ("cake", r"cake|tier|diaper|onesie|dessert|slice")]
GENERIC = ["cake", "unbox", "gift", "cake", "box"]


def vo_words(i: int) -> list:
    """Слова озвучки i с таймингом от её начала (из распознавания исходного файла)."""
    seg = json.loads((VO / "segments.json").read_text())[str(i)]
    s0 = 139.5 if i == 17 else seg[0]
    allw = json.loads((VO / "amelia_words.json").read_text())
    ws = [[round(a - s0, 2), round(b - s0, 2), t] for a, b, t in allw if a >= s0 - 0.02 and b <= seg[1] + 0.05]
    out = []
    for w in ws:                                            # «mother-in» + «-law» → одно слово
        if out and w[2].startswith("-"):
            out[-1] = [out[-1][0], w[1], out[-1][2] + w[2]]
        else:
            out.append(w)
    if i == 17 and out and out[0][2].lower().startswith("registry"):
        out[0][2] = "The " + out[0][2].lower()               # «The» склеилось с прочитанным номером «17.»
        out[0][0] = 0.0
    return out


def vo_dur(i: int) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(VO / f"vo_{i:02d}.wav")], capture_output=True, text=True).stdout)


def chunks(words: list, maxw: int = 3) -> list:
    """Субтитры: по 1–3 слова, рвём на знаках препинания (по смыслу)."""
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= maxw or re.search(r"[.,?!]$", w[2]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [(c[0][0], c[-1][1], " ".join(x[2] for x in c)) for c in out]


def plan_shots(i: int, rng: random.Random) -> list:
    """Нарезка по фразам: кусок 1.0–2.4 с, тема куска — по словам внутри него."""
    words, dur = vo_words(i), vo_dur(i) + 0.4
    cuts = [0.0]
    for c0, c1, _ in chunks(words, 4):
        if c1 - cuts[-1] >= 1.0 + rng.random() * 0.6 and dur - c1 > 0.9:
            cuts.append(round(c1, 2))
    cuts.append(round(dur, 2))
    shots, used, g = [], set(), rng.randrange(len(GENERIC))
    for a, b in zip(cuts, cuts[1:]):
        txt = " ".join(w[2] for w in words if a - 0.1 <= w[0] < b).lower()
        theme = next((k for k, rx in KEY if re.search(rx, txt)), None)
        if theme is None:
            theme, g = GENERIC[g % len(GENERIC)], g + 1
        if b == cuts[-1] and theme not in ("owl", "dog"):
            theme = "cake"                                   # финал — целый торт (бриф)
        if i == 13:                                          # «Wait for the owl… there he is» — сова появляется в конце
            theme = "cake" if a == 0 else "owl"
        d = round(b - a, 2)
        # окно = кусок сцены исходника целиком (без склеек автора внутри; «25-й кадр»), не короче куска
        def fits(c):
            sc = V.SCENES[c[0]]
            e = [0.0] + sc["cuts"] + [sc["dur"]]
            return [(max(x + 0.05, c[1]), min(y - 0.05, c[2])) for x, y in zip(e, e[1:])
                    if min(y - 0.05, c[2]) - max(x + 0.05, c[1]) >= d + 0.05]
        cand = [c for c in LIB[theme] if (c[0], c[1]) not in used and fits(c)] or                [c for c in LIB[theme] if fits(c)] or [c for c in LIB["cake"] if fits(c)]
        k, t0, t1 = rng.choice(cand)
        used.add((k, t0))
        s0, s1 = rng.choice(fits((k, t0, t1)))
        st = round(rng.uniform(s0, s1 - d), 2)
        z = rng.uniform(1.0, 1.15)
        shots.append(dict(k=k, t=st, d=d, z=round(z, 3), theme=theme))
    return shots


def render(i: int, var: int, dest: Path, subs: bool = True) -> Path:
    rng = random.Random(i * 100 + var)
    shots = plan_shots(i, rng)
    dur = sum(s["d"] for s in shots)
    ins, fc, labs = [], "", ""
    for n, s in enumerate(shots):
        ins += ["-ss", f"{s['t']:.2f}", "-t", f"{s['d'] + 0.4:.2f}", "-i", str(M.clip(s["k"]))]
        cw, ch = int(W / s["z"]) // 2 * 2, int(H / s["z"]) // 2 * 2
        fc += (f"[{n}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},crop={cw}:{ch},"
               f"scale={W}:{H},setsar=1,tpad=stop_mode=clone:stop_duration=0.4,trim=end_frame={int(round(s['d'] * FPS))},"
               f"setpts=PTS-STARTPTS,format=yuv420p[s{n}];")
        labs += f"[s{n}]"
    k = len(shots)
    fc += f"{labs}concat=n={k}:v=1:a=0[bg];"
    cur = "bg"
    tmpd = M.WORK / "vo_subs"                                # служебные PNG — не в папку сдачи
    tmpd.mkdir(parents=True, exist_ok=True)
    for j, (a, b, txt) in enumerate(chunks(vo_words(i)) if subs else []):
        png = tmpd / f"{dest.stem}_{j}.png"
        V.tt_layer([txt.strip()], 62, SUB_CY).save(png)
        ins += ["-i", str(png)]
        nxt = chunks(vo_words(i))[j + 1][0] if j + 1 < len(chunks(vo_words(i))) else dur
        fc += f"[{cur}][{k + j}:v]overlay=0:0:enable='between(t,{a:.2f},{max(b, nxt) - 0.01:.2f})'[o{j}];"
        cur = f"o{j}"
    nsub = len(chunks(vo_words(i))) if subs else 0
    mus = MUS[(i + var) % len(MUS)]
    ins += ["-i", str(VO / f"vo_{i:02d}.wav"), "-ss", f"{rng.uniform(5, 30):.1f}", "-i", str(mus)]
    va, ma = k + nsub, k + nsub + 1
    fc += (f"[{cur}]null[v];[{va}:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,apad=pad_dur=1[vo];"
           f"[{ma}:a]atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,volume=0.10,afade=t=in:d=0.3,afade=t=out:st={dur - 0.6:.2f}:d=0.6,"
           f"aresample=44100[mu];[vo][mu]amix=inputs=2:duration=longest:normalize=0,atrim=0:{dur:.2f}[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                    "-t", f"{dur:.2f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(dest)],
                   check=True)
    return dest


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--nosubs", action="store_true")         # юзер 27.11: отдельная папка без субтитров
    a = ap.parse_args()
    if a.test:
        out = M.WORK / "vo_test"
        jobs = [(i, 0, out / f"millie_vo_{i:02d}_v0.mp4") for i in (3, 9, 12, 13, 17)]
    else:
        out = ROOT / "output" / ("millie_moon_VO_100_nosubs" if a.nosubs else "millie_moon_VO_100")
        jobs = [(i, v, out / f"millie_moon_vo_{(i - 1) * 5 + v + 1:03d}.mp4") for i in range(1, 21) for v in range(5)]
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        for d in ex.map(lambda j: render(*j, subs=not a.nosubs), [j for j in jobs if not j[2].exists()]):
            print(d.name, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
