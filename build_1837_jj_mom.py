#!/usr/bin/env python3
"""1837 June's Journey · «Send it to your mom / granny» (ТЗ 27.11): 500 TT + 500 YT, 7.5 с, спокойная тёплая музыка без
Content ID (наши проверенные треки Pixabay), весь текст сразу на экране (юзер 27.11).

Видео: UGC клиента (Kristie / Arwen — женщина отдыхает: кресло/диван, плед, чай, стол; телефон с June's Journey виден),
окна и положение телефона — из разметки 1830 (build_1830_jj_face_side.pools / curated.json). Два спокойных стиля:
  one — один кадр все 7.5 с, едва заметный наезд 1.00→1.07;
  two — «со стороны» 4.0 с → крупно телефон с игрой 3.5 с, мягкий переход 0.5 с.
Текст: 10 текстов ТЗ дословно, «/» = новая строка; блоки появляются по смыслу, ПОСЛЕДНЯЯ строка — за 2.5 с до конца.
Крупный белый TikTok Sans + мягкая тень, фон чуть темнее; стена текста — на стороне кадра без телефона (игра видна).

  python build_1837_jj_mom.py --test           → output/_work/1837/test (4 ролика) + лист
  python build_1837_jj_mom.py --batch --jobs 8 → output/1837_junes_journey_{TT,YT}_500 (ПК + ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
import build_1830_jj_face_side as P  # noqa: E402  (окна UGC клиента + положение телефона)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

WORK = ROOT / "output" / "_work" / "1837"
LAY = WORK / "layers"
W, H, FPS, DUR = 1080, 1920, 30, 7.5
NF = int(DUR * FPS)
LAST_AT = DUR - 2.5
COUNTS = {"TT": 500, "YT": 500}
FOLDER = {"TT": "1837_junes_journey_TT_500", "YT": "1837_junes_journey_YT_500"}

T = {
    1: "i never saw my mom sit down growing up / always cooking, cleaning, driving someone somewhere / now every night she takes 20 minutes, her tea, and one case / it's the first time in my life i've seen her truly relax / thank you mom for everything you’ve done for us / send this to the woman who raised you / btw it's a hidden object mystery she'd completely fall in love with",
    2: "things my mom does now that we're all grown up: / drinks her tea while it's still hot / goes to bed late on purpose / solves murders in 1920s paris / doesn't apologize for any of it / i love this chapter of her / send this to a mom who is lowkey obsessed with hidden object games ✨",
    3: "to the woman who raised me: / i never said thank you properly, so here's a small one / go sit down. pour the tea. / you've earned a whole evening of nothing but you / btw it's a cozy crime mystery she'd fall in love with instantly 🤍",
    4: "my mom grew up reading nancy drew and watching murder, she wrote / then she had us, and for 25 years there was no time for any of it / now the house is quiet, and she's back to solving mysteries every night / just on her phone this time / send this to the mom who finally has time for herself again 🤍 / btw it's a cozy crime mystery she'd fall in love with instantly",
    5: "send this to the mom who gave everyone her evenings for 25 years. it's her turn now 🤍 / btw it's a hidden object mystery she'd completely fall in love with",
    6: "send this to the woman who gave up / her quiet nights, / her last piece of cake, /and half of her heart just to give them to me / btw it's a hidden object mystery she'd completely fall in love with",
    7: "the first time my mom said \"i can't talk right now\" i almost got worried / then she said \"i'm in the middle of a case.\" / 25 years of being available to everyone, and now she has a door she can close / send this to your mom 🤍/ btw it's a cozy crime mystery she'd fall in love with instantly",
    8: "if your mom ever says \"i don't need anything\" / watch what she does with her free evening / mine puts on her glasses, makes tea, and disappears into 1920s Paris for an hour / that's what she needed. she just never asked / send this to a mom who is lowkey obsessed with hidden object games",
    9: "send this to a mom who hid her own dreams in a drawer to make room for ours / she used to sing in the kitchen. i forgot until last week. /i heard her humming again, over a cup of tea, over her phone. / it's small. but i missed that sound more than i knew / btw it's a detective story she'd definitely fall in love with",
    10: "send this to a mom who saves the last piece of everything for you / the last slice. the warm seat. the good blanket / i didn't notice for twenty years / now i just want to hand her something that's only hers / my mom is btw fully in her cozy detective era tonight 🕵️‍♀️",
}
BLOCKS = {k: [b.strip() for b in v.split("/") if b.strip()] for k, v in T.items()}
REGION = {"top": (225, 1070), "bottom": (830, 1515)}
# юзер 27.11: музыка нужна, но без Content ID → наши проверенные треки Pixabay (не в Content ID): спокойные/тёплые
_NC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(p) for p in [_NC / "piano_508963.mp3", _NC / "sadpiano_575883.mp3", _NC / "warm_acoustic_232912.mp3",
                           *sorted((ROOT / "downloads" / "junes_journey_5" / "music").glob("*.mp3"))] if p.exists()]       # где стоит стена: сверху (телефон внизу) или снизу


@functools.lru_cache(maxsize=None)
def wrap(text: str, px: int, width: int) -> tuple:
    font = R._load_font(px)
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and A._line_width_mixed(c, font, px, 0) > width:
            out.append(cur)
            cur = w
        else:
            cur = c
    return tuple(out + [cur])


@functools.lru_cache(maxsize=None)
def layout(k: int, side: str, width: int) -> tuple:
    """Крупнейший кегль, при котором вся стена влезает в свою половину кадра → (px, [(блок, y, строки)])."""
    y0, y1 = REGION[side]
    for px in range(64, 37, -2):
        lh, gap = int(px * 1.18), int(px * 0.3)
        blocks = [wrap(b, px, width) for b in BLOCKS[k]]
        h = sum(len(b) * lh for b in blocks) + gap * (len(blocks) - 1)
        if h <= y1 - y0:
            break
    y = int(y0 + (y1 - y0 - h) / 2) if side == "bottom" else y0
    out = []
    for b in blocks:
        out.append((y, b))
        y += len(b) * lh + gap
    return px, tuple(out)


def block_png(k: int, side: str, width: int, bi: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"t{k}_{side}_{width}_b{bi}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    px, blocks = layout(k, side, width)
    font, lh = R._load_font(px), int(px * 1.18)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y, lines = blocks[bi]
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, 0)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, 0)
        y += lh
    if bad := check_overlay(img):
        raise SystemExit(f"1837 текст {k} блок {bi} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=6, opacity=0.65, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


def reveal_times(n: int) -> list[float]:
    """Юзер 27.11: «пусть фулл текст будет сразу на экране» — все блоки с первого кадра (поблочное появление и
    «последняя строка за 2.5 с до конца» из ТЗ отменены)."""
    return [0.0] * n


def reveal_times_tz(n: int) -> list[float]:
    """Прежний вариант по ТЗ: блоки 1…n−1 по смыслу, последний — за 2.5 с до конца."""
    if n == 1:
        return [0.0]
    head = n - 1
    step = max(0.0, (LAST_AT - 0.6) / max(1, head - 1)) if head > 1 else 0.0
    return [round(min(i * step, LAST_AT - 0.6), 2) for i in range(head)] + [LAST_AT]


def order_rows() -> list[tuple[str, int]]:
    return [(("TT", "YT")[i % 2], i // 2) for i in range(sum(COUNTS.values()))]


def plan(seed: int = 1837) -> list[dict]:
    rng = random.Random(seed)
    pools = P.pools()
    weak = ("4_26_00",)                                      # экран телефона почти всё время тёмный — игры не видно
    ok = lambda w: not any(x in w["clip"] for x in weak) and (w["py"] >= 0.6 or w["py"] <= 0.45)  # noqa: E731
    # телефон посередине (0.45–0.6) стена закроет при любой стороне — такие кадры не главные
    wide = [w for w in pools["wide"] if w["b"] - w["a"] >= 4.3 and ok(w)]
    one = [w for w in pools["wide"] + pools["close"] if w["b"] - w["a"] >= DUR + 0.3 and ok(w)]
    close = [w for w in pools["close"] if not any(x in w["clip"] for x in weak)]
    use: dict = {}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(T) + 1
        style = "one" if (j // len(T)) % 2 == 0 else "two"
        pick = lambda pool, need: min([w for w in pool if w["b"] - w["a"] >= need + 0.1],  # noqa: E731
                                      key=lambda w: use.get((w["clip"], w["a"]), 0) + rng.random() * 2)
        if style == "one":
            w0 = pick(one, DUR)
            use[(w0["clip"], w0["a"])] = use.get((w0["clip"], w0["a"]), 0) + 1
            side = "top" if w0["py"] >= 0.6 else "bottom"
            shots = [dict(clip=w0["clip"], t=round(rng.uniform(w0["a"], w0["b"] - DUR - 0.1), 2), d=DUR)]
        else:
            w0 = pick(wide, 4.0)
            use[(w0["clip"], w0["a"])] = use.get((w0["clip"], w0["a"]), 0) + 1
            side = "top" if w0["py"] >= 0.6 else "bottom"
            okc = [w for w in close if w["clip"] != w0["clip"] and (w["py"] >= 0.58 if side == "top" else w["py"] <= 0.45)] or close
            w1 = pick(okc, 4.0)
            use[(w1["clip"], w1["a"])] = use.get((w1["clip"], w1["a"]), 0) + 1
            shots = [dict(clip=w0["clip"], t=round(rng.uniform(w0["a"], w0["b"] - 4.1), 2), d=4.0),
                     dict(clip=w1["clip"], t=round(rng.uniform(w1["a"], w1["b"] - 4.1), 2), d=4.0)]
        rows.append(dict(plat=plat, n=n, k=k, style=style, side=side, width=rng.choice((800, 760)),
                         track=j % len(TRACKS), mss=round(rng.uniform(3.0, 40.0), 1),
                         z1=round(rng.uniform(1.05, 1.08), 3), shots=shots))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1837_jj_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    ins, fc = [], ""
    zexpr = f"1+({v['z1']}-1)*on/{NF}"                       # едва заметный наезд за весь ролик
    for i, s in enumerate(v["shots"]):
        ins += ["-ss", f"{s['t']:.2f}", "-t", f"{s['d'] + 0.6:.2f}", "-i", str(P.SRC / s["clip"])]
        fc += (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
               f"eq=brightness=-0.07,tpad=stop_mode=clone:stop_duration=0.6,trim=end_frame={int(s['d'] * FPS) + 15},"
               f"setpts=PTS-STARTPTS,format=yuv420p[s{i}];")
    if v["style"] == "one":
        fc += f"[s0]trim=end_frame={NF},setpts=PTS-STARTPTS[raw];"
    else:
        fc += f"[s0][s1]xfade=transition=fade:duration=0.5:offset=3.75,trim=end_frame={NF},setpts=PTS-STARTPTS[raw];"
    fc += (f"[raw]scale={int(W * 1.1)}:{int(H * 1.1)},zoompan=z='{zexpr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
           f"s={W}x{H}:fps={FPS}[bg];")
    cur, n_in = "bg", len(v["shots"])
    times = reveal_times(len(BLOCKS[v["k"]]))
    for bi, t0 in enumerate(times):
        png, x, y = block_png(v["k"], v["side"], v["width"], bi)
        ins += ["-i", str(png)]
        fc += f"[{cur}][{n_in + bi}:v]overlay={x}:{y}:enable='gte(t,{t0:.2f})'[o{bi}];"
        cur = f"o{bi}"
    mus = TRACKS[v["track"]]
    mss = min(v["mss"], max(0.0, float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                                       "csv=p=0", mus], capture_output=True, text=True).stdout or 60) - DUR - 1))
    ins += ["-ss", f"{mss:.1f}", "-i", mus]
    fc += (f"[{cur}]null[v];[{n_in + len(times)}:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.4,"
           f"afade=t=out:st={DUR - 0.8}:d=0.8,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(3):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]",
                            "-map", "[a]", "-t", f"{DUR}", "-r", str(FPS), *G.NVENC,
                            "-c:a", "aac", "-b:a", "128k", *G.CLEAN, str(tmp)], capture_output=True, text=True)
        err = r.stderr[-300:]
        if r.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick = [rows[0], rows[3], rows[11], rows[17]]          # тексты 1/4 (один кадр) и 2/8 (два кадра)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"1837_t{v['k']}_{v['style']}_{v['plat'].lower()}.mp4") for v in pick]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for _, d in jobs:
        for t in (1.0, 3.8, 6.8):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 6) * 240}_{(i // 6) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["side"], [s["clip"][6:30] for s in v["shots"]])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1837_jj_mom.py")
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
        prog("1837 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
