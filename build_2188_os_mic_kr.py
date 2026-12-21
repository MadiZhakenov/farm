#!/usr/bin/env python3
"""POST-2188 OneState KR: «смех сломал микрофон» (реф YouTube uQwEPixtW0c), 11 с, промокод STATEDQVH + логотип.

ТЗ 11.12: 2000 TT + 2000 YT, корейская вариация рефа; фон — динамичный геймплей, как в OneState США; 2 текста ТЗ
дословно; юзер: «если кажется, что повторяется — можно новые макеты и концепты».
  * звук — 11 с рефа (смех и «сломанный» микрофон, развязка в конце), −14 LUFS;
  * фон — динамичные моменты OneState (погони/полиция/такси/работы + город 1.3 с дрона, отбор из 2170), 3–4 куска;
  * раскладки поровну (11.12 юзер оставил sq и split; full — только в тестах):
      sq    — как в рефе: квадрат геймплея 1080×1080 на чёрном, подпись по центру кадра;
      full  — геймплей во весь экран 9:16 (из исходников 2560×1440), подпись сверху;
      split — два разных момента сверху и снизу, подпись ровно на стыке с чёрной обводкой;
  * промо: плашка STATEDQVH (쿠폰 코드), под ней «→ $10,000 게임머니», логотип OneState слева снизу.
Уникализация не включена.

  python build_2188_os_mic_kr.py --test
  python build_2188_os_mic_kr.py --batch --jobs 6 [--upto N] [--reverse]
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
import build_1806_os_comment as M  # noqa: E402
import build_2170_os_comment as C  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "2188"
W, H, FPS, SR = 1080, 1920, 30, 44100
NF = 11 * FPS
WORK = ROOT / "output" / "_work" / ID
D = ROOT / "downloads" / ID
REF = D / "ref" / "ref.mp4"
SOUND = WORK / "ref_11s.wav"
PX = ROOT / "downloads" / "1806" / "px"                 # заготовки 1920×1080 30 к/с
FB = Path("C:/Windows/Fonts/malgunbd.ttf")
LOGO = D / "promo" / "New Logo" / "Copy of logo_horizontal_color_2048.png"
BANNER = M.BANNER_CROP                                   # STATEDQVH «쿠폰 코드», 984×252, 2,5 с петля
PER = 200
COUNTS = {"TT": 2000, "YT": 2000}
LAYOUTS = ("sq", "split")                               # юзер 11.12: «оставь лишь 1 и 3» (full убран)

# ---- тексты ТЗ (дословно, переносы — как в ТЗ) ----
TEXTS = [
    ["얘 웃음소리에 마이크 터짐ㅋㅋㅋ", "(끝까지 들어봐) 🚢🚢🚢"],
    ["친구가 너무 크게 웃어서", "마이크 터짐ㅋㅋ", "(끝까지 들어봐) 🚢🚢🚢"],
]

# ---- раскладка (безопасная зона 9:16: x 140–940, y 200–1540) ----
SQ_Y = 420                                              # квадрат геймплея 1080×1080, как в рефе
CAP_CY = {"sq": 860, "full": 420, "split": 960}         # центр подписи по высоте
BAN_W, BAN_Y = 520, 1290
BAN_H = round(252 * BAN_W / 984 / 2) * 2
MONEY_Y = 1436
LOGO_X, LOGO_W = 150, 210
LOGO_Y = {"sq": SQ_Y + 22, "full": 214, "split": 214}    # логотип OneState — слева сверху геймплея
TX0, TX1 = 150, 930

POOL = C.POOL                                            # динамичные моменты (одобрены в 2170)


# ---------------- текст ----------------
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FB), px)


def line_w(s: str, px: int) -> float:
    return A._line_width_mixed(s, font(px), px, 0)


def caption_png(lines: list[str], px: int, style: str) -> Image.Image:
    """Подпись по центру холста W×(строки): белый текст; shadow — мягкая тень как в рефе, outline — чёрная обводка."""
    while max(line_w(x, px) for x in lines) > (TX1 - TX0) - 40 and px > 40:   # одна строка не влезает — меньше
        px -= 2
    f, e_px = font(px), A._emoji_px(px)
    sw = max(3, round(px * 0.09)) if style == "outline" else 3
    adv = round(px * 1.32)
    hh = adv * len(lines) + 40
    txt = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
    dt, ds = ImageDraw.Draw(txt), ImageDraw.Draw(sh)
    y = 20
    for s in lines:
        x = (W - line_w(s, px)) / 2
        base = y + f.getmetrics()[0]
        for kind, chunk in A._tokenize_runs(s):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    txt.alpha_composite(em, (int(round(x)), int(round(base - e_px * 0.86))))
            elif style == "outline":
                dt.text((x, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                        stroke_fill=(0, 0, 0, 255))
            else:
                ds.text((x, base + 3), chunk, font=f, anchor="ls", fill=(0, 0, 0, 235), stroke_width=sw + 2,
                        stroke_fill=(0, 0, 0, 235))
                dt.text((x, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255))
            x += A._chunk_width(chunk, kind, f, px, 0)
        y += adv
    if style != "outline":
        sh = sh.filter(ImageFilter.GaussianBlur(4))
        sh.alpha_composite(txt)
        txt = sh
    return txt


def logo_png() -> Image.Image:
    """Логотип OneState с мягкой тёмной подложкой (читается на светлом геймплее)."""
    lg = Image.open(LOGO).convert("RGBA")
    lg = lg.crop(lg.getbbox())
    lg = lg.resize((LOGO_W, round(lg.height * LOGO_W / lg.width)), Image.Resampling.LANCZOS)
    glow = Image.new("RGBA", lg.size, (0, 0, 0, 0))
    glow.putalpha(lg.getchannel("A").point(lambda a: int(a * 0.7)))
    pad = Image.new("RGBA", (lg.width + 16, lg.height + 16), (0, 0, 0, 0))
    pad.alpha_composite(glow, (8, 8))
    pad = pad.filter(ImageFilter.GaussianBlur(4))
    pad.alpha_composite(lg, (8, 8))
    return pad


def promo_png() -> Image.Image:
    """«→ $10,000 게임머니» по центру под плашкой — полоса 1080×64 с тёмной обводкой."""
    im = Image.new("RGBA", (W, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fm = font(38)
    parts = (("→ ", (255, 255, 255)), ("$10,000", (240, 186, 50)), (" 게임머니", (255, 255, 255)))
    tw = sum(fm.getlength(t) for t, _ in parts)
    x = (W - tw) / 2
    for t, col in parts:
        d.text((x, 32), t, font=fm, anchor="lm", fill=col + (255,), stroke_width=3, stroke_fill=(0, 0, 0, 255))
        x += fm.getlength(t)
    return im


def overlay_pngs(v: dict, keep: Path) -> dict:
    """Слои ролика: подпись (bbox) и промо-полоса. Проверка безопасной зоны — каждого."""
    style = "outline" if v["layout"] == "split" else "shadow"
    cap = caption_png(TEXTS[v["text"]], v["cap_px"], style)
    bb = cap.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    cap = cap.crop((x0, y0, bb[2], bb[3]))
    cy = CAP_CY[v["layout"]] - cap.height // 2
    cy -= cy % 2
    pr = promo_png()
    pb = pr.getbbox()
    lg = logo_png()
    ly = LOGO_Y[v["layout"]] - 8
    boxes = {"подпись": (x0, cy, x0 + cap.width, cy + cap.height),
             "плашка": ((W - BAN_W) // 2, BAN_Y, (W + BAN_W) // 2, BAN_Y + BAN_H),
             "промо": (pb[0], MONEY_Y + pb[1], pb[2], MONEY_Y + pb[3]),
             "логотип": (LOGO_X, ly + 8, LOGO_X + LOGO_W, ly + lg.height - 8)}
    for k, b in boxes.items():
        if bad := check_box(W, H, b):
            raise SystemExit(f"{k} вне безопасной зоны {b}: {bad}")
    cap.save(keep / "cap.png")
    pr.save(keep / "promo.png")
    lg.save(keep / "logo.png")
    return dict(cap=(x0, cy), logo=(LOGO_X - 8, ly))


# ---------------- звук ----------------
def sound() -> Path:
    if SOUND.exists():
        return SOUND
    WORK.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(REF), "-t", "11", "-vn",
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    tmp = SOUND.with_suffix(".tmp.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(REF), "-t", "11", "-vn", "-af",
                    f"{ln},aresample={SR},afade=t=out:st=10.85:d=0.15", "-ac", "2", str(tmp)], check=True)
    tmp.replace(SOUND)
    return SOUND


# ---------------- план ----------------
def pieces(rng: random.Random, n: int, avoid: set) -> list[tuple]:
    lens = [NF // n] * n
    lens[-1] += NF - sum(lens)
    out = []
    for f, a, b, sp in rng.sample(POOL, len(POOL)):
        if len(out) == n:
            break
        if f in avoid or f in [x[0] for x in out]:
            continue
        L = lens[len(out)]
        t0 = M.clean_t0(rng, f, a, b, L / FPS * sp)
        if t0 is not None:
            out.append((f, t0, L, sp))
    if len(out) < n:
        raise RuntimeError("не набрал моментов")
    return out


def variant(rng: random.Random, layout: str, text: int) -> dict:
    streams = []
    used: set = set()
    for _ in range(2 if layout == "split" else 1):
        ps = pieces(rng, rng.choice([3, 3, 4]), used)
        used |= {p[0] for p in ps}
        streams.append(ps)
    return dict(layout=layout, text=text, streams=streams, zoom=round(rng.uniform(1.0, 1.15), 3),
                xoff=round(rng.uniform(0.25, 0.75), 3), cap_px=rng.choice([52, 56, 60]),
                ban_n=rng.randint(6, 18), bri=round(rng.uniform(-0.03, 0.02), 3))


# ---------------- сборка ----------------
def src_of(f: str, layout: str) -> str:
    """sq/split — заготовка 1920×1080; full — исходник 2560×1440 (меньше растяжения на 9:16)."""
    px = PX / Path(f).name
    if layout != "full" and px.exists() and not (PX / (Path(f).name + ".part")).exists():
        return str(px.relative_to(ROOT))
    return f


_FPS: dict = {}


def src_fps(f: str) -> float:
    if f not in _FPS:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                            "-of", "csv=p=0", str(ROOT / f)], capture_output=True, text=True).stdout.strip()
        a, b = r.split("/")
        _FPS[f] = float(a) / float(b)
    return _FPS[f]


def crop_for(sw: int, sh: int, tw: int, th: int, z: float, xoff: float) -> tuple[int, int, int, int]:
    ch = sh / z
    cw = ch * tw / th
    if cw > sw / z:
        cw = sw / z
        ch = cw * th / tw
    cw, ch = int(cw) // 2 * 2, int(ch) // 2 * 2
    cx = int((sw - cw) * xoff) // 2 * 2
    cy = (sh - ch) // 2 // 2 * 2
    assert sh / ch <= 1.35 + 1e-6 or tw / th < 1, (sw, sh, cw, ch)
    return cx, cy, cw, ch


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    from core.gpu_slots import gpu_slot
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    pos = overlay_pngs(v, keep)
    lay = v["layout"]
    tw, th = {"sq": (W, W), "full": (W, H), "split": (W, H // 2)}[lay]
    ins, fc, k = [], [], 0
    for si, ps in enumerate(v["streams"]):
        labs = []
        for f, t0, L, sp in ps:
            f = src_of(f, lay)
            sw, sh = M.src_wh(f)
            fps_in = src_fps(f)
            crop = crop_for(sw, sh, tw, th, v["zoom"], v["xoff"] if si == 0 else 1 - v["xoff"])
            ins += ["-ss", f"{t0:.3f}", *M.gin(ROOT / f, crop, (tw, th))]
            pre = f"fps={FPS}," if fps_in > FPS + 1 else ""
            fc.append(f"[{k}:v]{pre}select='not(eq(floor(n/{sp})\\,floor((n-1)/{sp})))',setpts=N/{FPS}/TB,setsar=1,"
                      f"tpad=stop_mode=clone:stop={L},trim=end_frame={L},setpts=PTS-STARTPTS,format=yuv420p[p{k}]")
            labs.append(f"[p{k}]")
            k += 1
        fc.append(f"{''.join(labs)}concat=n={len(labs)}:v=1:a=0,setpts=N/{FPS}/TB[s{si}]")
    eq = f",eq=brightness={v['bri']:.3f}" if abs(v["bri"]) > 0.004 else ""
    if lay == "sq":
        fc.append(f"[s0]pad={W}:{H}:0:{SQ_Y}:black{eq}[b0]")
    elif lay == "split":
        fc.append(f"[s0][s1]vstack=inputs=2{eq}[b0]")
    else:
        fc.append(f"[s0]null{eq}[b0]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "cap.png")]
    fc.append(f"[{k}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[cap]")
    fc.append(f"[b0][cap]overlay={pos['cap'][0]}:{pos['cap'][1]}:format=yuv420[b1]")
    ins += ["-stream_loop", "-1", "-i", str(BANNER)]
    fc.append(f"[{k + 1}:v]fps={FPS},format=yuva420p,trim=end_frame={NF},setpts=PTS-STARTPTS,scale={BAN_W}:{BAN_H}[bn]")
    fc.append(f"[b1][bn]overlay={(W - BAN_W) // 2}:'{BAN_Y}+40*pow(max(0,1-(n-{v['ban_n']})/8),2)':"
              f"enable='gte(n,{v['ban_n']})':eval=frame:format=yuv420[b2]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "promo.png")]
    fc.append(f"[{k + 2}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[pr]")
    fc.append(f"[b2][pr]overlay=0:{MONEY_Y}:format=yuv420[b3]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "logo.png")]
    fc.append(f"[{k + 3}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[lg]")
    fc.append(f"[b3][lg]overlay={pos['logo'][0]}:{pos['logo'][1]}:format=yuv420,format=yuv420p[v]")
    ins += ["-i", str(sound())]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{k + 4}:a", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{NF / FPS:.3f}", *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(NF):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    if bad := G.bad_frames(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def qa() -> None:
    """Все раскладки × тексты × кегли — в безопасной зоне (overlay_pngs падает, если нет)."""
    keep = WORK / "qa"
    keep.mkdir(parents=True, exist_ok=True)
    for lay in LAYOUTS:
        for t in range(len(TEXTS)):
            for px in (52, 56, 60):
                overlay_pngs(dict(layout=lay, text=t, cap_px=px), keep)


def test() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    qa()
    sound()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rng = random.Random(2188)
    grid = [("sq", 0, "tt"), ("sq", 1, "yt"), ("full", 1, "tt"), ("full", 0, "yt"), ("split", 0, "tt"),
            ("split", 1, "yt")]

    def one(t):
        j, (lay, text, pl) = t
        dest = out / f"2188_t{j + 1}_{lay}_text{text + 1}_{pl}.mp4"
        for _ in range(4):
            v = variant(rng, lay, text)
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("пересборка", dest.name, str(e)[-160:], flush=True)
        raise RuntimeError(dest.name)
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        for dest, v in ex.map(one, enumerate(grid)):
            print(dest.name, [[(Path(f).stem, round(a, 1), L, sp) for f, a, L, sp in s] for s in v["streams"]],
                  flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


# ---------------- партия ----------------
def out_path(plat: str, i: int) -> Path:
    p = i // PER + 1
    return ROOT / "output" / f"{ID}_onestate_STATEDQVH_{plat}_{PER}_p{p}" / f"onestate_mic_kr_{plat.lower()}_{i + 1:04d}_{ID}.mp4"


def batch(jobs: int, reverse: bool, upto: int | None) -> int:
    from core.farm_node import Claims, Progress, local_dir
    n = {p: min(c, upto or c) for p, c in COUNTS.items()}
    rows = [(p, i) for p in COUNTS for i in range(n[p])]
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_mic_kr.py")
    sound()
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = out_path(plat, i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(f"{ID}-{plat}-{i}")
        lay = LAYOUTS[(i + (plat == "YT")) % len(LAYOUTS)]
        text = (i // len(LAYOUTS) + (plat == "YT")) % len(TEXTS)
        for _ in range(5):
            try:
                render(variant(rng, lay, text), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog(f"POST-{ID} OneState KR mic: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--upto", type=int)
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.upto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
