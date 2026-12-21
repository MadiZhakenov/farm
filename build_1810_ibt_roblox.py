#!/usr/bin/env python3
"""1810 Idle Bank Tycoon · «roblox tycoon who?» (ТЗ 26.11, запуск 27.11): 500 TT + 500 YT, 9:16, ~8–8,5 с.

  0.0–2.5  лицо креатора — наша новая база (1983: downloads/1983/proxy, окна реакций build_1983_jj_snap.SELFIE;
           юзер 27.11 выбрал её) + белая плашка TikTok сверху (как в рефах клиента IBT_4A_*), текст ТЗ дословно.
  2.5–8.x  геймплей IBT ×4 (заготовки downloads/1807/x4, каждый 8-й кадр 59,94 → 30 к/с, без повторов): только моменты
           с действием (всплески денег / апгрейды, lib7), куски 0,4–0,8 с, первый — крупный всплеск с тряской;
           зум ≤ 1,35; кусок проверяется на повторы кадров (1834 clean) — «без зависаний, пауз и стояния» (ТЗ).
           Внизу растёт зелёный счётчик денег (как в рефах). Плашка — весь ролик.
  Звук — забавная музыка без Content ID (noCID funk/hip-hop), трендовый звук клиент добавит в TikTok.

  python build_1810_ibt_roblox.py --test
  python build_1810_ibt_roblox.py --batch --tt 500 --yt 500 --jobs 10
"""
from __future__ import annotations

