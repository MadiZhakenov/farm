#!/usr/bin/env python3
"""1983 June's Journey · «MY MOM DOES WHAT?!» (ТЗ 27.11): 500 TT + 500 YT + 20 Instagram, 5 с.

  0.00–2.50  селфи-реакция «сына/дочери» (новая база: downloads/1983/base — шок / прикрывает рот / в шоке за игрой);
             последние 0.33 с кадр замирает — фронталка переключается
  2.50       жёсткая склейка, как при смене камеры во время записи (реф): задняя камера первые 0.3 с тёмная/синяя,
             не в фокусе, смазана поворотом телефона — и «встаёт»
  2.50–5.00  мама играет в June's Journey со спины/сбоку (UGC клиента, окна и положение телефона — разметка 1830),
             лёгкий наезд на экран телефона
Текст — плашка Snapchat (build_1818_cafe.snap_bar): 5 заголовков на весь ролик или 4 пары «заголовок на селфи →
вторая фраза на маме»; ТЗ дословно. Плашка — над/под лицом и с другой стороны от телефона. Музыка забавная, без
Content ID (наши проверенные треки Pixabay).

  python build_1983_jj_snap.py --test            → output/_work/1983/test (6) + лист
  python build_1983_jj_snap.py --batch --jobs 8  → output/1983_junes_journey_{TT_500,YT_500,INSTA_20}
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1818_cafe as C  # noqa: E402  (плашка Snapchat)
import build_1830_jj_face_side as P  # noqa: E402  (окна мамы с телефоном + положение экрана)
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "1983"
LAY = WORK / "layers"
BASE = ROOT / "downloads" / "1983" / "proxy"             # 1080×1920 30 к/с из base (4K HEVC → прокси один раз)
W, H, FPS = 1080, 1920, 30
DUR = 5.0
NF = int(DUR * FPS)
NSEL, NFRZ = 65, 10                                       # селфи: 65 живых кадров + 10 замерших (= 2.5 с)
NM = NF - NSEL - NFRZ                                     # мама: 75 кадров (2.5 с)
# Смена камеры при записи (замер рефа @simply.mealplan 7694296287037967647 по кадрам): фронталка замирает ~0.35 с →
# жёсткая склейка → первые кадры задней камеры тёмные и синие (баланс белого/экспозиция не встали), не в фокусе и
# смазаны (телефон поворачивают), к ~0.17 с фокус встаёт, яркость доходит до нормы к ~0.3 с. Плашка — поверх склейки.
# (каналы r, g, b, расфокус sigma, смаз по горизонтали px, зум «поворота»)
SETTLE = [(0.45, 0.58, 0.82, 8, 24, 1.10), (0.61, 0.83, 1.10, 6, 14, 1.06), (0.84, 0.84, 0.84, 5, 7, 1.03),
          (0.82, 0.82, 0.82, 4, 3, 1.015), (0.81, 0.81, 0.81, 3, 0, 1.0), (0.95, 0.95, 0.95, 0, 0, 1.0),
          (0.97, 0.97, 0.97, 0, 0, 1.0), (0.98, 0.98, 0.98, 0, 0, 1.0), (0.99, 0.99, 0.99, 0, 0, 1.0)]
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "1983_junes_journey_TT_500", "YT": "1983_junes_journey_YT_500", "IG": "1983_junes_journey_INSTA_20"}
_NC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(_NC / n) for n in ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop90s_617537.mp3")]

ONE = ["WHAAAT 😭 MY MOM DOES WHAT IN JUNE’S JOURNEY?!", "WAIT 😭 MY MOM PLAYS DETECTIVE IN JUNE’S JOURNEY?!",
       "WHAAAT 😭 MY MOM’S INTO 1920s MYSTERIES IN JUNE’S JOURNEY?!",
       "WAIT 😭 MY MOM’S HOOKED ON HIDDEN OBJECTS IN JUNE’S JOURNEY?!",
       "WHAAAT 😭 THIS IS HOW MY MOM UNWINDS IN JUNE’S JOURNEY?!"]
TWO = [("WHAAAT 😭 MY MOM DOES WHAT IN JUNE’S JOURNEY?!", "she turned “one more game” into a whole murder investigation"),
       ("WAIT 😭 THIS IS WHAT MY MOM DOES TO RELAX IN JUNE’S JOURNEY?!", "she looks for clues like she’s got a suspect in mind"),
       ("WHAAAT 😭 MY MOM DID WHAT IN JUNE’S JOURNEY?!", "she got so into a 1920s mystery she forgot what time it was"),
       ("WAIT 😭 MY MOM’S A DETECTIVE IN JUNE’S JOURNEY?!", "she finds things i swear weren’t there a second ago")]
TEXTS = [(t, None) for t in ONE] + TWO                    # 9 вариантов

# селфи-реакции: (файл-подстрока, начало окна 2.5 с) — пик реакции по листу downloads/1983/sheet
SELFIE = [("Man_Reacts", 0.2), ("Man_Reacts", 3.0), ("Man_Reacts", 6.6),
          ("Woman_Reacts_with_Shock", 0.2), ("Woman_Reacts_with_Shock", 2.8), ("Woman_Reacts_with_Shock", 6.0),
          ("While_Gaming", 1.6), ("While_Gaming", 4.6), ("While_Gaming", 8.4), ("While_Gaming", 10.6),
          ("covers_mouth", 0.1), ("covers_mouth", 3.6), ("covers_mouth", 6.4), ("covers_mouth", 7.9)]


def base_clip(key: str) -> Path:
    return next(p for p in BASE.glob("*.mp4") if key in p.name)


def wrap_upper(text: str, maxch: int = 26) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and len(c) > maxch:
            out.append(cur)
            cur = w
        else:
            cur = c
    return out + [cur]


def bar_png(text: str, y: int) -> Path:
    LAY.mkdir(parents=True, exist_ok=True)
    import hashlib
    png = LAY / f"bar_{hashlib.md5(text.encode()).hexdigest()[:10]}_{y}.png"   # одно имя на всех машинах
    if not png.exists():
        tmp = png.with_suffix(f".{time.time_ns()}.png")
        C.snap_bar(wrap_upper(text, 30 if text.isupper() else 34), y, tmp)
        tmp.replace(png)
    return png


def order_rows() -> list[tuple[str, int]]:
    order, cnt = [], {"TT": 0, "YT": 0, "IG": 0}
    for i in range(sum(COUNTS.values())):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                               ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order


def plan(seed: int = 1983) -> list[dict]:
    rng = random.Random(seed)
    pools = P.pools()
    mom = [w for w in pools["wide"] + pools["close"] if w["b"] - w["a"] >= 2.8 and (w["py"] >= 0.55 or w["py"] <= 0.45)]
    mom_lo = [w for w in mom if w["py"] <= 0.45]           # для одного заголовка на весь ролик (плашка внизу)
    su, mu = {}, {}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(TEXTS)
        s = min(SELFIE, key=lambda x: su.get(x, 0) + rng.random() * 2)
        su[s] = su.get(s, 0) + 1
        m = min(mom_lo if TEXTS[k][1] is None else mom, key=lambda w: mu.get((w["clip"], w["a"]), 0) + rng.random() * 2)
        mu[(m["clip"], m["a"])] = mu.get((m["clip"], m["a"]), 0) + 1
        rows.append(dict(plat=plat, n=n, k=k, sclip=s[0], st=round(s[1] + rng.uniform(0, 0.25), 2),
                         mclip=m["clip"], mt=round(rng.uniform(m["a"], m["b"] - 2.6), 2), py=m["py"],
                         mir=rng.random() < 0.5, track=j % len(TRACKS), mss=round(rng.uniform(5, 40), 1)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1983_jj_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    head, tail = TEXTS[v["k"]]
    cy = min(max(v["py"], 0.3), 0.7)                       # лёгкий наезд к экрану телефона
    hf = ",hflip" if v["mir"] else ""
    fc = (f"[0:v]settb=1/{FPS},setpts=N,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"setsar=1{hf},tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={NSEL},setpts=PTS-STARTPTS,"
          f"tpad=stop_mode=clone:stop_duration={NFRZ / FPS + 0.2:.3f},trim=end_frame={NSEL + NFRZ},format=yuv420p[A];"
          f"[1:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
          f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={NM},setpts=PTS-STARTPTS,"
          f"scale={int(W * 1.2)}:{int(H * 1.2)},zoompan=z='1+0.10*on/{NM}':d=1:x='iw/2-(iw/zoom/2)':"
          f"y='max(0\\,min(ih-ih/zoom\\,ih*{cy:.3f}-(ih/zoom/2)))':s={W}x{H}:fps={FPS},format=yuv420p,split=2[m0][m1];"
          f"[m0]trim=end_frame={len(SETTLE)},split={len(SETTLE)}" + "".join(f"[s{i}]" for i in range(len(SETTLE))) + ";"
          f"[m1]trim=start_frame={len(SETTLE)},setpts=PTS-STARTPTS[mm];")
    segs = "[A]"
    for i, (r, g, b, sig, mot, z) in enumerate(SETTLE):
        f = f"[s{i}]trim=start_frame={i}:end_frame={i + 1},setpts=PTS-STARTPTS"
        if z > 1:                                          # кадр ещё «доворачивается»: крупнее и сдвинут вправо
            sw, sh = int(W * z) // 2 * 2, int(H * z) // 2 * 2
            f += f",scale={sw}:{sh},crop={W}:{H}:{(sw - W) // 5}:{(sh - H) // 2}"
        if mot:
            f += f",avgblur=sizeX={mot}:sizeY=1"
        if sig:
            f += f",gblur=sigma={sig}"
        fc += f + f",colorchannelmixer=rr={r}:gg={g}:bb={b},format=yuv420p,setsar=1[g{i}];"
        segs += f"[g{i}]"
    fc += f"{segs}[mm]concat=n={len(SETTLE) + 2}:v=1:a=0,settb=1/{FPS},setpts=N,format=yuv420p[bg];"
    if tail is None:                                       # один заголовок: плашка стоит на месте через склейку
        ins = ["-i", str(bar_png(head, 1380))]
        fc += "[bg][2:v]overlay=0:0,format=yuv420p[v];"
    else:                                                  # пара: заголовок на селфи, вторая фраза — на маме
        y_m = 470 if v["py"] >= 0.55 else 1330             # с другой стороны от телефона
        ins = ["-i", str(bar_png(head, 1380)), "-i", str(bar_png(tail, y_m))]
        cut = (NSEL + NFRZ) / FPS - 0.01
        fc += (f"[bg][2:v]overlay=0:0:enable='lt(t,{cut:.3f})'[o1];"
               f"[o1][3:v]overlay=0:0:enable='gte(t,{cut:.3f})',format=yuv420p[v];")
    ai = 2 + len(ins) // 2
    fc += (f"[{ai}:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.2,afade=t=out:st={DUR - 0.5}:d=0.5,"
           f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['st']:.2f}", "-t", "2.8", "-i", str(base_clip(v["sclip"])),
           "-ss", f"{v['mt']:.2f}", "-t", "3.0", "-i", str(P.SRC / v["mclip"]), *ins,
           "-ss", f"{v['mss']:.1f}", "-i", TRACKS[v["track"]], "-filter_complex", fc, "-map", "[v]", "-map", "[aud]",
           "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick = [rows[i] for i in (0, 2, 4, 5, 7, 8)]
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"1983_t{v['k'] + 1}_{v['sclip'][:12]}_{v['plat'].lower()}.mp4") for v in pick]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for _, d in jobs:
        for t in (1.2, 2.4, 2.6, 4.0):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=180:320[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 8) * 180}_{(i // 8) * 320}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["mclip"][6:30], v["py"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    for head, tail in TEXTS:                                # плашки заранее — без гонки потоков/машин
        bar_png(head, 1380)
        if tail:
            bar_png(tail, 470), bar_png(tail, 1330)
    cl = Claims(WORK / "claims")
    prog = Progress("build_1983_jj_snap.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("1983 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
