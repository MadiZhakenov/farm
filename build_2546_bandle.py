#!/usr/bin/env python3
"""POST-2546 Bandle — «дублируем 20+500+800»: ролик-образец (TikTok @vqpamariannakyla6 7720644654282165535) — наш 2125/2358
«лицо + игра» 6 с (хук «wdym there's a game that gives you the drums…», Alex + Marinna → Bandle 1-й слой Drums + Bass).
20 IG + 500 TT + 800 YT, одна папка на платформу: 2546_bandle_{TT_500,YT_800,IG_20}.

Формула 2125 та же (лицо 2,3–3 с → Bandle 1-й слой, песня игры с первого кадра, 26 хуков ТЗ, «btw the game is called
Bandle»). Третья вариация (после 2125 и 2358):
  * белых плашек под текстом больше нет (юзер 18.12) — и хук, и «btw…» без плашки:
    стиль outline (белый + чёрная обводка + мягкая тень) или shadow (белый без обводки, тень сильнее), по очереди;
  * своё зерно сочетаний хук × лицо × раунд × зум.
  python build_2546_bandle.py --test            → output/_work/2546/test (6 роликов)
  python build_2546_bandle.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2358_bandle as S  # noqa: E402  (ставит B.layer по стилю потока)
import build_2125_bandle as B  # noqa: E402
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2546"
WORK = ROOT / "output" / "_work" / ID
B.COUNTS = {"TT": 500, "YT": 800, "IG": 20}
_tl = S._tl


def plain_layer(text: str, y_top: int, px: int | None, stroke: int, sh_op: float, tag: str):
    """Текст без плашки: белый, обводка stroke (0 — без неё), тень. Те же строки ТЗ и кегль, что у 2125."""
    px = px or B.fit_px(text)
    if text == B.BTW:                                      # «btw…» ставится в render по просвету рядов (y ≥ 900); рисуем там же
        y_top = 1000
    key = hashlib.md5(f"{text}|{y_top}|{px}|{tag}".encode()).hexdigest()[:12]
    png = B.LAY / f"{tag}_{key}.png"
    meta = png.with_suffix(".json")
    if png.exists() and meta.exists():
        m = json.loads(meta.read_text())
        return png, m["x"], m["y"], m["bottom"]
    B.LAY.mkdir(parents=True, exist_ok=True)
    font = B.font(px)
    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh = round(px * 1.24)
    y = y_top + round(px * 0.17)
    for ln in B.lines_of(text):
        w = A._line_width_mixed(ln, font, px, stroke)
        A._draw_line_mixed(img, d, int((B.W - w) / 2), y, ln, font, px, stroke)
        y += lh
    bottom = y + round(px * 0.17)
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad} — {text[:40]}")
    img = add_shadow(img, blur=7 if stroke == 0 else 6, opacity=sh_op, offset=(0, 3), grow=3 if stroke == 0 else 2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_suffix(f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        meta.write_text(json.dumps(dict(x=x0, y=y0, bottom=bottom, px=px)))
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0, bottom


def layer(text: str, y_top: int, px: int | None = None):
    if getattr(_tl, "style", "outline") == "shadow":
        return plain_layer(text, y_top, px, 0, 0.85, "s46")
    return plain_layer(text, y_top, px, S.STROKE, 0.5, "o46")


B.layer = layer


def rows() -> list[dict]:
    out = B.plan(seed=2546)
    for v in out:
        v["style"] = "shadow" if (v["n"] + (1 if v["plat"] == "YT" else 0)) % 2 else "outline"
    return out


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_bandle_{pl}_{B.COUNTS[pl]}" / f"{ID}_bandle_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def prep_layers() -> None:
    for sty in ("outline", "shadow"):
        _tl.style = sty
        for t in B.HOOKS:
            for y in B.TEXT_Y:
                layer(t, y)
        layer(B.BTW, 0, px=B.BTW_PX)


def make(v: dict, dest: Path) -> None:
    _tl.style = v["style"]
    for _att in range(3):
        B.render(v, dest)
        bad = G.bad_frames(dest)
        if not bad:
            return
        dest.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: плохие кадры {bad[:8]}")


def test(n: int = 6) -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rr = rows()
    prep_layers()
    pick, seen = [], set()
    for v in rr:                                           # разные хуки, оба стиля, все платформы
        if v["k"] in seen or v["plat"] == "IG" and any(p["plat"] == "IG" for p in pick):
            continue
        if sum(p["style"] == v["style"] for p in pick) >= n // 2:
            continue
        seen.add(v["k"])
        pick.append(v)
        if len(pick) == n:
            break

    def one(v):
        dest = out / f"{ID}_{v['plat'].lower()}{v['n'] + 1:03d}_{v['style']}_{v['folder']}.mp4"
        make(v, dest)
        return dest
    with ThreadPoolExecutor(3) as ex:
        files = list(ex.map(one, pick))
    for f in files:
        print(f.name, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rr = rows()
    prep_layers()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_bandle.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            make(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Bandle (дубль 2125): сборка", len(list(cl.d.glob("*.done"))), len(rr))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr[::-1] if reverse else rr))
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
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
