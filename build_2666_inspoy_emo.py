#!/usr/bin/env python3
"""POST-2666 «инспой только инст» — 10 IG по рефу instagram.com/reels/DhNnCCAxmkL (наш ролик формата 2413: ИИ-лицо у ёлки
почти без движения 5,4 с + история 7 из ТЗ 2413 → Inspoy в руке 1,1 с).
ТЗ: «ставим больше эмоции или движения на фон и больше секунд показываем приложение; 10 шт, текст чуть менять».
  * 8 с: 4 с живая реакция — наши ИИ-девушки: фото Flow по рецепту 18.12 + Veo с двумя моментами эмоции
    (output/_work/2666/flow/PROMPTS_video_v3.md; юзер: «иишкой надо») → 4 с Inspoy в руке (клиентские записи
    inspoy_what/px, куски с образами на экране);
  * текст — история 7 (реф) в 10 слегка изменённых вариантах, над головой как в рефе, глаза не закрываем; на весь ролик;
  * звук — рождественский трек TikTok (как IG в 2613), сильная доля на переходе к телефону.
  python build_2666_inspoy_emo.py --test     (ролики 1–4 = тесты)
  python build_2666_inspoy_emo.py --batch    (все 10)
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
import build_1812_walls as B  # noqa: E402
import build_2613_inspoy_xmas2 as X  # noqa: E402

G = B.G
ID = "2666"
FPS, W, H = 30, 1080, 1920
DUR, FDUR = 8.0, 4.0
NF, NF_FACE = int(DUR * FPS), int(FDUR * FPS)
WORK = ROOT / "output" / "_work" / ID
PX = ROOT / "downloads" / "2666" / "px"        # Veo 720×1280, 24→30 к/с (make_px.py)
ANA = WORK / "analyze.json"                     # рот/веки/края лица по кадрам (analyze.py, 24 к/с)
N = 10
ZMAX = 1.35
EYE_GAP = 40                      # низ текста выше верхнего века на столько (глаза видны всегда)

# (клип, начало окна 4 с, что происходит) — окна по листам 4 к/с (sheets/veo_*.jpg); порядок = ролики 1…10
FACES = [("B1", 0.4, "удивление → рука к волосам → ухмылка в сторону"),
         ("B2", 3.9, "закатывает глаза к потолку → смеётся"),
         ("B5", 0.6, "удивление → рука к уху → круглые глаза"),
         ("B6", 3.5, "смеётся, ладонь к лицу → улыбка в камеру"),
         ("B4", 0.3, "«о!» → рука в волосы → смех"),
         ("B7", 0.0, "моргает, не верит → ладонь к лицу → смех"),
         ("B8", 0.5, "удивление → рука в волосы → смех"),
         ("B5", 3.9, "круглые глаза «ты серьёзно?»"),
         ("B1", 3.9, "глаза к потолку, понимающая улыбка"),
         ("B6", 0.3, "оглядывается на маму → смеётся")]

TEXTS = {
    1: "my boyfriend broke up with me on sunday and his mom just texted “you’re still coming for christmas though, right?” "
       "i thought she was just being nice. then she asked if i was still wearing the outfit we picked on Inspoy because "
       "she’d bought earrings to match it. i said it might be awkward for him and she said “oh, he’s coming on the 26th. "
       "i moved him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the earrings?",
    2: "my boyfriend dumped me on monday and his mom just texted “you’re still coming for christmas, right?” i thought she "
       "was being polite. then she asked if i was still wearing the outfit we put together on Inspoy because she bought a "
       "necklace to go with it. i told her it might be weird for him and she goes “oh, he’s coming on the 27th. i moved "
       "him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the necklace?",
    3: "my boyfriend broke up with me a week before christmas and his mom just texted “you’re still coming though, right?” "
       "i thought she was being polite. then she asked if i was still wearing the outfit we picked on Inspoy because "
       "she’d bought earrings to go with it. i told her it might be awkward for him and she said “don’t worry, he’s coming "
       "on the 26th. i moved him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over with the earrings?",
    4: "my boyfriend broke up with me on monday and his mom texted me this morning “you’re still coming for christmas "
       "though, right?” i figured she was being polite. then she asked if i was still wearing the outfit we picked on "
       "Inspoy because she’d bought a bag to go with it. i told her it might be awkward for him and she said “oh, he’s "
       "coming on the 26th. i moved him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the bag?",
    5: "my boyfriend broke up with me on tuesday and his mom just texted “you’re still coming for christmas dinner though, "
       "right?” i thought she was being polite. then she asked if i was still wearing the outfit we picked out on Inspoy "
       "because she’d bought earrings to go with it. i told her it might be awkward for him and she said “oh, he’s coming "
       "on the 26th instead. i moved him.” SHE MOVED HER OWN SON. do i go or ask her to come over and bring the earrings?",
    6: "my boyfriend broke up with me on monday and his mom just texted “you’re still coming for christmas though, right?” "
       "i thought she was being polite. then she asked if i was still wearing the outfit we chose on Inspoy because she’d "
       "bought a scarf to go with it. i told her it might be awkward for him and she said “oh, he’s coming on the 26th. i "
       "moved him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the scarf?",
    7: "my boyfriend broke up with me on friday and his mom just texted “you’re still coming for christmas though, right?” "
       "i assumed she was being polite. then she asked if i was still wearing the outfit we picked on Inspoy because she’d "
       "already bought earrings to go with it. i told her it might be awkward for him and she said “oh, he’s coming on the "
       "26th. i moved him.” SHE MOVED HER OWN SON. should i go to dinner or ask her to come over and bring the earrings?",
    8: "my boyfriend broke up with me on monday and his mom just texted “you’re still coming for christmas though, right??” "
       "i thought she was being polite. then she asked if i was still wearing the outfit we found on Inspoy because she’d "
       "bought matching earrings for me. i said it might be awkward for him and she said “oh, he’s coming on the 26th. i "
       "moved him.” SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the earrings?",
    9: "my boyfriend broke up with me on monday. his mom just texted “you’re still coming for christmas though, right?” i "
       "thought she was being polite. then she asked if i was still wearing the outfit we picked on Inspoy because she’d "
       "bought a bracelet to go with it. i told her it might be awkward for him and she said “oh, he’s coming on the 27th "
       "now. i moved him.” SHE MOVED HER OWN SON. do i go to dinner or invite her over and ask her to bring the bracelet?",
    10: "my boyfriend broke up with me on monday and his mom just texted “you’re still coming for christmas, right?” i "
        "honestly thought she was being polite. then she asked if i was still wearing the outfit we picked on Inspoy "
        "because she’d bought earrings to go with it. i told her it might be awkward for him and she said “oh, he’s coming "
        "on the 26th. i moved him.” SHE MOVED HER OWN SON. do i go to dinner or just ask her to come over and bring the earrings?",
}
_texts = B.texts
B.texts = lambda pid: TEXTS if pid == ID else _texts(pid)


_ANA: dict = {}


def eyes(clip: str, t0: float) -> dict:
    """Верх век / края лица в окне [t0, t0+4 с] (кадры 24 к/с из analyze.json, координаты 1080×1920)."""
    if not _ANA:
        _ANA.update(json.loads(ANA.read_text(encoding="utf-8")))
    a = _ANA[clip]
    i0, i1 = int(t0 * 24), min(a["nf"], int((t0 + FDUR) * 24) + 1)
    sl = lambda key: [x for x in a[key][i0:i1] if x is not None]
    eye, le, ri = sl("eye"), sl("left"), sl("right")
    return dict(eye=min(eye), left=float(np.percentile(le, 3)), right=float(np.percentile(ri, 97)))


def face_box(rng: random.Random, clip: str, t0: float, z: float) -> dict:
    """Окно кропа: прижато к верху (лицо уходит ниже — над ним место тексту), по x лицо целиком в кадре."""
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    e = eyes(clip, t0)
    y0 = int(rng.uniform(0, min(H - h, 24))) // 2 * 2
    lo, hi = max(0, int(e["right"] + 30 - w)), min(W - w, int(e["left"] - 30))
    x0 = int(rng.uniform(lo, hi) if hi > lo else (W - w) / 2) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def room(clip: str, t0: float, b: dict) -> int:
    return int((eyes(clip, t0)["eye"] - b["y0"]) * b["z"] - EYE_GAP - B.TXT_Y0)


def variant(rng: random.Random, n: int, use: dict, style: str | None = None) -> dict:
    clip, t0, _ = FACES[n % len(FACES)]
    k = n + 1
    style = style or ("outline" if n % 2 == 0 else "shadow")
    # самый слабый зум, при котором текст влезает кеглем ≥ 38 (в рефе лицо с плечами и комнатой, а не во весь кадр)
    best = None
    for z in [1.06, 1.1, 1.14, 1.18, 1.22, 1.26, 1.3, ZMAX]:
        b = face_box(rng, clip, t0, z)
        px, ls = B.fit(TEXTS[k], room(clip, t0, b), style)
        if px >= 38:
            best = (px, b, ls)
            break
        if best is None or px > best[0]:
            best = (px, b, ls)
    px, box, ls = best
    if not px:
        raise RuntimeError(f"текст {k} не влезает над глазами ({clip})")
    rm = room(clip, t0, box)
    ty = int(B.TXT_Y0 + max(0, rm - len(ls) * B.adv(px)) * rng.uniform(0, 0.3))
    v = dict(pid=ID, plat="IG", n=n, k=k, face=clip, t0=t0, box=box, mirror=rng.random() < 0.5,
             style=style, px=px, ty=ty, sat=round(rng.uniform(0.95, 1.06), 3), con=round(rng.uniform(0.98, 1.05), 3),
             dim=round(rng.uniform(0.9, 0.96), 3), track=str(X.XMAS))
    a = hand_window(rng, use)
    v["app"] = a
    v["ss"] = round(rng.choice(X.xmas_hooks()) - FDUR, 2)
    assert v["box"]["z"] <= ZMAX + 1e-6 and a["z"] <= 1.35 + 1e-6
    return v


def hand_window(rng: random.Random, use: dict) -> dict:
    n = NF - NF_FACE
    for name, lo, hi, cy, z0, z1 in sorted(X.HANDS, key=lambda q: use.get(q[0] + str(q[1]), 0) + rng.random() * 1.5):
        d = X.hand_diffs(name)
        cands = [t for t in range(int(lo * FPS), int(hi * FPS) - n + 1) if X.window_ok(d, t, n)]
        if cands:
            use[name + str(lo)] = use.get(name + str(lo), 0) + 1
            return dict(clip=name, t0=round(rng.choice(cands) / FPS, 3), **B.rand_box(rng, rng.uniform(z0, z1), cy, 0.02))
    raise RuntimeError("нет окна телефона")


def render(v: dict, dest: Path) -> None:
    png, tx, ty = B.layer(ID, v)
    b, a = v["box"], v["app"]
    ev = lambda x: int(round(x * 2 / 3)) // 2 * 2                    # окно 1080-координат → 720p-заготовка
    ins = G.gpu_input(PX / f"{v['face']}.mp4", crop=(ev(b["x0"]), ev(b["y0"]), ev(b["w"]), ev(b["h"])), resize=(W, H),
                      ss=v["t0"])
    fc = [f"[0:v]fps={FPS},trim=end_frame={NF_FACE},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},format=yuv420p,"
          f"lutyuv=y='(val-16)*{v['dim']:.3f}+16',eq=saturation={v['sat']}:contrast={v['con']},setsar=1[f]"]
    ins += G.gpu_input(B.APPDIR / f"{a['clip']}.mp4", crop=(a["x0"], a["y0"], a["w"], a["h"]), resize=(W, H), ss=a["t0"])
    fc.append(f"[1:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={NF - NF_FACE},setpts=PTS-STARTPTS,"
              f"eq=saturation={v['sat']},setsar=1,format=yuv420p[ap];[f][ap]concat=n=2:v=1:a=0[fa]")
    ins += ["-i", str(png)]
    fc.append(f"[fa][2:v]overlay={tx}:{ty}[v]")
    fc.append(f"[3:a]{B.afx(DUR)},{B.loud(v['track'], v['ss'], DUR)},aresample=44100[a]")
    tmp = WORK / "tmp" / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"], "-filter_complex",
                        ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC,
                        "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {type(e).__name__}") from e
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(",") or 0)
    bad, gp = B.checks(tmp)
    if got != NF or bad or gp > 25:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} / плохие {bad[:5]} / зелёные точки {gp}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp.replace(dest)


def out_path(v: dict) -> Path:
    return ROOT / "output" / f"{ID}_inspoy_IG_{N}" / f"{ID}_inspoy_ig_{v['n'] + 1:03d}_1.mp4"


def plan() -> list[dict]:
    rng = random.Random(266610)
    use: dict = {}
    return [variant(rng, i, use) for i in range(N)]


def run(rows: list[dict], dest_fn) -> None:
    def one(v):
        for att in range(4):
            try:
                render(v, dest_fn(v))
                return v
            except RuntimeError as e:
                print("пересборка", v["n"] + 1, str(e)[-160:], flush=True)
                v = dict(v, app=hand_window(random.Random(time.time_ns()), {}))
        raise RuntimeError(f"ролик {v['n'] + 1} не собрался")

    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for v in ex.map(one, rows):
            print(dest_fn(v).name, f"| {v['face']} кегль {v['px']} зум {v['box']['z']} | телефон {v['app']['clip']} "
                  f"{v['app']['t0']} | муз {v['ss']}", flush=True)
    print(f"готово за {time.time() - t0:.0f} с", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    rows = plan()
    if a.test:
        out = WORK / "test"
        run(rows[:4], lambda v: out / f"{ID}_t{v['n'] + 1}_{v['face']}_{v['app']['clip']}.mp4")
    elif a.batch:
        run([v for v in rows if not out_path(v).exists()], out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
