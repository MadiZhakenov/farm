#!/usr/bin/env python3
"""POST-2590 тест контент Слава (24.12): 150 роликов × 6 с — пробежка (IMG_1072.MOV, 10:00–49:00) + цитата о стиле.

ТЗ: «пробежку славы по 6 с с какой нибудь цитатой о стиле, 150 шт». Юзер голосом 23.12: «цитаты ставь, музыку без
Content ID, с Pixabay — мотивационное, мыслительное, философское». Постить будут на Inspoy → цитаты на английском.

  50 цитат × 3 ролика: у каждой повторной цитаты другой кусок пробежки, другой шрифт и другая музыка.
  Текст — в небе, белый с мягкой тенью, весь сразу с первого кадра; сверху лёгкое затемнение, без плашек.
  Куски — покадровый отбор (без перчатки в кадре, расфокуса, пересвета), 6 с; соседние могут частично перекрываться — второй зеркальный.

  python build_2590_quotes.py plan | qa | render [--jobs 6] | check
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2582 as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box, draw_overlay, text_rect  # noqa: E402

SRC = B.SRC
WORK = ROOT / "output" / "_work" / "2590"
OUT = ROOT / "output" / "2590_inspoy_150"
LAY = WORK / "layers"
MUS = WORK / "music"
W, H, DUR, N = 1080, 1920, 6.0, 150
SEED = 2590

# «/» — перенос по смыслу. Второе поле — автор; None — своя фраза без подписи.
QUOTES: list[tuple[str, str | None]] = [
    ("Fashions fade,/style is eternal.", "Yves Saint Laurent"),
    ("Fashion is what/you’re offered/four times a year/by designers./And style is/what you choose.", "Lauren Hutton"),
    ("Style is/a simple way/of saying/complicated things.", "Jean Cocteau"),
    ("Fashion is/instant language.", "Miuccia Prada"),
    ("Create your own style…/let it be unique/for yourself/and yet identifiable/for others.", "Anna Wintour"),
    ("Fashion can be bought./Style one must possess.", "Edna Woolman Chase"),
    ("Fashion is the armor/to survive the reality/of everyday life.", "Bill Cunningham"),
    ("Buy less,/choose well,/make it last.", "Vivienne Westwood"),
    ("Elegance is/not standing out,/but being remembered.", "Giorgio Armani"),
    ("Style is a way/to say who you are/without having/to speak.", "Rachel Zoe"),
    ("Fashion is/what you adopt/when you don’t know/who you are.", "Quentin Crisp"),
    ("You can have anything/you want in life/if you dress for it.", "Edith Head"),
    ("When one has/a style of one’s own,/it is always/twenty times better.", "Margaret Oliphant"),
    ("When you don’t dress/like everyone else,/you don’t have to think/like everyone else.", "Iris Apfel"),
    ("Fashion you can buy,/but style you possess.", "Iris Apfel"),
    ("Dress shabbily and/they remember the dress;/dress impeccably and/they remember the woman.", "Coco Chanel"),
    ("Clothes mean nothing/until someone/lives in them.", "Marc Jacobs"),
    ("Style is something/each of us already has,/all we need to do/is find it.", "Diane von Furstenberg"),
    ("Fashion passes,/style remains.", "Coco Chanel"),
    ("People will stare./Make it worth/their while.", "Harry Winston"),
    ("Walk like you have/three men/walking behind you.", "Oscar de la Renta"),
    ("I firmly believe/that with the right/footwear one can/rule the world.", "Bette Midler"),
    ("Clothes aren’t going/to change the world,/the women/who wear them will.", "Anne Klein"),
    ("Fashion is about/dressing according to/what’s fashionable./Style is more about/being yourself.", "Oscar de la Renta"),
    ("Only great minds/can afford/a simple style.", "Stendhal"),
    ("Playing dress-up/begins at age five/and never truly ends.", "Kate Spade"),
    ("In order to be/irreplaceable/one must always/be different.", "Coco Chanel"),
    ("We must never/confuse elegance/with snobbery.", "Yves Saint Laurent"),
    ("Elegance is/elimination.", "Cristóbal Balenciaga"),
    ("Style is knowing/who you are,/what you want to say,/and not giving a damn.", "Gore Vidal"),
    ("Style is very personal./It has nothing to do/with fashion.", "Ralph Lauren"),
    ("In difficult times,/fashion is always/outrageous.", "Elsa Schiaparelli"),
    ("More is more/and less is a bore.", "Iris Apfel"),
    ("Fashion should be/a form of escapism,/and not a form/of imprisonment.", "Alexander McQueen"),
    ("Luxury must be/comfortable,/otherwise/it is not luxury.", "Coco Chanel"),
    ("Dress for the life/you’re running toward.", None),
    ("Nobody remembers/the label./Everybody remembers/how you walked in.", None),
    ("One day you stop/dressing for them./That’s the day/you find your style.", None),
    ("Stop saving/your best clothes/for a better day./This is the day.", None),
    ("What you put on/in the morning/is the first promise/you make to yourself.", None),
    ("If it doesn’t/feel like you,/it doesn’t fit.", None),
    ("Style starts where/comparison ends.", None),
    ("Wear it before/you feel ready.", None),
    ("You don’t need/a new closet./You need a new way/to look at it.", None),
    ("Copy everyone until/you run out of people./What’s left/is your style.", None),
    ("Trends run past you./Style keeps/your pace.", None),
    ("Some dress/to be seen./Some dress/to see themselves.", None),
    ("The mirror isn’t/asking for perfect./It’s asking for you.", None),
    ("Fashion asks/what’s new./Style asks/who’s wearing it.", None),
    ("Style is just/self-respect/you can see.", None),
]

F = ROOT / "fonts"
STYLES = {                       # шрифт, жирность (вариативный), кегль сверху, межстрочный, шрифт автора, жирность, кегль
    "playfair": (F / "playfair/PlayfairDisplay[wght].ttf", 700, 92, 1.16, F / "inter/Inter-SemiBold.ttf", None, 36),
    "instrument": (F / "instrument/InstrumentSerif-Regular.ttf", None, 112, 1.02, F / "instrument/InstrumentSerif-Regular.ttf", None, 54),
    "sans": (F / "inter/Inter-SemiBold.ttf", None, 80, 1.18, F / "inter/Inter-SemiBold.ttf", None, 36),
}


def font(p: Path, w: int | None, s: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(p), s)
    if w:
        f.set_variation_by_axes([w])
    return f


def layer(q: int, style: str, dy: int, shade: float, hor: float = 800) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Прозрачный слой 1080×1920: затемнение неба + цитата + автор. → (слой, рамка текста)."""
    text, who = QUOTES[q]
    lines = text.split("/")
    if who:
        lines[0], lines[-1] = "“" + lines[0], lines[-1] + "”"
    fp, fw, size, lh, ap, aw, asz = STYLES[style]
    x0, y0, x1, _ = text_rect(W, H)
    maxw = x1 - x0 - 8
    while True:
        f = font(fp, fw, size)
        ws = [f.getlength(s) for s in lines]
        step = round(size * lh)
        if max(ws) <= maxw and step * len(lines) <= 600:
            break
        size -= 2
    fa = font(ap, aw, asz)
    gap = round(size * 0.42)
    hh = step * len(lines) + (gap + asz if who else 0)
    cx = W // 2
    top = round(min(max(y0 + 14, (y0 + hor) / 2 - hh / 2 + dy), 520 - hh / 2 + 28))
    txt = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(txt)
    for i, s in enumerate(lines):
        d.text((cx, top + step * i + step // 2), s, font=f, fill=255, anchor="mm", stroke_width=int(style == "instrument"))
    if who:
        ya = top + step * len(lines) + gap + asz // 2
        name = who if style == "instrument" else who.upper()
        if style == "instrument":
            d.text((cx, ya), name, font=fa, fill=255, anchor="mm")
        else:                                              # разрядка в подписи автора
            tr = 5
            w = sum(fa.getlength(c) for c in name) + tr * (len(name) - 1)
            x = cx - w / 2
            for c in name:
                d.text((x, ya), c, font=fa, fill=255, anchor="lm")
                x += fa.getlength(c) + tr
    box = txt.getbbox()
    yy = np.arange(H, dtype=np.float32)
    end = max(1000, box[3] + 260)
    k = np.clip((end - yy) / (end - box[1]), 0, 1)          # плавно: ступеньки на небе не видно
    g = shade * k * k * (3 - 2 * k)
    a_bg = np.repeat(g[:, None], W, 1)
    sh = np.asarray(txt.filter(ImageFilter.GaussianBlur(16)), np.float32) / 255 * 0.75
    sh = np.maximum(sh, np.asarray(txt.filter(ImageFilter.GaussianBlur(4)), np.float32) / 255 * 0.45)
    a_dark = 1 - (1 - a_bg) * (1 - np.clip(sh, 0, 1))
    t = np.asarray(txt, np.float32) / 255
    a = t + a_dark * (1 - t)
    rgb = np.where(a > 0, t / np.maximum(a, 1e-6), 0) * 255
    im = np.dstack([rgb, rgb, rgb, a * 255]).round().astype(np.uint8)
    return Image.fromarray(im, "RGBA"), box


CROPS = [(1.0, 0.5, 0.5)]                                  # без приближения: юзер 24.12 «убери эффект 2 и всё»
FOCUS, FOCUS_W = 0.72, 8.0                                 # резкость от обычной: ниже — штраф
GAP = int(os.environ.get("GAP", 11))                        # начала соседних кусков, шаг 0,5 с: 12 = без перекрытий, 11 = до 0,5 с


def crop_px(c: tuple[float, float, float], w: int, h: int) -> tuple[int, int, int, int]:
    """(зум, сдвиг по x, сдвиг по y) → x, y, ширина, высота окна в кадре w×h, чётные."""
    z, ax, ay = c
    cw, ch = int(w / z) // 2 * 2, int(h / z) // 2 * 2
    return int((w - cw) * ax) // 2 * 2, int((h - ch) * ay) // 2 * 2, cw, ch


def windows() -> list[dict]:
    """150 кусков по 6 с из покадрового прохода scan30.py: бегущий машет рукой, и перчатка на 0,1–0,2 с закрывает кадр.
    Каждому куску — кадрирование (зум ≤ 1,3, сдвиг от руки), где перчатки нет под текстом и почти нет в кадре; без
    расфокуса, солнце не под текстом, неба побольше."""
    import torch
    from scipy.ndimage import median_filter
    a = np.load(WORK / "scan30.npy")
    t, _, _, hor, sharp, glare, bri = a.T
    M = np.load(WORK / "mask30.npy", mmap_mode="r")
    k = int(DUR * 30)
    ss = np.arange(0, len(t) - k - 15, 15)
    # доля перчатки под текстом и во всём кадре — для каждого кадрирования, по каждому кадру
    tx, wh = np.zeros((len(CROPS), len(t)), np.float32), np.zeros((len(CROPS), len(t)), np.float32)
    for i in range(0, len(t), 6000):
        m = torch.from_numpy(np.unpackbits(M[i:i + 6000], axis=1)[:, :160 * 90].reshape(-1, 160, 90)).cuda().half()
        for c, cr in enumerate(CROPS):
            x, y, w, h = crop_px(cr, 90, 160)
            q = m[:, y:y + h, x:x + w]
            wh[c, i:i + 6000] = q.float().mean((1, 2)).cpu().numpy()
            tx[c, i:i + 6000] = q[:, int(h * .10):int(h * .46), int(w * .12):int(w * .88)].float().mean((1, 2)).cpu().numpy()
    torch.cuda.empty_cache()
    mx = lambda x: np.lib.stride_tricks.sliding_window_view(x, k, -1)[..., ss, :].max(-1)
    mean = lambda x: np.lib.stride_tricks.sliding_window_view(x, k, -1)[..., ss, :].mean(-1)
    mt, mw, aw = mx(tx), mx(wh), mean((wh > 0.02).astype(np.float32))
    loc = median_filter(sharp, size=30 * 20 + 1, mode="nearest")
    soft = mean((sharp < 0.45 * loc).astype(np.float32))
    from scipy.ndimage import maximum_filter1d
    fo = np.load(WORK / "focus5.npy")                       # резкость асфальта в полном размере, 5 к/с (focus.py)
    fr = np.interp(t, fo[:, 0], maximum_filter1d(fo[:, 1] / np.median(fo[:, 1]), 3))     # 0,6 с подряд мутно — расфокус, кадр — смаз от бега
    lo = -mx(-fr.astype(np.float32))
    far = -mx(-(maximum_filter1d(sharp, 15) / loc).astype(np.float32))                    # то же для дальнего плана
    lo = np.minimum(lo, far + 0.05)
    flash = np.maximum(mx(glare) - 0.12, 0) + np.maximum(mx(bri) - np.array([np.median(bri[i:i + k]) for i in ss]) - 28, 0) / 60   # вспышка экспозиции после взмаха руки
    gl = mean(glare)
    h25 = np.array([np.percentile(hor[i:i + k], 25) for i in ss]) * 12
    Hc = np.stack([(h25 - crop_px(c, W, H)[1]) * H / crop_px(c, W, H)[3] for c in CROPS])      # низ неба после кадрирования
    z = np.array([c[0] for c in CROPS])[:, None]
    cost = (12 * np.clip(mt - 0.004, 0, 1) + 1.0 * (mt > 0.02) + 3.0 * (mt > 0.013) + 9 * np.clip(mw - 0.012, 0, 1) + 1.2 * (mw > 0.06) + 0.8 * aw
            + 1.3 * (z - 1) + 0.9 * np.clip((640 - Hc) / 200, 0, 2) + (6 * np.clip(soft - 0.05, 0, 1) + 4 * gl + 7 * flash + 3 * (lo < 0.6) + FOCUS_W * np.clip(FOCUS - lo, 0, 1))[None])
    bc = cost.argmin(0)
    cost = cost.min(0)
    cost = cost + 100 * (((t[ss] > 2712) & (t[ss] < 2785)) | ((t[ss] > 2670.4) & (t[ss] < 2676.6)))     # мост, парковка, перекрёсток — не пробежка по парку
    cd = np.load(WORK / "cadence.npz")                      # шагов в секунду по звуку (cadence.py): бег ≥ 2,4, ходьба ~1,8
    run = np.array([cd["низ"][(cd["C"] >= w - 2) & (cd["C"] <= w + DUR + 2), 0].min(initial=9) >= 2.4 for w in t[ss]])
    cost = cost + 1000 * ~run                               # юзер 24.12: «Слава не бегает» — только бег
    P = len(ss)
    F_ = np.full((N + 1, P), np.inf)
    arg = np.full((N + 1, P), -1, int)
    F_[1] = cost
    for j in range(2, N + 1):
        pm = np.minimum.accumulate(F_[j - 1])
        pa = np.maximum.accumulate(np.where(F_[j - 1] <= pm, np.arange(P), 0))
        F_[j, GAP:] = pm[:-GAP] + cost[GAP:]
        arg[j, GAP:] = pa[:-GAP]
    e, pick = int(np.argmin(F_[N])), []
    for j in range(N, 0, -1):
        pick.append(e)
        e = arg[j, e]
    out = [dict(win=float(t[ss[e]]), crop=CROPS[bc[e]], hor=float(Hc[bc[e], e]), glare=float(gl[e]), bri=float(bri[ss[e]:ss[e] + k].mean()),
                gt=float(mt[bc[e], e]), gw=float(mw[bc[e], e]), soft=float(soft[e]), lo=float(lo[e]), flash=float(flash[e]), run=bool(run[e])) for e in sorted(pick)]
    for x, y in zip([dict(win=-99.0, mir=True)] + out, out):    # куски перекрываются — второй из пары зеркальный
        y["mir"] = not x["mir"] if y["win"] - x["win"] < DUR else False
    q = lambda f: np.percentile([x[f] for x in out], [50, 90, 100]).round(3).tolist()
    w = np.array([x["win"] for x in out])
    print(f"кусков {len(out)} | доля перчатки под текстом (50/90/макс) {q('gt')} | во всём кадре {q('gw')} | мутный миг, резкость от обычной (мин/10/50) {np.percentile([x['lo'] for x in out], [0, 10, 50]).round(2).tolist()} | "
          f"пересвет {q('glare')} | вспышка {q('flash')} | низ неба, y {np.percentile([x['hor'] for x in out], [0, 10, 50, 90]).round().tolist()} | "
          f"зум {np.unique([x['crop'][0] for x in out], return_counts=True)} | соседи перекрываются у {int((np.diff(w) < 6).sum())} | бег у {sum(x['run'] for x in out)}")
    return out


def tracks() -> list[tuple[Path, list[float]]]:
    """Треки и места, где начинать: музыка уже звучит, начало — на заметной ноте, 6 с без провала."""
    out = []
    for p in sorted(MUS.glob("*.mp3")):
        a = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                                         capture_output=True).stdout, np.float32)
        hop = 800                                          # 50 мс
        n = len(a) // hop
        e = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-5
        db = 20 * np.log10(e)
        on = np.r_[0, np.maximum(0, np.diff(db))]
        k = int(DUR * 20)
        med = np.median(db)
        c = [(on[i] + 0.4 * (db[i:i + k].mean() - med), i) for i in range(40, n - k - 60)
             if on[i] > 1.5 and db[i:i + k].mean() > med - 2 and np.percentile(db[i:i + k], 5) > med - 16]
        pick: list[int] = []
        for _, i in sorted(c, reverse=True):
            if all(abs(i - j) >= 40 for j in pick):        # разные начала — не ближе 2 с
                pick.append(i)
            if len(pick) == 30:
                break
        out.append((p, [max(0, i / 20 - 0.05) for i in pick]))
    return out


