#!/usr/bin/env python3
"""1835 Vibe City (pt-BR, RPVIBE) — ТЗ 27.11: найти ТЗ ролика @sienna_gold 7711269163540466951 (это 1670: «pov: só parei pra
ver o que tava rolando», одна сцена с машиной на весь экран, плашка «RPVIBE · Código na descrição 👇» на ~7,5 с,
#vibecitymove1) и по нему сделать немного другую концепцию. 500 TT + 500 YT.

Правила юзера: формат как у 1816 Vibe City — квадрат 1:1 посередине, сверху и снизу чёрное (тайтл сверху на чёрном);
на плашке промокода видео НЕ останавливается — всё идёт дальше; промокод — в названии папки.

Концепция (сдвиг от 1670): не одна сцена, а «эскалация» — два момента с машинами подряд (спокойно → хаос), тайтл-«pov»
про RP без плана (pt-BR, наши), склейка на ~6,5 с; плашка RPVIBE «выпрыгивает» поверх идущего видео на 1,5 с.
Моменты — заготовки машин 1693 (downloads/night_1122/1693_proxy_v2, 44 клипа 1724×1180 30 к/с со звуком игры).
Зум окна ≤ 1,35 (берём 1,0–1,15). Звук: звук игры + забавная музыка (одобренные для Vibe City: dustytrail/quirky/silly).

  python build_1835_vibecity.py --test
  python build_1835_vibecity.py --batch --tt 500 --yt 500 --jobs 10
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (TikTok Sans Black + эмодзи Apple + звук)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WIN = 1080                                                   # окно 1:1
WYS = (420, 440, 460)                                        # верх окна (как 1816)
PROMO = "RPVIBE"
WORK = ROOT / "output" / "_work" / "1835"
PXD = ROOT / "downloads" / "night_1122" / "1693_proxy_v2"
FOLDER = {"TT": f"1835_vibecity_{PROMO}_TT_500", "YT": f"1835_vibecity_{PROMO}_YT_500"}
MUSIC = [ROOT / "downloads" / "matryoshka" / "music_funny" / f
         for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3")]
DUR = (12.6, 13.4)
CUT = (5.6, 7.0)                                             # склейка двух моментов
PROMO_T, PROMO_LEN = (5.0, 8.0), 1.5
YELLOW = (255, 224, 0)
# тайтлы pt-BR (наши, по смыслу 1670: зашёл в RP «просто покататься» — и понеслось)
TEXTS = [["pov: era só uma voltinha", "no Vibe City 😭"],
         ["pov: entrei no RP", "sem plano nenhum"],
         ["eu: vou só dar uma volta", "eu no Vibe City:"],
         ["pov: só fui ver o que", "tava rolando 💀"],
         ["quando você entra no RP", "sem roteiro nenhum 😂"],
         ["pov: parei no sinal", "e a história mudou"],
         ["ninguém:", "eu no Vibe City às 3 da manhã:"],
         ["pov: perdi o rumo da história", "em 5 minutos 😭"]]
# моменты: «спокойные» (начало) и «хаос» (вторая часть) — по названиям заготовок 1693
CALM = ["ra_park", "dt_park", "cl_plaza", "tu_neon", "rr_show", "c3_start", "pc_70", "rr_swerve"]
SKIP = {"cu_wrap", "cu_wrap2"}                               # меню тюнинга (винил) — не «поездка»


def clips() -> dict:
    p = WORK / "clips.json"
    if p.exists():
        return json.loads(p.read_text())
    out = {}
    for f in sorted(PXD.glob("*.mp4")):
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                 capture_output=True, text=True).stdout)
        if f.stem not in SKIP:
            out[f.stem] = round(d, 3)
    WORK.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


def title_png(ti: int, px: int, style: str, wy: int) -> tuple[Path, int, int]:
    """Тайтл над окном на чёрном: белый с тенью или жёлтый с чёрной обводкой (стили 1816 v1/v2)."""
    lines = TEXTS[ti]
    d = WORK / "layers"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"t_{hashlib.md5(f'{ti}|{px}|{style}|{wy}'.encode()).hexdigest()[:12]}.png"
    if not p.exists():
        while px > 50 and max(I.line_w(I.font(px), ln) for ln in lines) > 780:
            px -= 2
        f = I.font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.14)
        th = adv * (len(lines) - 1) + asc + desc
        y0 = max(205, wy - 40 - th)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if style == "white":
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            for i, ln in enumerate(lines):
                I.draw_line(sh, W / 2 + 4, y0 + i * adv + asc + 5, ln, f, (0, 0, 0, 170))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
            for i, ln in enumerate(lines):
                I.draw_line(img, W / 2, y0 + i * adv + asc, ln, f, (255, 255, 255, 255))
        else:                                                # жёлтый + чёрная обводка
            txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            for i, ln in enumerate(lines):
                I.draw_line(txt, W / 2, y0 + i * adv + asc, ln, f, YELLOW + (255,))
            a = txt.getchannel("A")
            ring = a.filter(ImageFilter.MaxFilter(2 * max(4, px // 12) + 1))
            stroke = Image.new("RGBA", (W, H), (0, 0, 0, 255))
            stroke.putalpha(ring)
            img.alpha_composite(stroke)
            img.alpha_composite(txt)
        if bad := check_overlay(img):
            raise SystemExit(f"тайтл вне безопасной зоны: {lines} {bad}")
        bb = img.getbbox()
        crop = img.crop((0, bb[1], W, bb[3]))
        tmp = p.with_suffix(f".{time.time_ns()}.png")
        crop.save(tmp)
        (p.with_suffix(".y")).write_text(str(bb[1]))
        try:                                                 # другая машина/поток уже положил тот же слой
            tmp.replace(p)
        except PermissionError:
            tmp.unlink(missing_ok=True)
    with Image.open(p) as im:
        return p, int(p.with_suffix(".y").read_text()), im.height


def promo_pngs(wy: int) -> list[Path]:
    """Плашка «RPVIBE · Código na descrição 👇» (оранжевая, чёрный текст, как в 1670) — 5 кадров «выпрыгивания»."""
    d = WORK / "layers"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for sc in (0.55, 0.8, 1.06, 1.1, 1.0):
        p = d / f"promo_{wy}_{sc:.2f}.png"
        if not p.exists():
            txt = f"{PROMO} · Código na descrição 👇"
            px = round(42 * sc)
            while True:                                      # плашка (с тенью) — внутри рамки 9:16 (x 140–940)
                f = I.font(px)
                tw = I.line_w(f, txt)
                padx, pady = round(px * 0.55), round(px * 0.38)
                bw, bh = round(tw + 2 * padx), round(px + 2 * pady)
                if bw <= 740 * min(1.0, sc) or px < 20:
                    break
                px -= 1
            img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            cx, cy = W // 2, wy + 150
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((cx - bw // 2, cy - bh // 2 + 6, cx + bw // 2, cy + bh // 2 + 6),
                                                 radius=bh // 2, fill=(0, 0, 0, 110))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
            ImageDraw.Draw(img).rounded_rectangle((cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2),
                                                  radius=bh // 2, fill=(255, 168, 0, 255))
            I.draw_line(img, cx, cy + round(px * 0.36), txt, f, (10, 10, 10, 255))
            if sc == 1.0 and (bad := check_overlay(img)):
                raise SystemExit(f"плашка вне безопасной зоны: {bad}")
            tmp = p.with_suffix(f".{time.time_ns()}.png")
            img.save(tmp)
            try:
                tmp.replace(p)
            except PermissionError:
                tmp.unlink(missing_ok=True)
        out.append(p)
    return out


def variant(rng: random.Random, ti: int) -> dict:
    C = clips()
    dur = round(rng.uniform(*DUR) * FPS) / FPS
    for _ in range(200):
        a = rng.choice(CALM if rng.random() < 0.7 else list(C))
        b = rng.choice([k for k in C if k != a and k not in CALM] or list(C))
        la = round(rng.uniform(*CUT) * FPS) / FPS
        lb = dur - la
        if C[a] >= la + 0.3 and C[b] >= lb + 0.3:
            break
    sa = round(rng.uniform(0, C[a] - la - 0.2), 2)
    sb = round(rng.uniform(0, C[b] - lb - 0.2), 2)
    wy = rng.choice(WYS)
    pt = round(min(max(la - 0.6 + rng.uniform(-0.4, 0.8), PROMO_T[0]), PROMO_T[1]), 2)
    pieces = []
    for clip, s, ln in ((a, sa, la), (b, sb, lb)):
        z = round(rng.uniform(1.0, 1.15), 3)
        side = int(1180 / z) // 2 * 2
        x0 = int(min(max((1724 - side) / 2 + rng.uniform(-180, 180), 0), 1724 - side)) // 2 * 2
        y0 = (1180 - side) // 2 // 2 * 2
        pieces.append(dict(clip=clip, s=s, n=round(ln * FPS), crop=(x0, y0, side, side), z=z))
    return dict(ti=ti, pieces=pieces, nf=sum(p["n"] for p in pieces), wy=wy, promo_t=pt,
                px=rng.choice([80, 86, 92]), style=rng.choice(["white", "yellow"]), mir=rng.random() < 0.3,
                music=str(rng.choice(MUSIC)), mus_t=round(rng.uniform(3, 40), 2))


def build_audio(v: dict, dest: Path) -> None:
    n = v["nf"] * SR // FPS
    parts = []
    for p in v["pieces"]:
        a = I.load_audio(PXD / f"{p['clip']}.mp4", p["s"], p["n"] / FPS)[:p["n"] * SR // FPS]
        if len(a) < p["n"] * SR // FPS:
            a = np.concatenate([a, np.zeros((p["n"] * SR // FPS - len(a), 2), np.float32)])
        fd = int(0.03 * SR)
        a[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
        a[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        parts.append(a)
    game = np.concatenate(parts)[:n]
    if I.loud_db(game) > -60:
        game *= 10 ** ((-21 - I.loud_db(game)) / 20)
    mu = I.load_audio(Path(v["music"]), v["mus_t"], n / SR)[:n]
    if len(mu) < n:
        mu = np.concatenate([mu, np.zeros((n - len(mu), 2), np.float32)])
    mu *= 10 ** ((-17 - I.loud_db(mu)) / 20)
    mix = game + mu
    fi, fo = int(0.1 * SR), int(0.5 * SR)
    mix[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    mix *= 10 ** ((-14 - I.loud_db(mix)) / 20)
    mix = (0.92 * np.tanh(mix / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    ins, fc, labs = [], [], []
    hf = ",hflip" if v["mir"] else ""
    for k, p in enumerate(v["pieces"]):
        ins += ["-ss", f"{p['s']:.2f}", "-t", f"{p['n'] / FPS + 0.3:.2f}",
                *G.gpu_input(PXD / f"{p['clip']}.mp4", crop=p["crop"], resize=(WIN, WIN))]
        fc.append(f"[{k}:v]setpts=N/{FPS}/TB{hf},setsar=1,tpad=stop_mode=clone:stop=6,trim=end_frame={p['n']},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[s{k}]")
        labs.append(f"[s{k}]")
    fc.append("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,setpts=N/{FPS}/TB,"
              f"pad={W}:{H}:0:{v['wy']}:black,setsar=1[bg]")
    tp, ty, _ = title_png(v["ti"], v["px"], v["style"], v["wy"])
    pr = promo_pngs(v["wy"])
    ti = len(labs)
    ins += ["-i", str(tp)] + sum((["-i", str(p)] for p in pr), [])
    fc.append(f"[{ti}:v]format=rgba[tt];[bg][tt]overlay=0:{ty}[o0]")
    cur, f0 = "o0", round(v["promo_t"] * FPS)
    spans = [(f0, f0), (f0 + 1, f0 + 1), (f0 + 2, f0 + 2), (f0 + 3, f0 + 3), (f0 + 4, f0 + round(PROMO_LEN * FPS))]
    for j, (a, b) in enumerate(spans):
        fc.append(f"[{ti + 1 + j}:v]format=rgba[pp{j}];[{cur}][pp{j}]overlay=0:0:enable='between(n,{a},{b})'[o{j + 1}]")
        cur = f"o{j + 1}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    ai = ti + 1 + len(pr)
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(keep / "a.wav"), "-filter_complex_script",
           str(keep / "graph.txt"), "-map", "[v]", "-map", f"{ai}:a", "-frames:v", str(v["nf"]), *G.NVENC,
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-t", f"{v['nf'] / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1000:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(v["nf"]):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {v['nf']}")
    tmp.replace(dest)
    import shutil
    shutil.rmtree(keep, ignore_errors=True)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1835)

    def one(ti):
        v = variant(rng, ti)
        dest = out / f"1835_t{ti + 1}_{v['pieces'][0]['clip']}_{v['pieces'][1]['clip']}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, range(len(TEXTS))))
    for dest, v in res:
        print(dest.name, f"{v['nf'] / FPS:.1f} с, промо {v['promo_t']} с, брак", G.bad_frames(dest)[:6] or "нет",
              flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1835_vibecity.py")
    for wy in WYS:                                           # слои заранее — без гонки потоков/машин
        promo_pngs(wy)
        for ti in range(len(TEXTS)):
            for px in (80, 86, 92):
                for st in ("white", "yellow"):
                    title_png(ti, px, st, wy)
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"1835_vibecity_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        ti = (i + (4 if plat == "YT" else 0)) % len(TEXTS)
        for k in range(5):
            try:
                render(variant(random.Random(f"{plat}-{i}-{k}"), ti), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1835 Vibe City: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
