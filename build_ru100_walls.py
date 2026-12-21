#!/usr/bin/env python3
"""RU neutral — 100 нейтральных русских текстволлов для СНГ (17.12, «максимально бейзик и быстро», ТТ + YouTube).
50 текстов × 2 ролика (тексты — output/_work/ru100_texts.py): списки (8 с), истории/теории (9 с), однострочники POV (6 с).
Шаблон — build_br70_walls.py.
Фон — UGC Влада (gw/gwB/fr из пула downloads/1781/pool), у каждого ролика свой клип + кроп/зум ≤1,35/зеркало;
звук — спокойные треки без Content ID (lofi/piano/acoustic/house), громкость в два прохода. Вёрстка — как 1843 (TikTok Sans,
белый с тенью, заголовок по центру, список слева), переносы по смыслу (фраза/предложение — строка).
  python build_ru100_walls.py --test   -> 6 тестов в output/_work/ru100/test
  python build_ru100_walls.py --all    -> 100 в output/ru_neutral_1_100"""
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
_ARGS = [a for a in sys.argv[1:] if a in ("--test", "--all")]
sys.argv = [sys.argv[0]]
import build_1781_drops_walls as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "ru100"
B.LAY = WORK / "layers"
OUT = ROOT / "output" / "ru_neutral_1_100"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(NOCID / f) for f in ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3",
                                   "warm_acoustic_232912.mp3", "house_538759.mp3", "house_614889.mp3", "house_618587.mp3")]

sys.path.insert(0, str(ROOT / "output" / "_work"))
from ru100_texts import LISTS, ONES, PARAS  # noqa: E402
TXT = {**LISTS, **PARAS, **ONES}
B.T = TXT
DUR = {**{k: 8.0 for k in LISTS}, **{k: 9.0 for k in PARAS}, **{k: 6.0 for k in ONES}}
PXK = {**{k: 44 for k in LISTS}, **{k: 46 for k in PARAS}, **{k: 54 for k in ONES}}

from PIL import Image, ImageDraw  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402
PITCH = 1.32
X_L, X_R = 140, 940
_lines = B.lines_of


def _draw(img, d, lines, px, y, align, font, left=X_L, width=X_R - X_L):
    for ln in lines:
        if ln:
            lw = B.A._line_width_mixed(ln, font, px, 0)
            x = left if align == "left" else int(left + (width - lw) / 2)
            B.A._draw_line_mixed(img, d, x, y, ln, font, px, 0)
        y += int(px * PITCH)
    return y


@functools.lru_cache(maxsize=None)
def layer(k: int, dy: int):
    """Слой текста k со сдвигом dy по высоте: (png, x, y). Списки — заголовок по центру, пункты слева; остальное — по центру,
    каждая строка ТЗ (\\n) с новой строки, длинные — перенос по ширине."""
    B.LAY.mkdir(parents=True, exist_ok=True)
    png = B.LAY / f"ru_t{k}_{dy}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    px = PXK[k]
    width = X_R - X_L - 20
    text = TXT[k]
    while k in ONES and px > 40 and any(len(_lines(ln, px, width)) > 1 for ln in text.split("\n")):
        px -= 2                                             # однострочник: каждая смысловая строка — в одну строку
    font = R._load_font(px)
    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if k in LISTS:
        head, *body = text.split("\n")
        y = _draw(img, d, list(_lines(head, px, width)), px, 340 + dy, "center", font)
        lines = []
        for ln in body:
            lines += list(_lines(ln, px, width - 24))
        _draw(img, d, lines, px, max(y + 100, 640 + dy), "left", font, left=X_L + 12, width=X_R - X_L - 24)
    else:
        lines = []
        for para in text.split("\n"):
            lines += [""] if not para.strip() else list(_lines(para, px, width))
        _draw(img, d, lines, px, 330 + dy, "center", font)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} (dy {dy}) вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=4, opacity=0.55, offset=(0, 2), grow=1, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


@functools.lru_cache(maxsize=None)
def track_len(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def afx(dur: float) -> str:
    return f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float, dur: float) -> str:
    """Громкость в два прохода (однопроходный loudnorm на коротком куске гуляет −11…−16)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                        f"{afx(dur)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def render(v: dict, dest: Path) -> None:
    dur = v["dur"]
    nf = int(round(dur * B.FPS))
    png, tx, ty = layer(v["k"], v["dy"])
    mus, ss = TRACKS[v["track"]], v["ss"]
    nfr = B.META[v["clip"]]["n"]
    head = f"[0:v]fps={B.FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    if nfr >= nf:
        vf = head + f",trim=end_frame={nf},setpts=PTS-STARTPTS[bg];"
    else:                                                  # короткий клип: вперёд -> назад -> вперёд
        vf = (head + ",tpad=stop_mode=clone:stop_duration=0.2,split=3[f][r][g];[r]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[rv];"
              f"[g]trim=start_frame=1,setpts=PTS-STARTPTS[f2];[f][rv][f2]concat=n=3:v=1:a=0,trim=end_frame={nf},setpts=PTS-STARTPTS[bg];")
    fc = vf + f"[bg][1:v]overlay={tx}:{ty}[v];[2:a]{afx(dur)},{loud(mus, ss, dur)},aresample=44100[a]"
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(B.SRC / v["clip"], crop=crop, resize=(B.W, B.H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.2f}", "-i", mus, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
                    "-r", str(B.FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


VLAD = ("v_gw", "v_fr")                     # только исходники Влада (gw/gwB/fr)


def rows():
    rng = random.Random(100)
    clips = [c for c, m in B.META.items() if c.startswith(VLAD) and (B.SRC / c).exists()]
    rng.shuffle(clips)
    ks = list(TXT)
    out = []
    for rep in range(2):
        order = ks[:]
        rng.shuffle(order)
        for k in order:
            i = len(out)
            dur = DUR[k]
            tr = rng.randrange(len(TRACKS))
            rep_clip = i >= len(clips)                     # клипов 93 < 100: 7 повторов — другой кроп + обратное зеркало
            v = dict(n=i, k=k, clip=clips[i % len(clips)], dur=dur, dy=(0, 70)[rep] if k not in ONES else (0, 160)[rep],
                     mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.10, -0.04), 3), track=tr,
                     ss=round(rng.uniform(5, max(6, track_len(TRACKS[tr]) - dur - 5)), 2), seed=rng.randrange(10 ** 6), **B.rand_box(rng))
            if rep_clip:
                v["mirror"] = not out[i % len(clips)]["mirror"]
            assert v["z"] <= 1.35 + 1e-6
            out.append(v)
    return out


def dest_of(v, test=False):
    if test:
        return WORK / "test" / f"ru_neutral_t{v['k']:02d}.mp4"
    return OUT / f"ru_neutral_{v['n'] + 1:03d}_1.mp4"


def main():
    test = "--test" in _ARGS
    WORK.mkdir(parents=True, exist_ok=True)
    rs = rows()
    if test:
        want = [1, 8, 14, 19, 26, 48]
        rs = [next(v for v in rs if v["k"] == k) for k in want]
    jobs = [(v, dest_of(v, test)) for v in rs]
    for _, d in jobs:
        d.parent.mkdir(parents=True, exist_ok=True)
    for k in sorted({v["k"] for v in rs}):                # все слои заранее — заодно проверка безопасной зоны
        for dy in sorted({v["dy"] for v in rs if v["k"] == k}):
            layer(k, dy)
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(lambda j: None if j[1].exists() else render(*j), jobs), 1):
            if i % 10 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} ({time.time() - t0:.0f} с)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
