#!/usr/bin/env python3
"""1806 OneState KR «подпись сверху — геймплей — комментарий снизу» (ТЗ 26.11): 500 TT + 500 YT × 9 с, 1080×1920 30 к/с.

Как пример клиента (downloads/1806/ex): белый фон, сверху чёрная подпись (с первого кадра), в центре чистый геймплей
OneState, под ним выезжает «скрин» корейского комментария (ник и аватар размыты), ниже — промобаннер STATEDQVH
+ «→ $10,000 게임머니». Музыка — официальная OneState, тихая, без дропов.

  Концепт A (пары 1, 3): графика 1.3 — 2 длинных плана (небоскрёбы Downtown, панорама, машина у воды), скорость 1.
  Концепт B (пары 2, 4, 5): 3 динамичных момента (погони/поездки/работы), медленные ×1,5.

  python build_1806_os_comment.py --test
  python build_1806_os_comment.py --batch --tt 500 --yt 500 --jobs 3
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
NF = 9 * FPS
D = ROOT / "downloads" / "1806"
WORK = ROOT / "output" / "_work" / "1806"
FOLDER = {"TT": "1806_onestate_STATEDQVH_TT_500", "YT": "1806_onestate_STATEDQVH_YT_500"}
FB = ROOT / "fonts" / "ko" / "malgunbd.ttf"
FR = ROOT / "fonts" / "ko" / "malgun.ttf"
BANNER_CROP = ROOT / "output" / "_work" / "1809" / "banner_crop.mov"    # полоса баннера 984×252, 2,5 с петля
MUSIC = [ROOT / "downloads" / "1809" / "music" / "(NEW APRIL) Something from Nothing (Instrumental).mp3",
         ROOT / "downloads" / "1809" / "music" / "soap. - drive.wav"]

# ---- раскладка (безопасная зона 9:16: x 140–940, y 200–1540) ----
CAP_Y = 250            # подпись: верх
BAND_Y, BAND_H = 445, 660
CARD_Y = 1118          # карточка комментария
BAN_W, BAN_Y = 520, 1356
MONEY_Y = 1494
X0, X1 = 140, 940

# ---- тексты ТЗ (дословно; переносы — по смыслу) ----
PAIRS = [  # (подпись сверху, комментарий, концепт)
    (["이게 폰겜이라고?", "잠깐만ㅋㅋ"], ["처음엔 PC 게임인 줄 알았음 ㄷㄷ"], "A"),
    (["폰으로 이런 추격전이", "가능하다고?"], ["이거 친구들이랑 하면", "진짜 재밌겠다ㅋㅋ"], "chase"),
    (["이 정도 퀄리티가", "무료라고?"], ["쿠폰까지 주면 일단 해봐야지ㅋㅋ"], "A"),
    (["모바일 게임에서", "추격전 스케일 뭐임?"], ["저 상황에서 도망가는 거", "개웃기네ㅋㅋ"], "chase"),
    (["게임 하나에서 할 수 있는 게", "왜 이렇게 많아?"], ["이 정도면 게임이 아니라", "제2의 인생인데ㅋㅋ"], "mix"),
]
MONEY = "→ $10,000 게임머니"
NAMES = ["김민준", "이서연", "박지후", "최하은", "정우진", "강서윤", "윤도현", "한지민", "오세훈", "임수아", "송태양", "조유나"]
HANDLES = ["minjun_02", "seoyeon.k", "jihoo_lol", "haeun99", "woojin_x", "sy0n_kang", "dohyun.y", "jimin_h", "sehun.oh",
           "sua_lim", "taeyang_s", "yuna_j"]

SCENES = json.loads((WORK / "scenes.json").read_text(encoding="utf-8")) if (WORK / "scenes.json").exists() else {}
MOMENTS = json.loads((WORK / "moments.json").read_text(encoding="utf-8")) if (WORK / "moments.json").exists() else {}
GFX_SKIP = ("chat_f", "Movie_3115", "veh_", "Movie_1690")   # 1690 — 25 к/с внутри (повтор каждый 6-й кадр)
DUPS = json.loads((WORK / "dups.json").read_text()) if (WORK / "dups.json").exists() else {}   # повторы кадров в записях


def clean_t0(rng: random.Random, f: str, a: float, b: float, span: float) -> float | None:
    """Начало окна [t0, t0+span] внутри [a, b] без повторов кадров исходника (игра подтормаживала при записи)."""
    dd = DUPS.get(Path(f).name, [])
    for _ in range(40):
        t0 = a + rng.uniform(0, max(0.0, (b - a) - span))
        if not any(t0 - 0.1 <= t <= t0 + span + 0.1 for t in dd):
            return round(t0, 3)
    return None                  # чат/HUD-кадры и вращение машин — не «графика 1.3»


def gfx_pool() -> list[tuple[str, float, float]]:
    """Планы графики 1.3: непрерывные куски ≥ 2,5 с (без склеек внутри)."""
    out = []
    for f, segs in SCENES.items():
        if "g13/The State" not in f or any(s in f for s in GFX_SKIP):
            continue
        for a, b in segs:
            a, b = a + 0.1, b - 0.1
            if b - a >= 2.5:
                out.append((f, a, b))
    return out


GFX = gfx_pool()


# ---------------- картинки ----------------
def font(path: Path, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def text_w(f: ImageFont.FreeTypeFont, s: str) -> int:
    b = f.getbbox(s)
    return int(b[2] - min(0, b[0]))


def fit_px(lines: list[str], path: Path, px: int, width: int) -> int:
    while px > 30 and max(text_w(font(path, px), s) for s in lines) > width:
        px -= 2
    return px


def static_png(v: dict, dest: Path) -> None:
    """Белый холст 1080×1920: подпись сверху + «→ $10,000 게임머니» под баннером (геймплей/карточка/баннер — поверх)."""
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    lines = PAIRS[v["pair"]][0]
    px = fit_px(lines, FB, v["cap_px"], X1 - X0 - 50)
    f = font(FB, px)
    lh = int(px * 1.28)
    y0 = BAND_Y - 26 - lh * len(lines)
    for i, s in enumerate(lines):
        d.text(((W - text_w(f, s)) // 2, y0 + i * lh), s, font=f, fill=(10, 10, 12))
    fm = font(FB, 36)
    pre, num, post = "→ ", "$10,000", " 게임머니"
    tw = text_w(fm, pre + num + post)
    x = (W - tw) // 2
    d.text((x, MONEY_Y), pre, font=fm, fill=(20, 20, 24))
    x += text_w(fm, pre)
    d.text((x, MONEY_Y), num, font=fm, fill=(196, 140, 20))
    x += text_w(fm, num)
    d.text((x, MONEY_Y), post, font=fm, fill=(20, 20, 24))
    im.save(dest)


def card_png(v: dict, dest: Path) -> tuple[int, int]:
    """Скрин комментария (как в X): размытые аватар/имя/@ник, «···», текст чёткий. Возвращает (ширина, высота)."""
    rng = random.Random(v["seed"])
    lines = v.get("card_lines") or PAIRS[v["pair"]][1]          # 1985 VO: свои тексты без подмены PAIRS
    cw = X1 - X0
    px = fit_px(lines, FR, 42, cw - 10)
    f, adv = font(FR, px), int(px * 1.42)
    av = 76
    h = av + 18 + len(lines) * adv
    im = Image.new("RGBA", (cw, h), (255, 255, 255, 255))
    # аватар: цветное пятно-фото, сильно размыто (как замазанная аватарка)
    a = Image.new("RGB", (av * 2, av * 2), tuple(rng.randint(60, 200) for _ in range(3)))
    ad = ImageDraw.Draw(a)
    for _ in range(6):
        c = tuple(rng.randint(20, 240) for _ in range(3))
        x, y, r = rng.randint(0, av * 2), rng.randint(0, av * 2), rng.randint(20, 60)
        ad.ellipse([x - r, y - r, x + r, y + r], fill=c)
    a = a.filter(ImageFilter.GaussianBlur(16)).resize((av, av), Image.Resampling.LANCZOS)
    m = Image.new("L", (av * 4, av * 4), 0)
    ImageDraw.Draw(m).ellipse([0, 0, av * 4 - 1, av * 4 - 1], fill=255)
    im.paste(a, (0, 0), m.resize((av, av), Image.Resampling.LANCZOS))
    # имя и ник — рисуем и размываем
    nm = Image.new("RGBA", (cw - av - 80, av), (255, 255, 255, 0))
    nd = ImageDraw.Draw(nm)
    k = v["person"]
    nd.text((0, 4), NAMES[k], font=font(FB, 34), fill=(15, 20, 25, 255))
    nd.text((0, 44), "@" + HANDLES[k], font=font(FR, 28), fill=(110, 118, 125, 255))
    nm = nm.filter(ImageFilter.GaussianBlur(7))
    im.alpha_composite(nm, (av + 20, 0))
    d = ImageDraw.Draw(im)
    for i in range(3):
        cx = cw - 10 - i * 14
        d.ellipse([cx - 3.5, 30, cx + 3.5, 37], fill=(110, 118, 125))
    for i, s in enumerate(lines):
        d.text((2, av + 20 + i * adv), s, font=f, fill=(15, 20, 25))
    im.save(dest)
    return cw, h


# ---------------- план ----------------
def variant(rng: random.Random, pair: int | None = None) -> dict:
    pair = rng.randrange(len(PAIRS)) if pair is None else pair
    kind = PAIRS[pair][2]
    pieces = []                                       # (файл, t0, длина_выхода_кадров, скорость)
    if kind == "A":
        n = rng.choice([2, 2, 3])
        lens = [NF // n] * n
        lens[-1] += NF - sum(lens)
        ok = [g for g in GFX if (g[2] - g[1]) * 1.5 >= max(lens) / FPS]
        for f, a, b in rng.sample(ok, len(ok)):
            if len(pieces) == n:
                break
            L = lens[len(pieces)]
            dur = L / FPS                             # короткий план — ускоряем (×1,5)
            sp = 1.0 if b - a >= dur else 1.5
            t0 = clean_t0(rng, f, a, b, dur * sp)
            if t0 is not None and f not in [x[0] for x in pieces]:
                pieces.append((f, t0, L, sp))
    else:
        pool = MOMENTS.get(kind) or MOMENTS.get("mix") or []
        if kind == "mix":
            pool = [m for k in MOMENTS for m in MOMENTS[k]]
        n = 3
        lens = [NF // n] * n
        lens[-1] += NF - sum(lens)
        for f, a, b, sp in rng.sample(pool, len(pool)):
            if len(pieces) == n:
                break
            L = lens[len(pieces)]
            t0 = clean_t0(rng, f, a, b, L / FPS * sp)
            if t0 is not None and f not in [x[0] for x in pieces]:
                pieces.append((f, t0, L, sp))
    return dict(pair=pair, pieces=pieces, zoom=round(rng.uniform(1.0, 1.15), 3), xoff=rng.uniform(0.2, 0.8),
                cap_px=rng.choice([60, 64, 68]), card_n=rng.randint(30, 54), person=rng.randrange(len(NAMES)),
                seed=rng.randrange(10 ** 9), music=rng.randrange(len(MUSIC)), moff=rng.uniform(0, 40))


def src_wh(f: str) -> tuple[int, int]:
    _, w, h = G.probe(ROOT / f)
    return w, h


def gin(path: Path, crop, resize) -> list:
    a = G.gpu_input(path, crop=crop, resize=resize)
    i = a.index("-c:v")
    return a[:i + 2] + ["-surfaces", "6"] + a[i + 2:]


def build_audio(v: dict, dest: Path) -> None:
    p = MUSIC[v["music"]]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                               capture_output=True, text=True).stdout.strip())
    ss = v["moff"] % max(1.0, dur - 12)
    n = NF * SR // FPS
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-i", str(p), "-t", f"{n / SR + 0.1:.3f}",
                                      "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True).stdout,
                      np.float32).reshape(-1, 2).copy()[:n]
    if len(x) < n:
        x = np.concatenate([x, np.zeros((n - len(x), 2), np.float32)])
    fi, fo = int(0.25 * SR), int(0.8 * SR)
    x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    rms = np.sqrt((x ** 2).mean()) + 1e-9
    x *= 10 ** ((-16 - 20 * np.log10(rms)) / 20)                # тихо, но в пределах −17…−12 LUFS
    x = (0.92 * np.tanh(x / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    static_png(v, keep / "bg.png")
    cw, chh = card_png(v, keep / "card.png")
    ins, fc, labs = [], [], []
    for j, (f, t0, L, sp) in enumerate(v["pieces"]):
        px = D / "px" / Path(f).name                  # заготовка 1920×1080 30 к/с, ключевой кадр каждые 0,5 с
        f = str(px.relative_to(ROOT)) if px.exists() and not (D / "px" / (Path(f).name + ".part")).exists() else f
        sw, sh = src_wh(f)
        ch = int(sh / v["zoom"]) // 2 * 2
        cwid = int(ch * W / BAND_H) // 2 * 2
        cx = int((sw - cwid) * v["xoff"]) // 2 * 2
        cy = (sh - ch) // 2 // 2 * 2
        ins += ["-ss", f"{t0:.3f}", *gin(ROOT / f, (cx, cy, cwid, ch), (W, BAND_H))]
        fc.append(f"[{j}:v]select='not(eq(floor(n/{sp})\,floor((n-1)/{sp})))',setpts=N/{FPS}/TB,setsar=1,tpad=stop_mode=clone:stop={L},trim=end_frame={L},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[p{j}]")
        labs.append(f"[p{j}]")
    k = len(v["pieces"])
    fc.append(f"{''.join(labs)}concat=n={k}:v=1:a=0,setpts=N/{FPS}/TB[band]")
    # основной поток — геймплей (белые поля через pad); неподвижные надписи — две полосы поверх (loop на ОСНОВНОМ
    # потоке сбивал синхронизацию overlay: повтор кадра геймплея на 123/245)
    bg = Image.open(keep / "bg.png")
    bg.crop((0, 0, W, BAND_Y)).save(keep / "top.png")
    bg.crop((0, MONEY_Y - 8, W, MONEY_Y + 52)).save(keep / "money.png")
    ins += ["-framerate", str(FPS), "-i", str(keep / "top.png")]
    fc.append(f"[{k}:v]format=yuv420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB[top]")
    fc.append(f"[band]pad={W}:{H}:0:{BAND_Y}:white[b0]")
    fc.append(f"[b0][top]overlay=0:0:format=yuv420[b1]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "card.png")]
    n0 = v["card_n"]
    fc.append(f"[{k + 1}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[cd]")
    # выезд снизу за 9 кадров (ease-out), дальше стоит
    fc.append(f"[b1][cd]overlay={X0}:'{CARD_Y}+90*pow(max(0,1-(n-{n0})/9),2)':enable='gte(n,{n0})':eval=frame:format=yuv420[b2]")
    bh = round(252 * BAN_W / 984 / 2) * 2
    ins += ["-stream_loop", "-1", "-i", str(BANNER_CROP)]
    fc.append(f"[{k + 2}:v]fps={FPS},format=yuva420p,trim=end_frame={NF},setpts=PTS-STARTPTS,scale={BAN_W}:{bh}[bn]")
    fc.append(f"[b2][bn]overlay={(W - BAN_W) // 2}:{BAN_Y}:format=yuv420[b3]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "money.png")]
    fc.append(f"[{k + 3}:v]format=yuv420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB[mn]")
    fc.append(f"[b3][mn]overlay=0:{MONEY_Y - 8}:format=yuv420,format=yuv420p[v]")
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{k + 4}:a", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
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
    bad = G.bad_frames(tmp)
    if bad:                                           # повтор/пустой кадр — в папку не кладём, пересборка другим вариантом
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def qa_sheet() -> None:
    """QA раскладки: безопасная зона поверх кадра с самыми длинными текстами."""
    from core.safe_zones import draw_overlay
    out = WORK / "qa"
    out.mkdir(parents=True, exist_ok=True)
    for i in range(len(PAIRS)):
        v = variant(random.Random(i), i)
        v["cap_px"] = 68
        static_png(v, out / f"bg{i}.png")
        card_png(v, out / f"card{i}.png")
        im = Image.open(out / f"bg{i}.png").convert("RGBA")
        im.paste((90, 110, 140, 255), (0, BAND_Y, W, BAND_Y + BAND_H))
        bh = round(252 * BAN_W / 984 / 2) * 2
        im.paste((70, 70, 70, 255), ((W - BAN_W) // 2, BAN_Y, (W + BAN_W) // 2, BAN_Y + bh))
        im.alpha_composite(Image.open(out / f"card{i}.png"), (X0, CARD_Y))
        draw_overlay(im).save(out / f"qa{i}.png")


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))
    jobs = [0, 1, 2, 3, 4, 0]

    def one(t):
        j, pair = t
        v = variant(rng, pair)
        dest = out / f"1806_t{j + 1}_p{pair + 1}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, enumerate(jobs)))
    for dest, v in res:
        print(dest.name, [(Path(f).stem, t0, L, sp) for f, t0, L, sp in v["pieces"]], "брак", len(G.bad_frames(dest)),
              flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1806_os_comment.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"onestate_comment_{plat.lower()}_{i + 1:03d}_1806.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1806)) & 0xFFFFFFFF)
        pair = (i + (2 if plat == "YT" else 0)) % len(PAIRS)
        for _ in range(5):
            try:
                render(variant(rng, pair), dest)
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
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1806 OneState comment: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.qa:
        qa_sheet()
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