def height(q: int, style: str) -> int:
    b = layer(q, style, 0, 0.3)[1]
    return b[3] - b[1]


def plan() -> list[dict]:
    rnd = random.Random(SEED)
    wins = windows()
    tr = tracks()
    print("музыка:", {p.name: len(s) for p, s in tr})
    st = list(STYLES)
    with ThreadPoolExecutor(8) as ex:
        hs = dict(zip([(q, s) for q in range(50) for s in st], ex.map(lambda x: height(*x), [(q, s) for q in range(50) for s in st])))
    rows = []
    for t in range(3):                                     # одна цитата — в трёх разных третях пробежки, тремя шрифтами
        ws = wins[t * 50:(t + 1) * 50]
        qs = list(range(len(QUOTES)))
        rnd.shuffle(qs)
        room = lambda q, w: max(0, 214 + hs[q, st[(q + t) % 3]] - w["hor"])      # на сколько текст залезает на деревья
        from scipy.optimize import linear_sum_assignment    # высокие цитаты — туда, где неба больше
        ri, ci = linear_sum_assignment(np.array([[room(q, w) ** 1.5 + rnd.random() * 40 for w in ws] for q in qs]))
        rows += [dict(q=qs[i], **ws[j], style=st[(qs[i] + t) % 3], rep=t, over=room(qs[i], ws[j])) for i, j in zip(ri, ci)]
    used = {p.name: 0 for p, _ in tr}
    for r in rows:                                         # у трёх роликов одной цитаты — три разных трека
        busy = {x.get("music") for x in rows if x["q"] == r["q"]}
        p, ss = min(((p, s) for p, s in tr if p.name not in busy and used[p.name] < len(s)), key=lambda x: (used[x[0].name], rnd.random()))
        r["music"], r["at"] = p.name, ss[used[p.name]]
        used[p.name] += 1
        r["dy"] = rnd.randint(-16, 16)
        r["shade"] = round(float(np.clip(0.30 + (r["bri"] - 130) / 400 + r["glare"] * 0.6 + min(r["over"], 200) / 1400, 0.28, 0.52)), 3)
    rnd.shuffle(rows)
    for i, r in enumerate(rows, 1):
        r["n"] = i
    (WORK / "plan.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    ov = np.array([r["over"] for r in rows])
    print(f"роликов {len(rows)} | текст ниже неба: у {int((ov > 0).sum())}, больше 100 px у {int((ov > 100).sum())} | музыка {used}")
    return rows


def make_layer(r: dict) -> Path:
    p = LAY / f"{r['n']}.png"
    im, box = layer(r["q"], r["style"], r["dy"], r["shade"], r["hor"])
    bad = check_box(W, H, box)
    assert not bad, (r["n"], QUOTES[r["q"]], bad)
    assert abs((box[0] + box[2]) / 2 - W / 2) < 14, (r["n"], box)
    im.save(p, compress_level=1)
    return p


def render(r: dict) -> str:
    out = OUT / f"{r['n']}_2590_inspoy.mp4"
    if out.exists() and out.stat().st_size > 200_000:
        return f"{out.name}: уже есть"
    lay = make_layer(r)
    tmp = out.with_name(out.stem + ".part.mp4")
    bad: list[str] = []
    c = crop_px(tuple(r["crop"]), W, H)
    for _ in range(2):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-c:v", "hevc_cuvid", "-ss", f"{r['win']:.3f}", "-t", f"{DUR + .5}", "-i", str(SRC),
                        "-i", str(lay), "-ss", f"{r['at']:.3f}", "-t", f"{DUR}", "-i", str(MUS / r["music"]),
                        "-filter_complex",
                        f"[0:v]fps=30,crop={c[2]}:{c[3]}:{c[0]}:{c[1]},scale=1080:1920:flags=lanczos{',hflip' if r['mir'] else ''},setsar=1,format=yuv420p[v];[v][1:v]overlay=0:0:format=yuv420[o]",
                        "-map", "[o]", "-map", "2:a:0", "-frames:v", str(int(DUR * 30)),
                        "-af", f"aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.04,afade=t=out:st={DUR - .35}:d=0.35",
                        *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(tmp)], check=True)
        lu = B.lufs(tmp)
        for _k in range(3):                                # точная подгонка громкости, видео не перекодируется
            if -14.6 <= lu <= -13.4:
                break
            fx = tmp.with_name(tmp.stem + ".v.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-map", "0", "-c:v", "copy", "-af",
                            f"volume={-14 - lu:.2f}dB,alimiter=limit=0.84:level=0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            *G.CLEAN, str(fx)], check=True)
            fx.replace(tmp)
            lu = B.lufs(tmp)
        bad = verify(tmp, lu)
        if not bad:
            tmp.replace(out)
            return f"{out.name}: ок · {lu:.1f} LUFS"
    return f"{out.name}: БРАК {bad}"


def verify(p: Path, lu: float) -> list[str]:
    st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,width,height,r_frame_rate,"
                                    "sample_rate,nb_read_packets:format=duration:format_tags", "-of", "json", str(p)],
                                   capture_output=True, text=True).stdout)
    v = next(x for x in st["streams"] if x["codec_type"] == "video")
    a = next(x for x in st["streams"] if x["codec_type"] == "audio")
    bad = []
    if (v["width"], v["height"], v["r_frame_rate"], v["nb_read_packets"]) != (W, H, "30/1", str(int(DUR * 30))):
        bad.append(f"формат {v['width']}×{v['height']} {v['r_frame_rate']} кадров {v['nb_read_packets']}")
    if abs(float(st["format"]["duration"]) - DUR) > 0.07:
        bad.append(f"длина {st['format']['duration']}")
    if a["sample_rate"] != "48000" or not -17 <= lu <= -12:
        bad.append(f"звук {a['sample_rate']} {lu}")
    if {k.lower() for k in st["format"].get("tags", {})} - {"major_brand", "minor_version", "compatible_brands", "encoder"}:
        bad.append(f"метаданные {st['format']['tags']}")
    fr = G.bad_frames(p)
    if fr:
        bad.append(f"кадры {fr[:5]}")
    return bad