import argparse
import random
import shutil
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
import build_1797_ibt as I  # noqa: E402  (шрифт TikTok + эмодзи, звук)
import build_1807_ibt_rich as R  # noqa: E402  (×4 заготовки, моменты, геометрия кусков)
import build_1983_jj_snap as B  # noqa: E402  (база лиц 1983 + окна реакций)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / "1810"
FOLDER = {"TT": "1810_kolibri_roblox_TT_500", "YT": "1810_kolibri_roblox_YT_500"}
NFACE = 75                                                    # лицо 2,5 с
PLATE_Y = 250                                                 # плашка сверху, как в рефе (рамка 9:16: y ≥ 200)
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
BEDS = [NOCID / f for f in ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop90s_617537.mp3")]
# ТЗ дословно, переносы по смыслу
TEXTS = [["once a tycoon kid,", "always a tycoon kid"],
         ["ROBLOX TYCOON WHO?? 😭"],
         ["roblox tycoon kids at 25:"],
         ["roblox tycoon with a 9 to 5 💀💀💀"],
         ["we really went from playing", "roblox tycoons after school", "to playing them after work lollll 🤡🤡"],
         ["okay but does anyone else get", "the same dopamine from tycoon games", "as they did when they were 12 😭😭😭"],
         ["the roblox tycoon kids really grew up", "and found a new place", "to build their empire"]]


def plate(ti: int, px: int) -> tuple[Path, int, int]:
    """Белая плашка TikTok с чёрным текстом (как в рефах клиента), с мягкой тенью; проверка рамки 9:16."""
    import hashlib
    lines = TEXTS[ti]
    d = WORK / "plates"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{hashlib.md5(('|'.join(lines) + str(px)).encode()).hexdigest()[:12]}.png"
    if not p.exists():
        while px > 36 and max(I.line_w(I.font(px), ln) for ln in lines) > 720:
            px -= 2
        f = I.font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.12)
        tw = max(I.line_w(f, ln) for ln in lines)
        th = adv * (len(lines) - 1) + asc + desc
        padx, pady, r = round(px * 0.4), round(px * 0.16), round(px * 0.3)
        bw, bh = round(tw + 2 * padx), round(th + 2 * pady)
        img = Image.new("RGBA", (bw + 30, bh + 34), (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((15, 19, 15 + bw, 19 + bh), radius=r, fill=(0, 0, 0, 70))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(img).rounded_rectangle((15, 15, 15 + bw, 15 + bh), radius=r, fill=(255, 255, 255, 252))
        for i, ln in enumerate(lines):
            I.draw_line(img, 15 + bw / 2, 15 + pady + i * adv + asc - round(px * 0.04), ln, f, (14, 14, 14, 255))
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(img, ((W - img.width) // 2, PLATE_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"плашка вне безопасной зоны: {lines} {bad}")
        tmp = p.with_suffix(f".{time.time_ns()}.png")
        img.save(tmp)
        tmp.replace(p)
    with Image.open(p) as im:
        return p, im.width, im.height


_MOT: dict = {}


def clean(f: str, t: float, n: int) -> bool:
    """Кусок ×4 без повторов кадров (как bad_frames: соседние кадры почти равны) и без «стояния» (среднее движение
    ≥ 1,2): карта движения заготовок output/_work/1810/x4_motion.npz (разность соседних кадров 54×96)."""
    if not _MOT:
        _MOT.update(np.load(WORK / "x4_motion.npz"))
    d = _MOT[f]
    s = round(max(0.0, t) / 4 * FPS)
    if s + n + 2 >= len(d):
        return False
    w = d[max(1, s - 1):s + n + 2]
    return bool(w.min() >= 0.5 and d[s:s + n].mean() >= 1.2)       # 0.5: почти-повтор при зуме = повтор (27.11)


def variant(rng: random.Random, ti: int) -> dict:
    s = rng.choice(B.SELFIE)
    ng = int(round(rng.uniform(5.5, 6.0) * FPS))              # игра 5,5–6 с
    hn = rng.randint(24, 30)
    mons = []
    while not mons:                                            # хук: всплеск денег без повторов кадров и с движением
        hook_f = rng.choice(["B03", "B06", "NEW", "NEW"])
        mons = [m for m in R.moments(hook_f) if m[1] == "money" and clean(hook_f, m[0] - 0.6, hn)]
    h = rng.choice(mons)
    cuts = [(hook_f, h[0] - 0.6, hn, round(rng.uniform(1.2, 1.32), 3), h[2], h[3], rng.random() < .6)]
    left = ng - hn
    order = rng.choice([["B03", "B06"], ["B06", "B11"], ["NEW", "B03"], ["B03", "B11"], ["NEW"], ["NEW", "B06"]])
    pool = []
    for f in order:
        ms = R.moments(f)
        k = rng.randint(0, max(0, len(ms) - 40))
        pool += [(f,) + m for m in ms[k:k + 40]]
    j = 0
    while left > 0 and j < len(pool):
        f, t, kind, cx, cy = pool[j]
        j += rng.randint(2, 4)
        n = min(left, rng.randint(12, 24))
        if left - n < 10:
            n = left
        if not clean(f, t - 0.4, n):
            continue
        z = round(rng.uniform(1.2, 1.35), 3) if kind == "money" else round(rng.uniform(1.08, 1.2), 3)
        cuts.append((f, t - 0.4, n, z, cx, cy, kind == "money" and rng.random() < 0.5))
        left -= n
    while left > 0:                                            # пул кончился — чистое окно с движением из любого файла
        f = rng.choice(["B03", "B06", "B11", "NEW"])
        n = left if left <= 24 else rng.randint(12, 24)
        t = rng.uniform(R.SKIP0[f], len(np.load(WORK / "x4_motion.npz")[f]) / FPS * 4 - 10)
        if clean(f, t, n):
            cuts.append((f, t, n, round(rng.uniform(1.0, 1.15), 3), .5, .5, False))
            left -= n
    return dict(ti=ti, sclip=s[0], st=round(s[1] + rng.uniform(0, 0.3), 2), mir=rng.random() < 0.5,
                fz=round(rng.uniform(1.0, 1.1), 3), cuts=cuts, px=rng.choice([46, 50, 54]),
                bed=str(rng.choice(BEDS)), bed_t=round(rng.uniform(5, 40), 2), seed=rng.randrange(10 ** 9),
                cpx=rng.choice([104, 112, 120]), cnt0=rng.uniform(1.2e6, 4.8e6),
                cnt1=rng.choice([1.0e9, 2.2e8 * rng.uniform(1, 1.5), 3.1e9 * rng.uniform(0.9, 1.3)]))


def build_audio(v: dict, n_frames: int, dest: Path) -> None:
    n = n_frames * SR // FPS
    bed = I.load_audio(Path(v["bed"]), v["bed_t"], n / SR)[:n]
    if len(bed) < n:
        bed = np.concatenate([bed, np.zeros((n - len(bed), 2), np.float32)])
    fi, fo = int(0.15 * SR), int(0.4 * SR)
    bed[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    bed[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    bed *= 10 ** ((-14 - I.loud_db(bed)) / 20)
    bed = (0.92 * np.tanh(bed / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(bed, -1, 1) * 32767).astype("<i2").tobytes())


def counter_frames(v: dict, ng: int, dest: Path) -> None:
    """Счётчик только на игре: кадры 0..NFACE-1 прозрачные, дальше — R.counter_frames (растёт, ступеньки на склейках)."""
    tmp = dest / "_g"
    R.counter_frames(dict(v), ng, tmp)
    blank = Image.new("RGBA", (R.CNT_W, R.CNT_H), (0, 0, 0, 0))
    for k in range(NFACE):
        blank.save(dest / f"c{k:04d}.png", compress_level=1)
    for k in range(ng):
        (tmp / f"c{k:04d}.png").replace(dest / f"c{NFACE + k:04d}.png")
    tmp.rmdir()


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    ng = sum(c[2] for c in v["cuts"])
    nf = NFACE + ng
    build_audio(v, nf, keep / "a.wav")
    # лицо: база 1983 (1080×1920 30 к/с), лёгкий зум, зеркало
    fw, fh = int(W / v["fz"]) // 2 * 2, int(H / v["fz"]) // 2 * 2
    hf = ",hflip" if v["mir"] else ""
    ins = ["-ss", f"{v['st']:.2f}", "-t", f"{NFACE / FPS + 0.3:.2f}",
           *R.gin(B.base_clip(v["sclip"]), crop=((W - fw) // 2 // 2 * 2, (H - fh) // 2 // 2 * 2, fw, fh), resize=(W, H))]
    fc = [f"[0:v]setpts=N/{FPS}/TB{hf},setsar=1,tpad=stop_mode=clone:stop={NFACE},trim=end_frame={NFACE},"
          f"setpts=PTS-STARTPTS,format=yuv420p[p0]"]
    labels = ["[p0]"]
    for k, (f, t, n, z, cx, cy, sh) in enumerate(v["cuts"], 1):
        crop, owh = R.piece_geom(z, cx, cy, sh)
        ins += ["-ss", f"{max(0.0, t / 4):.3f}", "-t", f"{n / FPS + 0.3:.3f}",
                *R.gin(R.X4 / f"{f}.mp4", crop=crop, resize=owh if crop else None)]
        fc.append(R.piece_filter(k, n, 1, sh, owh if crop else None, f"p{k}"))
        labels.append(f"[p{k}]")
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    counter_frames(v, ng, keep / "cnt")
    pp, pw, ph = plate(v["ti"], v["px"])
    pi = len(labels)
    ins += ["-framerate", str(FPS), "-i", str(keep / "cnt" / "c%04d.png"), "-i", str(pp), "-i", str(keep / "a.wav")]
    fc.append(f"[{pi}:v]format=rgba,setpts=PTS-STARTPTS[cn];[base][cn]overlay={(W - R.CNT_W) // 2}:{R.CNT_Y}:"
              f"format=yuv420[bc]")
    fc.append(f"[{pi + 1}:v]format=rgba[pl];[bc][pl]overlay={(W - pw) // 2}:{PLATE_Y},format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{pi + 2}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    tmp.replace(dest)
    shutil.rmtree(keep, ignore_errors=True)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1810)

    def one(ti):
        v = variant(rng, ti)
        dest = out / f"1810_t{ti + 1}_{v['sclip'][:12]}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(7) as ex:
        res = list(ex.map(one, range(len(TEXTS))))
    for dest, v in res:
        b = G.bad_frames(dest)
        print(dest.name, f"{(NFACE + sum(c[2] for c in v['cuts'])) / FPS:.1f} с", "кусков игры", len(v["cuts"]),
              "брак", b[:6] or "нет", flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1810_ibt_roblox.py")
    for ti in range(len(TEXTS)):                               # плашки заранее — без гонки потоков/машин
        for px in (46, 50, 54):
            plate(ti, px)
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"1810_kolibri_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(i * 7 + (1 if plat == "YT" else 0) + 18100)
        ti = (i + (3 if plat == "YT" else 0)) % len(TEXTS)
        for _ in range(5):
            try:
                render(variant(rng, ti), dest)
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
        prog("1810 Kolibri roblox: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
