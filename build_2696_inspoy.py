"""POST-2696 Inspoy (29.12): дубль 2384 «помогла ей собраться на свидание» + на слайде с приложением внизу подпись о пробном
периоде («btw there's a free trial this month»). ТЗ: 500 каруселей + 500 роликов YT + 200 роликов TT.

Кадры, тексты и вёрстка — из build_2384_inspoy.py (сдан и принят), свой сид. Разнообразие бесплатное: рассказчик, кадр 1 из 5,
кроп/наезд ≤ 1,12, лёгкий цвет. Ролики — те же слайды 9:16 (кроп из 3:4 по герою) слайд-шоу ~26 с, музыка noCID.
Всё на процессоре (PIL + x264): видеокарта занята другим проектом.

  python build_2696_inspoy.py test              → output/_work/2696/test (2 карусели, YT, TT)
  python build_2696_inspoy.py batch [--procs N] → output/2696_inspoy_carousel_500, _YT_500, _TT_200
"""
from __future__ import annotations

import core.qos  # noqa: F401  — не только малые ядра
import json
import random
import subprocess
import sys
import time
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

import build_2384_inspoy as B
from core import gpu_ffmpeg as G
from core.gpu_slots import gpu_slot
from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
ID = "2696"
WORK = ROOT / "output" / "_work" / ID
NAME = f"{ID}_inspoy"
CAR_N, VIDS = 500, (("YT", 500), ("TT", 200))
SEED = 26960
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3", "warm_acoustic_232912.mp3"]
TRIAL = [["btw there's a free trial", "this month"], ["btw they have a free trial", "this month"], ["btw it has a free trial", "this month"]]
SIZE = {"34": (1080, 1440), "916": (1080, 1920)}
CX = {1: 0.5, 2: 0.5, 3: 0.5, 4: 0.55, 5: 0.5, 6: 0.5, 7: 0.6}        # центр вертикального кропа по герою
POS = {"34": B.POS, "916": {1: ("bottom", 1500), 2: ("top", 230), 3: ("top", 230), 4: ("top", 204), 5: ("top", 230), 6: ("top", 230),
                            7: ("top", 230), 8: ("top", 405)}}
LOW = {"34": 1120, "916": 1482}                                       # низ подписи о пробном периоде: над жёлтой плашкой приложения
MAXW = {"34": 676, "916": 750}
sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


@lru_cache(300)
def layer(lines: tuple[str, ...], px: int, maxw: int):
    while px > 30 and max(B.line_w(s, px) for s in lines) > maxw:
        px -= 2
    lay = B.text_layer(list(lines), px)
    return lay, lay.getchannel("A").getbbox()


def put(img: Image.Image, fmt: str, lines: list[str], where: tuple[str, int], px: int) -> tuple:
    W, H = SIZE[fmt]
    lay, bb = layer(tuple(lines), px, MAXW[fmt])
    x = (W - lay.width) // 2
    y = where[1] - bb[1] if where[0] == "top" else where[1] - bb[3]
    box = (x + bb[0], y + bb[1], x + bb[2], y + bb[3])
    bad = check_box(W, H, box)
    assert not bad, (lines, box, bad)
    img.alpha_composite(lay, (x, y))
    return box


@lru_cache(45)
def source(n: int, k: int) -> Image.Image:
    return Image.open(B.FLOW / f"{B.POOLS[n][k]}.jpg").convert("RGB")


def photo(fmt: str, n: int, k: int, rng: random.Random) -> Image.Image:
    im = source(n, k)
    W, H = SIZE[fmt]
    z = rng.uniform(1.0, 1.012 if n == 4 else 1.12 if fmt == "34" else 1.06)   # слайд 4: подпись между «Try On» и жёлтой плашкой
    ch = im.height / z
    cw = ch * W / H
    if cw > im.width:
        cw, ch = im.width, im.width * H / W
    cx = 0.5 if fmt == "34" else CX[n]
    x0 = min(max(0, im.width * cx - cw / 2 + rng.uniform(-0.3, 0.3) * (im.width * (1 - 1 / z))), im.width - cw)
    y0 = 0 if n == 4 else (im.height - ch) * (0.5 + rng.uniform(-0.3, 0.3))
    out = im.resize((W, H), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))
    for e in (ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color):
        out = e(out).enhance(rng.uniform(0.97, 1.03))
    return out.convert("RGBA")


def chat_file(fmt: str, story: str, k: int) -> Path:
    return WORK / "chat" / f"{fmt}_{story}_{k}.png"