def progress(done: int, stage: str) -> None:
    import os
    d = ROOT / "output" / "_work" / "_qa_progress"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{os.getpid()}.json").write_text(json.dumps(dict(stage=stage, done=done, total=N)), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    for d in (OUT, LAY, WORK / "qa"):
        d.mkdir(parents=True, exist_ok=True)
    if mode == "plan":
        plan()
        return 0
    rows = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    if mode == "qa":                                       # все 50 цитат на кадрах своих кусков, по одному стилю
        def one(r: dict) -> Image.Image:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-ss", f"{r['win'] + at:.3f}", "-i", str(SRC), "-frames:v", "1",
                                  "-vf", "crop={2}:{3}:{0}:{1},scale=1080:1920".format(*crop_px(tuple(r["crop"]), W, H)) + (",hflip" if r["mir"] else ""), "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True).stdout
            import io
            fr = Image.open(io.BytesIO(raw)).convert("RGBA")
            fr.alpha_composite(Image.open(make_layer(r)))
            fr = fr.convert("RGB")
            return (draw_overlay(fr) if "--zone" in sys.argv else fr).convert("RGB").resize((360, 640), Image.LANCZOS)
        at = float(sys.argv[sys.argv.index("--at") + 1]) if "--at" in sys.argv else 1.0
        rep = int(sys.argv[sys.argv.index("--rep") + 1]) if "--rep" in sys.argv else 0
        sel = sorted((r for r in rows if r["rep"] == rep), key=lambda r: r["q"])
        with ThreadPoolExecutor(6) as ex:
            ims = list(ex.map(one, sel))
        for k in range(0, 50, 25):
            sh = Image.new("RGB", (360 * 9, 640 * 3))
            for i, im in enumerate(ims[k:k + 25]):
                sh.paste(im, (i % 9 * 360, i // 9 * 640))
            sh.save(WORK / "qa" / f"sheet_{rep}_{k // 25}.jpg", quality=88)
        return 0
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 6
    done = 0
    with ThreadPoolExecutor(jobs) as ex:
        for m in ex.map(render, rows):
            done += 1
            progress(done, "2590: сборка и проверка")
            print(m, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
