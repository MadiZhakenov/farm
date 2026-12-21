#!/usr/bin/env python3
"""1807 Idle Bank Tycoon · Gameplay stream edits (ТЗ 26.11): 10–12 с, 9:16, 1080×1920 30 к/с.

  • Хук 1–1,5 с: всплеск денег крупно (зум на сумму) + лёгкая тряска, голос стартует сразу («OH MY GOD…»).
  • Геймплей ×4 (каждый 8-й кадр исходника 59,94 к/с — точная скорость, без повторов), склейки 0,5–1 с,
    по порядку игрового времени (сумма растёт), зумы на деньги/баланс, тряска на крупных всплесках.
  • Финал 1,5–2 с: новый банк (NEXT BANK + карта) / 220.15M / 139.22T (из Calibri, build_calibri_reels FINALS).
  • Озвучка — ElevenLabs (юзер): downloads/1807/vo, реплики 1–6 по ТЗ; подпись ТЗ к реплике — тонкая белая плашка.
  • Звук: голос громко, музыка тихо (noCID), если после голоса есть место — мем «OMG / OH MY GOD» на финале.
Геймплей пока — исходники Calibri (downloads/calibri/src, тот же IBT); клипы клиента из Dropbox качаются.

  python build_1807_ibt_rich.py --test
  python build_1807_ibt_rich.py --batch --tt 500 --yt 500 --jobs 10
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
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (шрифт TikTok + эмодзи, звук)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1807"
CAL = ROOT / "downloads" / "calibri"
WORK = ROOT / "output" / "_work" / "1807"
FOLDER = {"TT": "1807_kolibri_rich_TT_500", "YT": "1807_kolibri_rich_YT_500"}
SRCF = {"B03": CAL / "src" / "IBT_bank-03.mp4", "B06": CAL / "src" / "IBT_bank-06.mp4",
        "B11": CAL / "src" / "IBT_bank-11.mp4", "NEW": CAL / "src" / "IBT_new-account.mp4.mp4"}
SFPS = 60000 / 1001
def gin(path: Path, crop=None, resize=None) -> list:
    """gpu_input с 6 буферами распаковщика вместо 25: ~15 распаковщиков на ролик — иначе всплески видеопамяти до 7,9 ГБ."""
    a = G.gpu_input(path, crop=crop, resize=resize)
    i = a.index("-c:v")
    return a[:i + 2] + ["-surfaces", "6"] + a[i + 2:]


X4 = D / "x4"                                                # заготовки ×4: каждый 8-й кадр исходника, 30 к/с (один раз)
STEP = 8                                                     # ×4 при выводе 30 к/с из 59,94
SKIP0 = {"B03": 30.0, "B06": 25.0, "B11": 25.0, "NEW": 190.0}  # заставки/загрузки — не берём
# финалы (файл, от, до, шаг кадров, зум, центр x, центр y) — из Calibri FINALS_SHORT, скорость округлена до точной
# юзер 26.11: финал — повышение уровня / награды (LEVEL UP → звезда → REWARDS), шаг 2 (×1) на награде — читается
FINALS = {
    "lvl5": [("NEW", 821.8, 823.4, 8, 1.15, .5, .62), ("NEW", 823.5, 826.0, 4, 1.0, .5, .5),
             ("NEW", 827.6, 829.2, 2, 1.0, .5, .5)],
    "lvl98": [("B06", 434.8, 437.2, 8, 1.15, .55, .3), ("B06", 437.3, 438.9, 4, 1.0, .5, .5),
              ("B06", 439.2, 439.9, 2, 1.0, .5, .5)],
    "bank_reward": [("NEW", 840.0, 841.4, 8, 1.1, .5, .5), ("NEW", 841.5, 843.6, 2, 1.0, .5, .5)],
}
# ещё повышения уровня (поиск экрана LEVEL UP, проверено листом lvl_all.jpg): подводка ×4 → вспышка → звезда с уровнем
for _f, _ts in {"B03": [259.0, 370.0, 502.5, 576.5],
                "B06": [172.0, 240.0, 286.0, 329.5, 379.0, 480.0, 515.5, 628.5, 677.5, 710.0, 778.5, 815.0],
                "B11": [173.0, 318.5, 441.5, 529.5]}.items():
    for _t in _ts:
        FINALS[f"lvl_{_f}_{_t:g}"] = [(_f, _t - 2.2, _t - 0.45, 8, 1.15, .5, .6), (_f, _t - 0.4, _t + 1.4, 2, 1.0, .5, .5)]
VO_DIR = D / "vo"
LINE_STARTS = [1.38, 14.34, 26.4, 36.68, 47.54, 57.86]       # liam_01_1.mp3: 6 реплик подряд (номера зачитаны — режем)
LABELS = [13.16, 25.06, 35.3, 46.0, 56.66, 99.0]
CAPS = [["MY FINANCIAL FREEDOM", "ERA FINALLY 😭😭😭"],
        ["my 12 year old self", "would be so proud"],
        ["me trying to understand where", "all this money is coming from"],
        ["just one more upgrade", "before bed"],
        ["THE GRIND NEVER", "STOPSSSS 🫠"],
        ["this is what my financial", "stability would look like lol 💀"]]
CAP_Y = 400                                                  # ниже игрового HUD, выше панели апгрейдов (Calibri: 380–710)
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
BEDS = [NOCID / f for f in ("funk_503900.mp3", "funk_527077.mp3", "hiphop90s_617537.mp3", "hiphop_525029.mp3",
                            "phonk_633169.mp3")]
MEME = [(CAL / "sounds" / "omg.mp3", 2.45, 3.95), (CAL / "sounds" / "ohmygod.mp3", 3.3, 4.95)]


# ---------------- озвучка ----------------
def vo_lines() -> list[tuple[Path, float, float]]:
    """(файл, начало, конец) для реплик 1–6; сейчас один файл Liam со всеми репликами."""
    src = VO_DIR / "liam_01_1.mp3"
    words = json.loads((VO_DIR / "liam_all.json").read_text(encoding="utf-8"))
    out = []
    for i, s in enumerate(LINE_STARTS):
        last = max(e for a, e, _ in words if s - 0.05 <= a < LABELS[i])
        out.append((src, s - 0.08, min(last + 0.35, LABELS[i] - 0.05)))
    return out


# ---------------- подпись ----------------
def slim_plate(lines: list[str], px: int) -> tuple[Path, int, int]:
    d = WORK / "plates"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{abs(hash(tuple(lines))) % 10 ** 10}_{px}.png"
    if not p.exists():
        while px > 40 and max(I.line_w(I.font(px), ln) for ln in lines) > 720:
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
        full.alpha_composite(img, ((W - img.width) // 2, CAP_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"подпись вне безопасной зоны: {lines} {bad}")
        img.save(p)
    with Image.open(p) as im:
        return p, im.width, im.height


# ---------------- план ----------------
_LIB: dict = {}


def lib() -> dict:
    if not _LIB:
        _LIB.update(json.loads((CAL / "lib7.json").read_text(encoding="utf-8")))
    return _LIB


def moments(f: str) -> list[tuple[float, str, float, float]]:
    """(t, вид, cx, cy) — всплески денег и нажатия апгрейда в файле, после заставки."""
    L = lib()
    name = SRCF[f].name
    out = [(m["t"], "money", m["cx"], m["cy"]) for m in L["money"].get(name, [])]
    out += [(m["t"], "panel", .5, .55) for m in L["panel"].get(name, [])]
    return sorted(x for x in out if x[0] > SKIP0[f])


def variant(rng: random.Random, ti: int) -> dict:
    src, a, b = vo_lines()[ti]
    vo_len = b - a
    nf = int(round(min(12.0, max(10.0, vo_len + rng.uniform(0.5, 1.2))) * FPS))
    final = rng.choice(list(FINALS))
    fin = [(f, s, e, st, z, cx, cy) for f, s, e, st, z, cx, cy in FINALS[final]]
    fin_nf = sum(int((e - s) * SFPS) // st for _, s, e, st, *_ in fin)
    # хук: самый сильный всплеск денег
    hook_f = rng.choice(["B03", "B06", "NEW"])
    mons = [m for m in moments(hook_f) if m[1] == "money"]
    top = sorted(mons, key=lambda m: -1)[: max(1, len(mons))]
    h = rng.choice(top)
    cuts = [(hook_f, h[0] - 0.6, rng.randint(36, 45), round(rng.uniform(1.22, 1.32), 3), h[2], h[3], True)]
    left = nf - cuts[0][2] - fin_nf
    # середина: один-два файла по порядку игрового времени (сумма растёт)
    order = rng.choice([["B03", "B06"], ["B06", "B11"], ["NEW", "B03"], ["B03", "B11"], ["NEW"]])
    pool = []
    for f in order:
        ms = moments(f)
        k = rng.randint(0, max(0, len(ms) - 40))
        pool += [(f,) + m for m in ms[k:k + 40]]
    j = 0
    while left > 0 and j < len(pool):
        f, t, kind, cx, cy = pool[j]
        n = min(left, rng.randint(15, 30))
        if left - n < 12:
            n = left
        z = round(rng.uniform(1.2, 1.35), 3) if kind == "money" else round(rng.uniform(1.08, 1.2), 3)
        shake = kind == "money" and rng.random() < 0.5
        cuts.append((f, t - 0.4, n, z, cx, cy, shake))
        left -= n
        j += rng.randint(2, 4)
    while left > 0:                                       # добить, если пул кончился
        f, t, n0, z, cx, cy, sh = cuts[-1]
        cuts.append((f, t + n0 * STEP / SFPS, min(30, left), 1.0, .5, .5, False))
        left -= min(30, left)
    return dict(ti=ti, nf=nf, cuts=cuts, fin=fin, vo=(str(src), a, b), px=rng.choice([52, 56, 60]),
                bed=str(rng.choice(BEDS)), bed_t=round(rng.uniform(5, 40), 2), meme=rng.randrange(len(MEME)),
                final=final, seed=rng.randrange(10 ** 9), cpx=rng.choice([104, 112, 120]),
                cnt0=rng.uniform(1.2e6, 4.8e6), cnt1=rng.choice([1_000_000_000, 1_000_000_000, 2.2e8 * rng.uniform(1, 1.5),
                                                                   3.1e9 * rng.uniform(0.9, 1.3)]))


# ---------------- звук ----------------
def build_audio(v: dict, dest: Path) -> None:
    n = v["nf"] * SR // FPS
    out = np.zeros((n, 2), np.float32)
    src, a, b = v["vo"]
    vo = I.load_audio(Path(src), a, b - a)
    vo *= 10 ** ((-11 - I.loud_db(vo)) / 20)
    k0 = int(0.05 * SR)
    e = min(n, k0 + len(vo))
    out[k0:e] += vo[: e - k0]
    vo_end = e
    mp, ms, me = MEME[v["meme"]]
    room = n - vo_end
    if room > int(0.9 * SR):
        mm = I.load_audio(mp, ms, me - ms)
        mm *= 10 ** ((-14 - I.loud_db(mm)) / 20)
        s = vo_end + int(0.1 * SR)
        e2 = min(n, s + len(mm))
        out[s:e2] += mm[: e2 - s]
    bed = I.load_audio(Path(v["bed"]), v["bed_t"], n / SR)[:n]
    if len(bed) < n:
        bed = np.concatenate([bed, np.zeros((n - len(bed), 2), np.float32)])
    bed *= 10 ** ((-30 - I.loud_db(bed)) / 20)
    out += bed
    fo = int(0.35 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-13 - I.loud_db(out)) / 20)
    out = (0.92 * np.tanh(out / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- счётчик денег (как в примерах клиента 3A: крупный зелёный, растёт каждый кадр) ----------------
CNT_Y = 1230
CNT_W, CNT_H = 1000, 190


def counter_frames(v: dict, nf: int, dest: Path) -> None:
    """Кадры счётчика (полоса 1000×190): экспонента от start до end, ступеньки на склейках + дрожание шага."""
    dest.mkdir(parents=True, exist_ok=True)
    rng = random.Random(v["seed"])
    a, b = np.log10(v["cnt0"]), np.log10(v["cnt1"])
    bounds = np.cumsum([c[2] for c in v["cuts"]])
    vals, cur = [], v["cnt0"]
    for k in range(nf):
        t = k / max(1, nf - 1)
        target = 10 ** (a + (b - a) * (t ** 1.25))
        bump = 1.0 + (0.035 if (k in set(bounds.tolist())) else 0.0)
        cur = max(cur * bump, target * rng.uniform(0.995, 1.005))
        vals.append(int(cur))
    vals[-1] = int(v["cnt1"])
    f = I.font(v["cpx"])
    for k, val in enumerate(vals):
        txt = f"${val:,}"
        im = Image.new("RGBA", (CNT_W, CNT_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        sc = 1.0 + (0.08 if (k in set(bounds.tolist()) or (k - 1) in set(bounds.tolist())) else 0.0)
        ff = f if sc == 1.0 else I.font(round(v["cpx"] * sc))
        d.text((CNT_W // 2 + 4, CNT_H // 2 + 6), txt, font=ff, anchor="mm", fill=(0, 0, 0, 150),
               stroke_width=max(6, ff.size // 10), stroke_fill=(0, 0, 0, 150))
        d.text((CNT_W // 2, CNT_H // 2), txt, font=ff, anchor="mm", fill=(92, 232, 74, 255),
               stroke_width=max(6, ff.size // 10), stroke_fill=(16, 60, 14, 255))
        im.save(dest / f"c{k:04d}.png", compress_level=1)


# ---------------- сборка ----------------
SHAKE_PAD = 1.03                                              # тряска: распаковщик даёт кадр на 3 % больше, CPU только сдвигает


def piece_geom(z: float, cx: float, cy: float, shake: bool) -> tuple:
    """Окно для распаковщика видеокарты (cuvid -crop -resize) + размер выхода; масштаб — на видеокарте."""
    zz = z / SHAKE_PAD if shake else z
    if zz <= 1.001:
        return None, (W, H) if not shake else None
    cw, ch = int(W / zz) // 2 * 2, int(H / zz) // 2 * 2
    x0 = int(min(max(cx * W - cw / 2, 0), W - cw)) // 2 * 2
    y0 = int(min(max(cy * H - ch / 2, 0), H - ch)) // 2 * 2
    ow, oh = (round(W * SHAKE_PAD / 2) * 2, round(H * SHAKE_PAD / 2) * 2) if shake else (W, H)
    return (x0, y0, cw, ch), (ow, oh)


def piece_filter(idx: int, nf: int, step: int, shake: bool, out_wh, lab: str) -> str:
    sh = ""
    if shake and out_wh and out_wh[0] > W:
        mx, my = (out_wh[0] - W) // 2, (out_wh[1] - H) // 2
        a = min(14, mx, my)
        sh = f",crop={W}:{H}:'{mx}+{a}*sin(n*2.3)':'{my}+{a}*cos(n*1.9)'"
    sel = f"select='not(mod(n\,{step}))'," if step > 1 else ""
    return (f"[{idx}:v]{sel}setpts=N/{FPS}/TB{sh},setsar=1,"
            f"tpad=stop_mode=clone:stop={nf},trim=end_frame={nf},setpts=PTS-STARTPTS,format=yuv420p[{lab}]")


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    ins, fc, labels = [], [], []
    pieces = [(f, t, n, STEP, z, cx, cy, sh) for f, t, n, z, cx, cy, sh in v["cuts"]]
    pieces += [(f, s, int((e - s) * SFPS) // st, st, z, cx, cy, False) for f, s, e, st, z, cx, cy in v["fin"]]
    for k, (f, t, n, st, z, cx, cy, sh) in enumerate(pieces):
        crop, owh = piece_geom(z, cx, cy, sh)
        if st == STEP and (X4 / f"{f}.mp4").exists():      # ×4 — из заготовки (каждый 8-й кадр уже вшит, 30 к/с)
            ins += ["-ss", f"{max(0.0, t / 4):.3f}", "-t", f"{n / FPS + 0.3:.3f}",
                    *gin(X4 / f"{f}.mp4", crop=crop, resize=owh if crop else None)]
            fc.append(piece_filter(k, n, 1, sh, owh if crop else None, f"p{k}"))
        else:
            ins += ["-ss", f"{max(0.0, t):.3f}", "-t", f"{n * st / SFPS + 0.4:.3f}",
                    *gin(SRCF[f], crop=crop, resize=owh if crop else None)]
            fc.append(piece_filter(k, n, st, sh, owh if crop else None, f"p{k}"))
        labels.append(f"[p{k}]")
    nf_all = sum(p[2] for p in pieces)
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    pp, pw, ph = slim_plate(CAPS[v["ti"]], v["px"])
    counter_frames(v, nf_all, keep / "cnt")
    pi = len(pieces)
    ins += ["-framerate", str(FPS), "-i", str(keep / "cnt" / "c%04d.png"), "-i", str(pp), "-i", str(keep / "a.wav")]
    fc.append(f"[{pi}:v]format=rgba,setpts=PTS-STARTPTS[cn];[base][cn]overlay={(W - CNT_W) // 2}:{CNT_Y}:format=yuv420[bc]")
    cap_end = nf_all - pieces[-1][2]                        # на экране LEVEL UP / REWARDS плашку убираем — надпись игры видна
    fc.append(f"[{pi + 1}:v]format=rgba[pl];[bc][pl]overlay={(W - pw) // 2}:{CAP_Y}:enable='lt(n,{cap_end})',"
              f"format=yuv420p[v]")
    pi += 1
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{pi + 1}:a", "-frames:v", str(nf_all), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf_all / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf_all):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf_all}")
    tmp.replace(dest)


def test() -> int:
    out = WORK / "test5"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))

    def one(ti):
        v = variant(rng, ti)
        dest = out / f"1807_t{ti + 1}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, range(6)))
    for dest, v in res:
        print(dest.name, f"{v['nf'] / FPS:.1f} с", "склеек", len(v["cuts"]) + len(v["fin"]), v["final"],
              "брак", len(G.bad_frames(dest)), flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1807_ibt_rich.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"kolibri_rich_{plat.lower()}_{i + 1:03d}_1807.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1807)) & 0xFFFFFFFF)
        ti = (i + (3 if plat == "YT" else 0)) % len(CAPS)
        for _ in range(5):
            try:
                render(variant(rng, ti), dest)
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
        prog("1807 Kolibri rich: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