def make_chat(a: tuple[str, str, int]) -> None:
    """Экран переписки без подписи слайда (4× сглаживание — дорого, поэтому один раз на рассказчика и букет)."""
    fmt, story, k = a
    p = chat_file(fmt, story, k)
    if p.exists():
        return
    IM, T, st = B.IM, B.T, B.STORIES[story]
    W, H = SIZE[fmt]
    s = IM.SS
    img = Image.new("RGBA", (W * s, H * s), IM.C_BG)
    y = (IM.STATUS_H + IM.HEADER_H + 26) * s + (150 if fmt == "34" else 170) * s
    lab = "Today 9:47 PM"
    T.draw_text(img, W * s / 2 - T.text_w(lab, 30 * s) / 2, y + 10 * s, lab, 30 * s, fill=IM.C_GRAY)
    y += 62 * s
    d = ImageDraw.Draw(img)
    y = B.bubble(img, d, "he brought me flowers!!", y, last=False) + 6 * s
    ph = source(8, k)
    pw = int((0.40 if fmt == "34" else 0.5) * W * s)
    phh = int(pw * ph.height / ph.width)
    m = Image.new("L", (pw, phh), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, phh - 1), radius=44 * s, fill=255)
    img.paste(ph.resize((pw, phh), Image.Resampling.LANCZOS), (IM.SIDE * s, y), m)
    y += phh + 10 * s
    y = B.bubble(img, d, st["bye"], y, last=True)
    assert y / s < H - 30, (fmt, y / s)
    IM.header(img, s, st["name"])
    d.rectangle((0, 0, W * s, IM.STATUS_H * s), fill=IM.C_HEADER)
    IM.status_bar(img, s, "9:52")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp.png")
    img.resize((W, H), Image.Resampling.LANCZOS).save(tmp)
    tmp.replace(p)


def texts(story: str) -> dict[int, list[str]]:
    st = B.STORIES[story]
    return {1: st["s1"], 2: st["s2"], 3: st["s3"], 4: B.MID[0], 5: B.MID[1], 6: B.MID[2], 7: st["s7"], 8: st["s8"]}


def slide(fmt: str, j: dict, n: int) -> Image.Image:
    rng = random.Random(j["seed"] * 31 + n)
    k = j["picks"][n - 1]
    img = Image.open(chat_file(fmt, j["story"], k)).convert("RGBA") if n == 8 else photo(fmt, n, k, rng)
    tx = texts(j["story"])[n]
    base = 54 if fmt == "34" else 60
    b1 = put(img, fmt, tx, POS[fmt][n], (46 if fmt == "34" else 54) if n == 4 else base)
    if n == 4:
        b2 = put(img, fmt, TRIAL[j["trial"]], ("bottom", LOW[fmt]), 46 if fmt == "34" else 54)
        assert b2[1] - b1[3] > 300
    return img.convert("RGB")


def plan() -> list[dict]:
    rng = random.Random(SEED)
    units = [("CAR", i) for i in range(1, CAR_N + 1)] + [(p, i) for p, m in VIDS for i in range(1, m + 1)]
    keys, seen, out = list(B.STORIES), set(), []
    for q, (kind, i) in enumerate(units):
        while True:
            picks = tuple(rng.randrange(5) for _ in range(8))
            story = keys[q % len(keys)]
            if (story, picks) not in seen:
                break
        seen.add((story, picks))
        out.append(dict(kind=kind, i=i, story=story, picks=picks, trial=rng.randrange(len(TRIAL)), seed=rng.randrange(1 << 30),
                        track=rng.choice(TRACKS), ss=round(rng.uniform(0, 20), 2)))
    return out


def out_dir(kind: str) -> Path:
    return ROOT / "output" / (f"{NAME}_carousel_{CAR_N}" if kind == "CAR" else f"{NAME}_{kind}_{dict(VIDS)[kind]}")


def save(img: Image.Image, p: Path, q: int = 94) -> None:
    tmp = p.with_name(p.stem + ".part.jpg")
    img.save(tmp, quality=q, subsampling=0)
    tmp.replace(p)


def carousel(j: dict, dest: Path, i: int) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for n in (2, 3, 4, 5, 6, 7, 8, 1):                                 # первый слайд последним: он есть → карусель целая
        save(slide("34", j, n), dest / f"sort_{n}_{i}_{ID}.jpg")


