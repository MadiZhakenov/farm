#!/usr/bin/env python3
"""POST-2583 June's Journey — 10 рилсов для IG: ИИ-бабушка (Veo, кадр 1) → игра (кадр 2), 7 с.

ТЗ: «10 рилсов … где на первом кадре будет бабушка ИИ генерация! а на втором кадре уже игра», музыка в инсту —
рождественский тренд TikTok. Формат и сборка — как 2385/2583 YT (build_2385_jj_face.render): стена текста истории
снизу (лицо бабушки сверху открыто), кадр 2 — Kristie из-за плеча, на телефоне June's Journey. Звук — «Last Christmas»
(трендовый звук рефа 2562), у каждого рилса свой кусок песни.

  python build_2583_granny.py          → заготовки бабушек 1080p 30 к/с + 10 рилсов в output/2583_junes_journey_IG_10
  python build_2583_granny.py yt       → вторые 10 (другие пары, лицензия) в output/2583_junes_journey_YT_10
"""
from __future__ import annotations

import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2385_jj_face as J  # noqa: E402

B = J.B
J.DUR, J.NF = 7.0, int(7.0 * J.FPS)
B.DUR = J.DUR
B.AFX = f"atrim=0:{J.DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.3,afade=t=out:st={J.DUR - 0.7}:d=0.7"
MUS = ROOT / "downloads" / "2583" / "music" / "last_christmas_ref.wav"
LICENSED = list(J.M.TRACKS)                                  # лицензия без Content ID (как 2385/2583 YT)
J.M.TRACKS = [str(MUS)]
DL = ROOT / "downloads" / "2583"
PROXY = DL / "granny"
OUT = ROOT / "output" / "2583_junes_journey_IG_10"

# бабушки Veo: файл, начало окна (после реакции без открытого рта/скачков — проверено покадрово), длина кадра 1
GR = {"glasses": (DL / "dl25" / "Woman_smiling_over_glasses_30f983cf.mp4", 0.60, 3.0),
      "kitchen": (DL / "dl26" / "Woman_playing_phone_game_a0b490ca.mp4", 0.40, 3.0),
      "shh": (DL / "dl26" / "Woman_playing_game_on_phone_a41cc609.mp4", 1.76, 2.9),     # рот открыт 1.5–1.7 с
      "armchair": (DL / "dl26" / "Woman_plays_phone_game_643c93c8.mp4", 0.30, 3.0),
      "lights": (DL / "dl26" / "Woman_playing_phone_game_d87c54c0.mp4", 0.80, 3.0),
      "cookie": (DL / "dl26" / "Woman_playing_phone_game_ac137fe9.mp4", 2.45, 3.0)}     # говорит 1.2–2.3 с
# рилс → (история ТЗ 0..7, бабушка)
REELS = [(0, "glasses"), (1, "kitchen"), (2, "shh"), (3, "armchair"), (4, "lights"),
         (5, "shh"), (6, "cookie"), (7, "armchair"), (0, "kitchen"), (3, "glasses")]
# вторые 10 (клиент 24.12: «отдельно 10 и ещё отдельно на инсту 10») — другие пары, музыка — лицензия (YT)
REELS_YT = [(0, "armchair"), (1, "cookie"), (2, "kitchen"), (3, "lights"), (4, "glasses"),
            (5, "armchair"), (6, "glasses"), (7, "kitchen"), (2, "cookie"), (5, "lights")]


def proxy(name: str) -> Path:
    """Окно бабушки → 1080×1920 30 к/с (24 → 30 интерполяцией, без повторов кадров), h264 для cuvid."""
    src, t0, seg = GR[name]
    dst = PROXY / f"{name}.mp4"
    if dst.exists():
        return dst
    PROXY.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.2f}", "-t", f"{seg + 0.6:.2f}", "-i", str(src),
                    "-vf", "minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
                           "scale=1080:1920:flags=lanczos,unsharp=5:5:0.4,format=yuv420p",
                    "-an", "-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "16", str(dst)], check=True)
    return dst


def plan(seed: int = 2583, reels=None, yt: bool = False) -> list[dict]:
    rng = random.Random(seed)
    used: dict = {}
    rows = []
    mss = [round(x, 1) for x in rng.sample([0.0, 1.2, 2.4, 3.6, 4.8, 6.0, 7.2, 8.4, 9.6, 10.8, 11.9], 10)]
    for n, (k, g) in enumerate(reels or REELS):
        width = rng.choice(B.WIDTHS["stroke"])
        sa = GR[g][2]
        seg = (sa, round(J.DUR - sa, 2))
        ok = []
        for w in [w for w in B.GRAN if B.SIDE[w[0]] == "bottom"]:      # текст снизу: лицо бабушки сверху открыто
            if w[3] - w[2] < seg[1] + 0.3:
                continue
            pl = B.place(w[4], J.HALF, "bottom", B.wall_frac(k, "bottom", width, "stroke"), 1.0, 1.3, rng)
            if pl[2]:
                ok.append((w, pl))
        assert ok, f"нет кадра игры мимо текста {k}"
        w, (z2, y2, _, pos) = min(ok, key=lambda x: used.get(x[0][1], 0) + rng.random())
        used[w[1]] = used.get(w[1], 0) + 1
        t2 = round(rng.uniform(w[2], w[3] - seg[1] - 0.2), 2)
        z1 = round(rng.uniform(1.0, 1.06), 3)
        assert max(z1, z2) <= 1.35
        rows.append(dict(plat="IG", n=n, k=k, width=width, side="bottom", seg=seg, granny=g,
                         face=dict(clip=str(proxy(g)), t=0.0, z=z1, yoff=0),
                         play=dict(clip=B.clip(w[1]).name, t=t2, z=z2, yoff=y2, pos=pos, push=False),
                         grade=rng.choice(["warm", "neutral"]) if yt else "warm", track=(n % len(LICENSED)) if yt else 0,
                         mss=mss[n] if not yt else round(rng.uniform(3.0, 40.0), 1), mirror=rng.random() < (0.6 if yt else 0.3)))
    return rows


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(proxy, GR))
    yt = "yt" in sys.argv[1:]
    if yt:
        J.M.TRACKS = LICENSED
        rows, out, tag = plan(seed=25831, reels=REELS_YT, yt=True), OUT.with_name("2583_junes_journey_YT_10"), "yt10"
    else:
        rows, out, tag = plan(), OUT, "ig"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"2583_jj_{tag}_{v['n'] + 1:02d}.mp4") for v in rows]
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda j: J.render(*j), jobs))
    for v, d in jobs:
        print(d.name, "история", v["k"] + 1, v["granny"], "→", v["play"]["clip"][10:14], "z", v["play"]["z"], "муз", v["mss"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
