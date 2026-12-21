#!/usr/bin/env python3
"""POST-2168 OneState KR Format 5 (подпись сверху — геймплей — комментарий снизу), 7 с, STATEDQVH.
ТЗ 14.12 = слово в слово 2170 → юзер: «просто новые 1000 и 1000», сейчас 250 TT + 250 YT, остальное — в очередь на вечер.
Папки: 1–200 → _200_p1, 201–250 → _50_p2; добор потом — НОВЫЕ папки _200_p3, _200_p4, _200_p5, _150_p6 (сданные не трогаем).

Новая вариация формулы 2170 (там: сплошной белый/чёрный фон, комментарий как в TikTok):
  - фон — тот же момент игры, размытый и затемнённый на весь экран, чёткая полоса геймплея посередине;
  - подпись — белая жирная с мягкой тенью;
  - комментарий как на YouTube: размытые аватар и @ник · «N일 전», текст, 👍 число 👎 «답글»; карточка тёмная или белая;
  - другая раскладка пар и моментов; баннер STATEDQVH + «→ $10,000 게임머니», музыка OneState (как в 2170).

  python build_2168_os_comment.py --test
  python build_2168_os_comment.py --batch --upto 250 --jobs 6 [--reverse]
  python build_2168_os_comment.py --batch --start 250 --upto 1000 --jobs 8      # добор в очереди на вечер
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2170_os_comment as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

M = B.M
W, H, FPS, SR, NF = B.W, B.H, B.FPS, B.SR, B.NF
ID = "2168"
WORK = ROOT / "output" / "_work" / ID
D = M.D
CHUNKS = [(0, 200), (200, 250), (250, 450), (450, 650), (650, 850), (850, 1000)]     # _p1 … _p6
BAND_Y, BAND_H, CARD_Y = B.BAND_Y, B.BAND_H, B.CARD_Y
BAN_W, BAN_Y, MONEY_Y, X0, X1 = B.BAN_W, B.BAN_Y, B.MONEY_Y, B.X0, B.X1
FB, FR = B.FB, B.FR
PAIRS = B.PAIRS
CARD = {"dark": dict(card=(24, 24, 27, 235), fg=(241, 241, 241), sub=(170, 170, 170)),
        "white": dict(card=(255, 255, 255, 245), fg=(15, 15, 15), sub=(96, 96, 96))}
AGO = ["2시간 전", "9시간 전", "1일 전", "2일 전", "4일 전", "1주 전"]
LIKES = ["1.2천", "873", "2.1만", "4.5천", "312", "1.3만", "9.8천", "655"]
THUMB = ROOT / "assets" / "emoji_apple_64" / "1f44d.png"


def variant(rng: random.Random, pair: int, look: str) -> dict:
    v = B.variant(rng, pair, "dark")
    v["look"] = look
    v["blur"] = rng.choice([7, 9, 11])
    v["dim"] = round(rng.uniform(-0.24, -0.16), 3)
    return v


# ---------------- картинки ----------------
def _shadow_text(size: tuple[int, int], items: list[tuple]) -> Image.Image:
    """Белый текст с мягкой тенью на прозрачном: items = [(x, y, текст, шрифт, цвет)]."""
    sh = Image.new("RGBA", size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for x, y, s, f, _ in items:
        ds.text((x, y + 3), s, font=f, fill=(0, 0, 0, 210))
    im = sh.filter(ImageFilter.GaussianBlur(7))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2)))
    d = ImageDraw.Draw(im)
    for x, y, s, f, col in items:
        d.text((x, y), s, font=f, fill=col + (255,))
    return im


def cap_box(v: dict) -> tuple[int, int, list[str], int]:
    lines = PAIRS[v["pair"]][0]
    px = M.fit_px(lines, FB, v["cap_px"], X1 - X0 - 50)
    lh = int(px * 1.28)
    return px, lh, lines, BAND_Y - 26 - lh * len(lines)


def top_png(v: dict, dest: Path) -> None:
    px, lh, lines, y0 = cap_box(v)
    f = M.font(FB, px)
    items = [((W - M.text_w(f, s)) // 2, y0 + i * lh, s, f, (255, 255, 255)) for i, s in enumerate(lines)]
    _shadow_text((W, BAND_Y), items).save(dest)


def money_png(dest: Path) -> None:
    fm = M.font(FB, 36)
    pre, num, post = "→ ", "$10,000", " 게임머니"
    x = (W - M.text_w(fm, pre + num + post)) // 2
    items = []
    for t, col in ((pre, (255, 255, 255)), (num, (240, 186, 50)), (post, (255, 255, 255))):
        items.append((x, 8, t, fm, col))
        x += M.text_w(fm, t)
    _shadow_text((W, 60), items).save(dest)


def _thumb(col, size: int, down: bool = False) -> Image.Image:
    """Плоская иконка 👍/👎 цветом подписи (силуэт эмодзи)."""
    a = Image.open(THUMB).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS).getchannel("A")
    im = Image.new("RGBA", (size, size), col + (0,))
    im.putalpha(a)
    return im.transpose(Image.Transpose.ROTATE_180).transpose(Image.Transpose.FLIP_LEFT_RIGHT) if down else im


def card_png(v: dict, dest: Path) -> tuple[int, int]:
    """Комментарий как на YouTube: аватар и @ник размыты, «N일 전», текст, 👍 число 👎 답글."""
    c = CARD[v["look"]]
    rng = random.Random(v["seed"])
    text = PAIRS[v["pair"]][1]
    cw = X1 - X0
    av, pad = 64, 24
    tx = pad + av + 20
    tw = cw - tx - pad
    px = 44
    while M.text_w(M.font(FR, px), text) > tw and px > 36:
        px -= 2
    lines = [text]
    if M.text_w(M.font(FR, px), text) > tw:
        sp = [i for i, ch in enumerate(text) if ch == " "]
        k = min(sp, key=lambda i: abs(i - len(text) / 2))
        lines = [text[:k], text[k + 1:]]
    f, adv = M.font(FR, px), int(px * 1.38)
    h = pad + 34 + 12 + len(lines) * adv + 52 + pad
    S = 3
    base = Image.new("RGBA", (cw * S, h * S), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle([0, 0, cw * S - 1, h * S - 1], radius=26 * S, fill=c["card"])
    im = base.resize((cw, h), Image.Resampling.LANCZOS)
    a = Image.new("RGB", (av * 2, av * 2), tuple(rng.randint(60, 200) for _ in range(3)))
    ad = ImageDraw.Draw(a)
    for _ in range(6):
        col = tuple(rng.randint(20, 240) for _ in range(3))
        x, y, r = rng.randint(0, av * 2), rng.randint(0, av * 2), rng.randint(20, 60)
        ad.ellipse([x - r, y - r, x + r, y + r], fill=col)
    a = a.filter(ImageFilter.GaussianBlur(16)).resize((av, av), Image.Resampling.LANCZOS)
    m = Image.new("L", (av * 4, av * 4), 0)
    ImageDraw.Draw(m).ellipse([0, 0, av * 4 - 1, av * 4 - 1], fill=255)
    im.paste(a, (pad, pad), m.resize((av, av), Image.Resampling.LANCZOS))
    fs = M.font(FR, 26)
    nick = "@" + M.HANDLES[v["person"]]
    nm = Image.new("RGBA", (420, 40), (0, 0, 0, 0))                    # @ник — размыт, «N일 전» — чётко
    ImageDraw.Draw(nm).text((0, 2), nick, font=M.font(FB, 27), fill=c["sub"] + (255,))
    im.alpha_composite(nm.filter(ImageFilter.GaussianBlur(6)), (tx, pad))
    d = ImageDraw.Draw(im)
    d.text((tx + M.text_w(M.font(FB, 27), nick) + 14, pad + 2), "• " + AGO[v["ago"]], font=fs, fill=c["sub"])
    y = pad + 46
    for s in lines:
        d.text((tx, y), s, font=f, fill=c["fg"])
        y += adv
    y += 10
    t = _thumb(c["sub"], 32)
    im.alpha_composite(t, (tx, y))
    lk = LIKES[v["likes"]]
    d.text((tx + 42, y + 2), lk, font=fs, fill=c["sub"])
    x2 = tx + 42 + M.text_w(fs, lk) + 34
    im.alpha_composite(_thumb(c["sub"], 32, down=True), (x2, y + 2))
    d.text((x2 + 66, y + 2), "답글", font=M.font(FB, 26), fill=c["fg"])
    im.save(dest)
    return cw, h


# ---------------- ролик ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    M.build_audio(v, keep / "a.wav")
    top_png(v, keep / "top.png")
    money_png(keep / "money.png")
    card_png(v, keep / "card.png")
    ins, fc, labs = [], [], []
    for j, (f, t0, L, sp) in enumerate(v["pieces"]):
        px = D / "px" / Path(f).name
        f = str(px.relative_to(ROOT)) if px.exists() and not (D / "px" / (Path(f).name + ".part")).exists() else f
        sw, sh = M.src_wh(f)
        ch = int(sh / v["zoom"]) // 2 * 2
        cwid = int(ch * W / BAND_H) // 2 * 2
        cx = int((sw - cwid) * v["xoff"]) // 2 * 2
        cy = (sh - ch) // 2 // 2 * 2
        ins += ["-ss", f"{t0:.3f}", *M.gin(ROOT / f, (cx, cy, cwid, ch), (W, BAND_H))]
        fc.append(f"[{j}:v]select='not(eq(floor(n/{sp})\\,floor((n-1)/{sp})))',setpts=N/{FPS}/TB,setsar=1,"
                  f"tpad=stop_mode=clone:stop={L},trim=end_frame={L},setpts=PTS-STARTPTS,format=yuv420p[p{j}]")
        labs.append(f"[p{j}]")
    k = len(v["pieces"])
    fc.append(f"{''.join(labs)}concat=n={k}:v=1:a=0,setpts=N/{FPS}/TB,split[band][bsrc]")
    # фон: тот же кадр, на весь экран, размыт на малом размере (дёшево) и затемнён
    fc.append(f"[bsrc]scale=-2:192,crop=108:192,boxblur={v['blur'] // 2}:2,scale={W}:{H}:flags=bicubic,"
              f"eq=brightness={v['dim']}:saturation=0.9,format=yuv420p[bg]")
    fc.append(f"[bg][band]overlay=0:{BAND_Y}:format=yuv420[b0]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "top.png")]
    fc.append(f"[{k}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[top]")
    fc.append("[b0][top]overlay=0:0:format=yuv420[b1]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "card.png")]
    n0 = v["card_n"]
    fc.append(f"[{k + 1}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[cd]")
    fc.append(f"[b1][cd]overlay={X0}:'{CARD_Y}+90*pow(max(0,1-(n-{n0})/9),2)':enable='gte(n,{n0})':eval=frame:"
              f"format=yuv420[b2]")
    bh = round(252 * BAN_W / 984 / 2) * 2
    ins += ["-stream_loop", "-1", "-i", str(M.BANNER_CROP)]
    fc.append(f"[{k + 2}:v]fps={FPS},format=yuva420p,trim=end_frame={NF},setpts=PTS-STARTPTS,scale={BAN_W}:{bh}[bn]")
    fc.append(f"[b2][bn]overlay={(W - BAN_W) // 2}:{BAN_Y}:format=yuv420[b3]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "money.png")]
    fc.append(f"[{k + 3}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[mn]")
    fc.append(f"[b3][mn]overlay=0:{MONEY_Y - 8}:format=yuv420,format=yuv420p[v]")
    ins += ["-i", str(keep / "a.wav")]
    fc.append(f"[{k + 4}:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample={SR}[a]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", "[a]", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{NF / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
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
    """Безопасная зона: все подписи и комментарии в обоих видах карточки."""
    for look in CARD:
        for i in range(len(PAIRS)):
            v = dict(pair=i, look=look, cap_px=68, person=0, seed=i, ago=0, likes=0)
            cw, ch = card_png(v, WORK / "qa_card.png")
            _, _, _, y0 = cap_box(v)
            for box in ((X0, y0, X1, BAND_Y), (X0, CARD_Y, X0 + cw, CARD_Y + ch)):
                if bad := check_box(W, H, box):
                    raise SystemExit(f"пара {i + 1} {look}: вне безопасной зоны {box} {bad}")
            if CARD_Y + ch > BAN_Y - 6:
                raise SystemExit(f"пара {i + 1}: комментарий заходит на баннер ({CARD_Y + ch} > {BAN_Y})")


def look_of(plat: str, i: int) -> str:
    return ("dark", "white")[(i + (plat == "YT")) % 2]


def pair_of(plat: str, i: int) -> int:
    return (i * 5 + (13 if plat == "YT" else 3)) % len(PAIRS)


def test() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    qa()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    picks = [("TT", 0), ("TT", 1), ("YT", 2), ("YT", 3)]

    def one(t):
        plat, i = t
        dest = out / f"2168_test_{plat}_{i + 1}_{look_of(plat, i)}_p{pair_of(plat, i) + 1}.mp4"
        rng = random.Random(f"2168-{plat}-{i}")
        for _ in range(4):
            v = variant(rng, pair_of(plat, i), look_of(plat, i))
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("пересборка", dest.name, str(e)[-120:], flush=True)
        raise RuntimeError(dest.name)
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, picks))
    for dest, v in res:
        print(dest.name, [(Path(f).stem, round(t, 1), L, sp) for f, t, L, sp in v["pieces"]], flush=True)
    print(f"тестов {len(res)} за {time.time() - t0:.0f} с", flush=True)
    return 0


def out_path(plat: str, i: int) -> Path:
    k = next(j for j, (a, b) in enumerate(CHUNKS) if a <= i < b)
    a, b = CHUNKS[k]
    return (ROOT / "output" / f"{ID}_onestate_STATEDQVH_{plat}_{b - a}_p{k + 1}"
            / f"onestate_comment_{plat.lower()}_{i + 1:04d}_{ID}.mp4")


def batch(upto: int, jobs: int, reverse: bool = False, start: int = 0) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for i in range(start, upto) for p in ("TT", "YT")]
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_comment.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = out_path(plat, i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(f"2168-{plat}-{i}")
        for _ in range(5):
            try:
                render(variant(rng, pair_of(plat, i), look_of(plat, i)), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog(f"POST-{ID} OneState comment: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--upto", type=int, default=250)
    ap.add_argument("--start", type=int, default=0)        # добор: с 250 → только новые папки _p3…_p6
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.upto, a.jobs, a.reverse, a.start)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