def video(j: dict, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    d = WORK / "vtmp" / dest.stem
    d.mkdir(parents=True, exist_ok=True)
    rng = random.Random(j["seed"] + 7)
    frames = []                                                        # целое число кадров на слайд
    for n in range(1, 9):
        save(slide("916", j, n), d / f"{n}.jpg", 96)
        words = sum(len(x.split()) for x in texts(j["story"])[n]) + (6 if n in (4, 8) else 0)
        frames.append(round((min(4.2, max(2.8, 1.6 + 0.09 * words)) + rng.uniform(-0.15, 0.15)) * 30))
    total = sum(frames)
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for n in range(1, 9):
        cmd += ["-i", str(d / f"{n}.jpg")]
    cmd += ["-ss", f"{j['ss']:.2f}", "-i", str(WORK / "snd" / (Path(j["track"]).stem + ".wav"))]          # громкость выровнена заранее: 5 треков, а не 700 раз
    fc = "".join(f"[{n}:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1,loop={f - 1}:1:0,settb=1/30,setpts=N[v{n}];"
                 for n, f in enumerate(frames))
    sec = total / 30
    fc += "".join(f"[v{n}]" for n in range(8)) + "concat=n=8:v=1:a=0,settb=1/30,setpts=N,fps=30[v];"
    fc += (f"[8:a]atrim=0:{sec:.3f},asetpts=N/SR/TB,afade=t=in:d=0.3,afade=t=out:st={sec - 0.6:.3f}:d=0.6[a]")
    tmp = d / "out.mp4"
    x264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-maxrate", "8M", "-bufsize", "16M", "-profile:v", "high", "-threads", "3",
            "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]

    def run(enc: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(cmd + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-r", "30", *enc, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    with gpu_slot(wait=False) as got:                                  # видеокарта свободна — кодирует она, занята — процессор
        r = run([x if x != "p5" else "p2" for x in G.NVENC]) if got else None   # кадр стоит — p2 хватает
    if r is None or r.returncode:
        r = run(x264)
    if r.returncode:
        raise RuntimeError(f"ffmpeg {dest.name}: {r.stderr[-500:]}")
    pr = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_read_packets,duration",
                         "-of", "json", str(tmp)], capture_output=True, text=True).stdout
    st = {s["codec_type"]: s for s in json.loads(pr)["streams"]}
    v = st["video"]
    ok = (v["width"], v["height"], v["r_frame_rate"], int(v["nb_read_packets"])) == (1080, 1920, "30/1", total) and abs(float(st["audio"]["duration"]) - sec) < 0.2
    if not ok:
        raise RuntimeError(f"{dest.name}: не тот размер/кадры {v} ждал {total}")
    part = dest.with_suffix(".part.mp4")
    part.write_bytes(tmp.read_bytes())
    part.replace(dest)
    for f in d.iterdir():
        f.unlink()
    d.rmdir()


def one(j: dict) -> str:
    d = out_dir(j["kind"])
    try:
        if j["kind"] == "CAR":
            if not (d / f"sort_1_{j['i']}_{ID}.jpg").exists():
                carousel(j, d, j["i"])
        else:
            f = d / f"{NAME}_{j['kind'].lower()}_{j['i']:04d}.mp4"
            if not f.exists():
                video(j, f)
        return ""
    except Exception as e:  # noqa: BLE001
        return f"{j['kind']} {j['i']}: {type(e).__name__}: {str(e)[-400:]}"


def prog(done: int, total: int, stage: str) -> None:
    p = ROOT / "output/_work/_qa_progress" / f"{ID}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(stage=stage, done=done, total=total), ensure_ascii=False), encoding="utf-8")


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    procs = int(sys.argv[sys.argv.index("--procs") + 1]) if "--procs" in sys.argv else 10
    pl = plan()
    t0 = time.time()
    with Pool(procs) as pool:
        if mode == "test":
            d = WORK / "test"
            pick = [j for j in pl if j["kind"] == "CAR"][:2] + [next(j for j in pl if j["kind"] == p) for p, _ in VIDS]
            pool.map(make_chat, sorted({(("34" if j["kind"] == "CAR" else "916"), j["story"], j["picks"][7]) for j in pick}))
            rs = [pool.apply_async(carousel, (j, d / f"carousel_{q}", q)) for q, j in enumerate(pick[:2], 1)]
            rs += [pool.apply_async(video, (j, d / f"{NAME}_{j['kind'].lower()}_test.mp4")) for j in pick[2:]]
            for r in rs:
                r.get()
            print(f"тесты за {time.time() - t0:.0f} с")
            return 0
        pool.map(make_chat, [(f, s, k) for f in SIZE for s in B.STORIES for k in range(5)], chunksize=1)
        print(f"переписки готовы за {time.time() - t0:.0f} с")
        errs, t1 = [], time.time()
        for q, e in enumerate(pool.imap_unordered(one, pl, chunksize=1), 1):
            if e:
                errs.append(e)
                print("ошибка", e)
            if q % 50 == 0 or q == len(pl):
                prog(q, len(pl), f"POST-{ID} Инспой: карусели и ролики")
                print(f"{q}/{len(pl)} {q / ((time.time() - t1) / 60):.0f}/мин")
    print("ГОТОВО" if not errs else f"ОШИБОК {len(errs)}", f"{(time.time() - t0) / 60:.1f} мин")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
