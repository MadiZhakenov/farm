#!/usr/bin/env python3
"""POST-2358 Bandle — повтор ТЗ 2125 «лицо + игра» (14.12; ролик-образец YouTube nguMG0wBYh0 = наш 2125), 6 с.
1000 TT + 1000 YT, без тестов (юзер), в ночную очередь. NAS кусками по 200: 2358_bandle_{TT,YT}_200_p1…p5.

Формула 2125 та же (лицо Alex/Marinna 2,3–3 с → Bandle 1-й слой, песня игры с первого кадра, 26 хуков ТЗ стеной,
«btw the game is called Bandle»). Новая вариация (повторное ТЗ — не копия видео):
  * новый набор сочетаний хук × лицо × раунд × зум (своё зерно);
  * текст в двух стилях по очереди: TikTok classic (чёрный на белой плашке, как 2125) и белый с чёрной обводкой
    без плашки.
  python build_2358_bandle.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2125_bandle as B  # noqa: E402
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2358"
WORK = ROOT / "output" / "_work" / ID
B.COUNTS = {"TT": 1000, "YT": 1000, "IG": 0}
CHUNK = 200
STROKE = 4
_tl = threading.local()


def outline_layer(text: str, y_top: int, px: int | None = None) -> tuple[Path, int, int, int]:
    """Белый текст с чёрной обводкой и мягкой тенью, те же строки ТЗ (перенос по смыслу) и тот же кегль."""
    px = px or B.fit_px(text)
    key = hashlib.md5(f"{text}|{y_top}|{px}|outline1".encode()).hexdigest()[:12]
    png = B.LAY / f"o_{key}.png"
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
        w = A._line_width_mixed(ln, font, px, STROKE)
        A._draw_line_mixed(img, d, int((B.W - w) / 2), y, ln, font, px, STROKE)
        y += lh
    bottom = y + round(px * 0.17)
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad} — {text[:40]}")
    img = add_shadow(img, blur=6, opacity=0.5, offset=(0, 3), grow=2, pad=0)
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


_box_layer = B.layer


def layer(text: str, y_top: int, px: int | None = None):
    """Стиль текста — по ролику (поток собирает один ролик за раз); «btw…» всегда плашкой."""
    if getattr(_tl, "style", "box") == "outline" and text != B.BTW:
        return outline_layer(text, y_top, px)
    return _box_layer(text, y_top, px)


B.layer = layer


def rows() -> list[dict]:
    out = B.plan(seed=2358)
    for v in out:
        v["style"] = "outline" if (v["n"] + (1 if v["plat"] == "YT" else 0)) % 2 else "box"
    return out


def out_path(v: dict) -> Path:
    k = v["n"] // CHUNK
    return (ROOT / "output" / f"{ID}_bandle_{v['plat']}_{CHUNK}_p{k + 1}" /
            f"{ID}_bandle_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4")


def prep_layers() -> None:
    for t in B.HOOKS:
        for y in B.TEXT_Y:
            _box_layer(t, y)
            outline_layer(t, y)
    _box_layer(B.BTW, 0, px=B.BTW_PX)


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
        _tl.style = v["style"]
        try:
            B.render(v, dest)
            bad = G.bad_frames(dest)
            if bad:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"плохие кадры {bad[:8]}")
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Bandle (повтор 2125): сборка", len(list(cl.d.glob("*.done"))), len(rr))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr[::-1] if reverse else rr))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def smoke(n: int = 4) -> int:
    """Проверка без показа юзеру: 2 ролика каждого стиля → output/_work/2358/smoke + лист кадров."""
    out = WORK / "smoke"
    out.mkdir(parents=True, exist_ok=True)
    rr = rows()
    prep_layers()
    pick = [v for v in rr if v["style"] == "box"][:n // 2] + [v for v in rr if v["style"] == "outline"][:n // 2]

    def one(v):
        _tl.style = v["style"]
        dest = out / f"{ID}_{v['style']}_{v['plat'].lower()}_{v['n'] + 1:04d}.mp4"
        B.render(v, dest)
        return dest
    with ThreadPoolExecutor(4) as ex:
        files = list(ex.map(one, pick))
    B.sheet(files, (1.0, 2.0, 3.5, 5.5), out / "sheet.jpg")
    for f in files:
        print(f.name, "bad:", G.bad_frames(f), flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        return smoke()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
