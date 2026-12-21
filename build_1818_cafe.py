#!/usr/bin/env python3
"""1818 Dramifly — «застукали в кафе» (26.11): 4 ролика на Tide of Forbidden Touch.

Клиент (Dmitry) про первые 3 ролика: «прислали креативы со спаев, ждали нового» → новый формат команды:
  1. UGC IMG_8047 (кафе: подходят сзади к девушке, у неё на телефоне Tide), плашка подписи в стиле Snapchat;
     с телефона тихо слышна серия (как из динамика);
  2. наезд на экран телефона → та же серия во весь экран (Tide ep01), англ. субтитры, обрыв на клиффхэнгере
     «…right against the most sensitive spot between my thighs»;
  3. поиск «Dramifly» в App Store (экран собран из данных страницы приложения: иконка, название, 4.7★, 292) +
     та же плашка Snapchat «… is on Dramifly».
Варианты: A — точная непрерывность (на телефоне в 4,4 с идёт ep01 ~147 с «I prayed Jack…» → продолжаем с 147,2);
          B — с контекстом (с телефона «whose arms you just pushed me into?» → серия с 127,3).

  python build_1818_cafe.py          # 4 ролика → output/1818_dramifly_cafe
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (эмодзи Apple + замер строки)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / "1818" / "cafe"
OUT = ROOT / "output" / "1818_dramifly_cafe"
UGC = ROOT / "downloads" / "1818" / "ugc" / "cafe_px.mp4"          # IMG_8047 → 1080×1920 30 к/с
EP = ROOT / "downloads" / "dramashorts" / "series" / "01_Tide_of_Forbidden_Touch" / "ep_01.mp4"
WORDS = WORK / "words_118.json"                                     # слова ep01 118–179,5 с (whisper, по словам)
APP = ROOT / "downloads" / "1818" / "appstore"
F_SNAP = ROOT / "fonts" / "inter" / "Inter-Medium.ttf"
F_SUB = ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"
F_BOLD = ROOT / "fonts" / "inter" / "Inter-Bold.ttf"
F_REG = ROOT / "fonts" / "inter" / "Inter-Regular.ttf"

T_CUT = 4.6                    # конец кафе (телефон крупно в 4,0–4,8 с)
ZOOM0 = 4.1                    # наезд на телефон 4,1→4,6 с, ×1,3 (≤ 1,35)
PHONE = (330, 990)             # центр экрана телефона в кадре 4,4 с
EP_END = 178.45                # «…thighs.» + пауза
APP_T = 4.6                    # поиск в App Store: ввод → Get → загрузка → Open

VARIANTS = [
    dict(name="A1", start=147.2, cap=["caught her watching THIS", "in the coffee line 😭"]),
    dict(name="A2", start=147.2, cap=["she said she was", "\"just checking emails\" 💀"]),
    dict(name="B1", start=127.3, cap=["peeked at her screen and", "now I NEED to know the name 👀"]),
    dict(name="B2", start=127.3, cap=["why is everyone in this", "café watching the same show 😳"]),
]
END_CAP = ["Tide of Forbidden Touch", "is on Dramifly 👀"]


# ---------------- плашка Snapchat ----------------
def snap_bar(lines: list[str], y_center: int, path: Path) -> None:
    """Подпись Snapchat: полоса во всю ширину, чёрная ~55 %, белый текст по центру (текст — в безопасной рамке)."""
    px = 46
    f = ImageFont.truetype(str(F_SNAP), px)
    while max(I.line_w(f, ln) for ln in lines) > 790:
        px -= 2
        f = ImageFont.truetype(str(F_SNAP), px)
    adv = round(px * 1.28)
    pad = round(px * 0.42)
    bh = adv * len(lines) + 2 * pad - (adv - px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    y0 = y_center - bh // 2
    ImageDraw.Draw(img).rectangle((0, y0, W, y0 + bh), fill=(0, 0, 0, 140))
    for i, ln in enumerate(lines):
        I.draw_line(img, W / 2, y0 + pad + i * adv + round(px * 0.80), ln, f, (255, 255, 255, 255))
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    txt.alpha_composite(img.crop((140, y0, 940, y0 + bh)), (140, y0))
    if bad := check_overlay(txt):
        raise SystemExit(f"плашка вне безопасной зоны: {lines} {bad}")
    img.save(path)


# ---------------- субтитры серии ----------------
def sub_lines(t0: float, t1: float) -> list[tuple[float, float, str]]:
    """Фразы из слов: до знака препинания или ≤ 6 слов; время — от первого до последнего слова."""
    words = [w for w in json.loads(WORDS.read_text(encoding="utf-8")) if t0 - 0.05 <= w[0] < t1]
    out, cur = [], []
    for w in words:
        cur.append(w)
        if w[2].endswith((".", "?", "!", ",")) or len(cur) >= 6:
            out.append((cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)))
            cur = []
    if cur:
        out.append((cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)))
    fix = {"the mantle.": "the man"}
    return [(a, b, fix.get(t, t)) for a, b, t in out]


def sub_png(text: str, path: Path) -> None:
    f = ImageFont.truetype(str(F_SUB), 54)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if f.getlength(t) > 760 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    y = 1390 - len(lines) * 33
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for i, ln in enumerate(lines):
        ds.text((W / 2 + 2, y + i * 66 + 4), ln, font=f, anchor="mt", fill=(0, 0, 0, 160), stroke_width=6,
                stroke_fill=(0, 0, 0, 160))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(4)))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text((W / 2, y + i * 66), ln, font=f, anchor="mt", fill=(255, 255, 255, 255), stroke_width=5,
               stroke_fill=(0, 0, 0, 255))
    img.save(path)


def subs_stream(lines, t_off: float, dur: float, d: Path) -> Path:
    """Субтитры одним потоком: concat-список PNG с длительностями (пусто между фразами)."""
    d.mkdir(parents=True, exist_ok=True)
    blank = d / "blank.png"
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
    items, t = [], 0.0
    for k, (a, b, text) in enumerate(lines):
        a, b = a - t_off, min(b - t_off + 0.25, dur)
        if k + 1 < len(lines):
            b = min(b, lines[k + 1][0] - t_off)
        if b <= a:
            continue
        if a > t:
            items.append((blank, a - t))
        p = d / f"s{k:02d}.png"
        sub_png(text, p)
        items.append((p, b - a))
        t = b
    if dur > t:
        items.append((blank, dur - t))
    lst = d / "subs.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\nduration {du:.3f}\n" for p, du in items)
                   + f"file '{items[-1][0].as_posix()}'\n", encoding="utf-8")
    return lst


# ---------------- поиск в App Store ----------------
def rounded(im: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=r, fill=255)
    out = im.convert("RGBA")
    out.putalpha(m)
    return out


def appstore_frames(d: Path, shots: list[Path] | None = None) -> int:
    """Кадры экрана поиска: ввод «dramifly» → результат (иконка, название, рейтинг, Get, 3 скриншота) → нажатие Get."""
    d.mkdir(parents=True, exist_ok=True)
    meta = json.loads((APP / "lookup.json").read_text(encoding="utf-8"))["results"][0]
    icon = rounded(Image.open(APP / "icon512.jpg").convert("RGB").resize((236, 236), Image.LANCZOS), 54)
    shots_im = [rounded(Image.open(APP / f"shot{i}.png").convert("RGB").resize((296, 641), Image.LANCZOS), 28)
                for i in (1, 2, 3)]                                 # настоящие скриншоты со страницы App Store
    f_title = ImageFont.truetype(str(F_BOLD), 100)
    f_field = ImageFont.truetype(str(F_REG), 52)
    f_name = ImageFont.truetype(str(F_SUB), 43)
    f_sub = ImageFont.truetype(str(F_REG), 40)
    f_get = ImageFont.truetype(str(F_BOLD), 46)
    f_bar = ImageFont.truetype(str(F_SUB), 38)
    query = "dramifly"
    n = round(APP_T * FPS)
    rating = f"{meta.get('averageUserRating', 4.7):.1f}"
    count = meta.get("userRatingCount", 292)
    blue = (0, 122, 255)
    for k in range(n):
        t = k / FPS
        im = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        dr = ImageDraw.Draw(im)
        dr.text((70, 62), "9:41", font=f_bar, fill=(0, 0, 0))
        dr.rounded_rectangle((900, 70, 968, 100), radius=8, outline=(0, 0, 0), width=3)
        dr.rectangle((906, 76, 950, 94), fill=(0, 0, 0))
        dr.rectangle((970, 79, 975, 91), fill=(0, 0, 0))
        for i, hh in enumerate((10, 16, 22, 28)):
            dr.rectangle((800 + i * 14, 100 - hh, 809 + i * 14, 100), fill=(0, 0, 0))
        dr.text((40, 180), "Search", font=f_title, fill=(0, 0, 0))
        dr.rounded_rectangle((40, 330, 870, 438), radius=28, fill=(238, 238, 240))
        dr.ellipse((74, 362, 108, 396), outline=(142, 142, 147), width=5)
        dr.line((104, 392, 120, 408), fill=(142, 142, 147), width=5)
        typed = query[:max(0, min(len(query), int((t - 0.25) / 0.11) + 1))] if t >= 0.25 else ""
        if typed:
            dr.text((140, 384), typed, font=f_field, anchor="lm", fill=(0, 0, 0))
            cx = 140 + f_field.getlength(typed) + 4
        else:
            dr.text((140, 384), "Games, Apps and More", font=f_field, anchor="lm", fill=(142, 142, 147))
            cx = 140
        if int(t * 2.4) % 2 == 0 and t < 1.3:
            dr.rectangle((cx, 356, cx + 4, 414), fill=blue)
        dr.text((900, 384), "Cancel", font=f_sub, anchor="lm", fill=blue)
        if t >= 1.35:
            a = min(1.0, (t - 1.35) / 0.18)
            row = Image.new("RGBA", (W, 1200), (255, 255, 255, 0))
            rd = ImageDraw.Draw(row)
            row.alpha_composite(icon, (40, 0))
            rd.text((306, 34), "Dramifly: Short Dramas", font=f_name, fill=(0, 0, 0))
            rd.text((306, 104), "Short Stories, Big Emotions", font=f_sub, fill=(120, 120, 128))
            rd.text((306, 162), "★★★★★", font=f_sub, fill=(142, 142, 147))
            rd.text((306 + f_sub.getlength("★★★★★ "), 162), f"{count}", font=f_sub, fill=(142, 142, 147))
            # Get → нажатие (2,2) → ожидание (2,5–2,8) → кольцо загрузки (2,8–3,9) → «Open» (3,9) → нажатие Open (4,15)
            gx0, gy0 = 832, 76
            pill = t < 2.5 or t >= 3.9
            pressed = 2.2 <= t < 2.5 or 4.15 <= t < 4.4
            if pill:
                rd.rounded_rectangle((gx0, gy0, gx0 + 200, gy0 + 84), radius=42,
                                     fill=(208, 208, 214) if pressed else (238, 238, 240))
                rd.text((gx0 + 100, gy0 + 42), "Get" if t < 2.5 else "Open", font=f_get, anchor="mm", fill=blue)
            for i, s in enumerate(shots_im):
                row.alpha_composite(s, (40 + i * 352, 270))
            if a < 1:
                row.putalpha(row.getchannel("A").point(lambda v, a=a: int(v * a)))
            im.alpha_composite(row, (0, 470))
            cx, cy = gx0 + 100, 470 + gy0 + 42
            dd = ImageDraw.Draw(im)
            if 2.5 <= t < 2.8:                                        # ожидание — серая крутилка
                dd.arc((cx - 30, cy - 30, cx + 30, cy + 30), start=int(t * 720) % 360,
                       end=int(t * 720) % 360 + 270, fill=(160, 160, 166), width=6)
            elif 2.8 <= t < 3.9:                                      # загрузка: кольцо заполняется, квадрат «стоп»
                pr = (t - 2.8) / 1.1
                dd.ellipse((cx - 30, cy - 30, cx + 30, cy + 30), outline=(220, 220, 226), width=6)
                dd.arc((cx - 30, cy - 30, cx + 30, cy + 30), start=-90, end=-90 + int(360 * pr), fill=blue, width=6)
                dd.rectangle((cx - 9, cy - 9, cx + 9, cy + 9), fill=blue)
            for t0, t1 in ((2.1, 2.7), (4.05, 4.6)):                  # касание пальцем
                if t0 <= t < t1:
                    mid = t0 + 0.4
                    r = 46 if t < mid else 46 + (t - mid) * 160
                    al = 110 if t < mid else max(0, int(110 * (1 - (t - mid) / 0.2)))
                    tap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    ImageDraw.Draw(tap).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(60, 60, 60, al))
                    im.alpha_composite(tap)
        im.convert("RGB").save(d / f"a{k:04d}.png", compress_level=1)
    print("App Store:", meta.get("trackName"), rating, count)
    return n


# ---------------- звук ----------------
def build_audio(v: dict, n_total: int, n_ugc: int, n_ep: int, dest: Path) -> None:
    def load(path, t0, dur, af=""):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(path),
                              *(["-af", af] if af else []), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                             capture_output=True).stdout
        return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()

    n = n_total * SR // FPS
    out = np.zeros((n, 2), np.float32)
    ku, ke = n_ugc * SR // FPS, n_ep * SR // FPS
    cafe = load(UGC, 0, T_CUT)[:ku]
    cafe *= 10 ** ((-25 - I.loud_db(cafe)) / 20)
    out[:len(cafe)] += cafe
    e0 = v["start"] - T_CUT
    phone = load(EP, e0, T_CUT, "highpass=f=380,lowpass=f=4800")[:ku]          # «из динамика телефона»
    phone *= 10 ** ((-23 - I.loud_db(phone)) / 20)
    out[:len(phone)] += phone
    ep = load(EP, v["start"], n_ep / FPS + 0.05)[:ke]
    ep *= 10 ** ((-14 - I.loud_db(ep)) / 20)
    fi = int(0.08 * SR)
    ep[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    fo = int(0.9 * SR)
    ep[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out[ku:ku + len(ep)] += ep
    rng = random.Random(1818)
    k0 = ku + ke                                                        # щелчки клавиатуры при вводе + «тап» на Get
    for i in range(8):
        s = k0 + int((0.27 + i * 0.11) * SR)
        m = int(0.025 * SR)
        click = np.array([rng.uniform(-1, 1) for _ in range(m)], np.float32) * np.exp(-np.arange(m) / (m / 5))
        out[s:s + m] += 0.12 * click[:, None]
    for tt, fq in ((2.2, 900), (3.9, 1320), (4.15, 900)):
        s = k0 + int(tt * SR)
        m = int(0.07 * SR)
        out[s:s + m] += (0.18 * np.sin(2 * np.pi * fq * np.arange(m) / SR) * np.exp(-np.arange(m) / (m / 4)))[:, None]
    out *= 10 ** ((-14 - I.loud_db(out)) / 20)
    out = (0.95 * np.tanh(out / 0.95)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def render(v: dict) -> Path:
    keep = WORK / v["name"]
    keep.mkdir(parents=True, exist_ok=True)
    n_ugc = round(T_CUT * FPS)
    n_ep = round((EP_END - v["start"]) * FPS)
    shots = []
    for i, t in enumerate((130.5, 152.0, 171.5)):                       # «скриншоты» приложения — кадры этой серии
        p = WORK / f"shot{i}.jpg"
        if not p.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(EP), "-frames:v", "1", str(p)])
        shots.append(p)
    app_dir = WORK / "appstore"
    n_app = round(APP_T * FPS)
    if not (app_dir / f"a{n_app - 1:04d}.png").exists():
        appstore_frames(app_dir, shots)
    n_total = n_ugc + n_ep + n_app
    snap_bar(v["cap"], 470, keep / "snap.png")
    snap_bar(END_CAP, 1462, keep / "snap_end.png")
    subs = subs_stream(sub_lines(v["start"], EP_END), v["start"], n_ep / FPS, keep / "subs")
    build_audio(v, n_total, n_ugc, n_ep, keep / "a.wav")
    z0, z1 = round(ZOOM0 * FPS), n_ugc
    zexpr = f"if(gte(on,{z0}),1+0.3*(on-{z0})/{max(1, z1 - z0 - 1)},1)"
    px, py = PHONE
    fc = [
        f"[0:v]trim=end_frame={n_ugc},setpts=PTS-STARTPTS,"
        f"zoompan=z='{zexpr}':x='{px}-{px}/zoom':y='{py}-{py}/zoom':d=1:s={W}x{H}:fps={FPS},setsar=1[u]",
        f"[1:v]loop=loop={n_ugc}:size=1:start=0,setpts=N/{FPS}/TB,format=rgba[sb]",
        "[u][sb]overlay=0:0:format=yuv420[ua]",
        f"[2:v]fps={FPS},scale={W}:{H}:flags=lanczos,setsar=1,trim=end_frame={n_ep},setpts=PTS-STARTPTS,"
        f"tpad=stop_mode=clone:stop={n_ep}[ep]",
        f"[3:v]fps={FPS},format=rgba,setpts=PTS-STARTPTS[sub]",
        f"[ep][sub]overlay=0:0:format=yuv420:shortest=0:eof_action=pass,trim=end_frame={n_ep}[eps]",
        f"[4:v]setpts=N/{FPS}/TB,format=yuv420p,setsar=1[ap0]",
        f"[5:v]loop=loop={n_app}:size=1:start=0,setpts=N/{FPS}/TB,format=rgba[se]",
        f"[ap0][se]overlay=0:0:enable='gte(n,{round(1.5 * FPS)})':format=yuv420[ap]",
        "[ua][eps][ap]concat=n=3:v=1:a=0,format=yuv420p,"
        f"settb=1/{FPS},setpts=N,fps={FPS}[v]",
    ]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"dramifly_cafe_{v['name']}_1818.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(UGC), "-framerate", str(FPS), "-i", str(keep / "snap.png"),
           "-ss", f"{v['start']:.3f}", "-t", f"{n_ep / FPS + 0.5:.3f}", "-i", str(EP),
           "-f", "concat", "-safe", "0", "-i", str(subs),
           "-framerate", str(FPS), "-i", str(app_dir / "a%04d.png"),
           "-framerate", str(FPS), "-i", str(keep / "snap_end.png"), "-i", str(keep / "a.wav"),
           "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]", "-map", "6:a", "-frames:v", str(n_total),
           *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-t", f"{n_total / FPS:.3f}", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-2000:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(dest)], capture_output=True, text=True).stdout
    print(dest.name, f"{n_total / FPS:.1f} с", "кадров", got.split()[0].strip(","), "из", n_total, flush=True)
    return dest


def append_appstore(src: Path, title: str, dest: Path) -> None:
    """Готовый ролик + поиск «Dramifly» в App Store с плашкой «<сериал> is on Dramifly 👀» (частота — как у ролика)."""
    keep = WORK / ("app_" + dest.stem)
    keep.mkdir(parents=True, exist_ok=True)
    app_dir = WORK / "appstore"
    n_app = round(APP_T * FPS)
    if not (app_dir / f"a{n_app - 1:04d}.png").exists():
        appstore_frames(app_dir, [])
    import textwrap
    snap_bar([title, "is on Dramifly 👀"], 1462, keep / "snap_end.png")
    rate = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                           "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip()
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                               capture_output=True, text=True).stdout)
    n = int(APP_T * SR)
    a = np.zeros((n, 2), np.float32)
    rng = random.Random(1818)
    for i in range(8):
        st, m = int((0.27 + i * 0.11) * SR), int(0.025 * SR)
        click = np.array([rng.uniform(-1, 1) for _ in range(m)], np.float32) * np.exp(-np.arange(m) / (m / 5))
        a[st:st + m] += 0.12 * click[:, None]
    for tt, fq in ((2.2, 900), (3.9, 1320), (4.15, 900)):
        st, m = int(tt * SR), int(0.07 * SR)
        a[st:st + m] += (0.18 * np.sin(2 * np.pi * fq * np.arange(m) / SR) * np.exp(-np.arange(m) / (m / 4)))[:, None]
    with wave.open(str(keep / "app.wav"), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())
    fc = (f"[1:v]setpts=N/{FPS}/TB,fps={rate},format=yuv420p,setsar=1[ap0];"
          f"[2:v]loop=loop={n_app}:size=1:start=0,setpts=N/{FPS}/TB,fps={rate},format=rgba[se];"
          f"[ap0][se]overlay=0:0:enable='gte(t,1.5)':format=yuv420[ap];"
          f"[0:v]setsar=1,format=yuv420p[v0];[0:a]aresample={SR},aformat=channel_layouts=stereo,afade=t=out:st={dur - 0.3:.3f}:d=0.3[a0];"
          f"[v0][a0][ap][3:a]concat=n=2:v=1:a=1[v][a]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-framerate", str(FPS), "-i", str(app_dir / "a%04d.png"),
           "-framerate", str(FPS), "-i", str(keep / "snap_end.png"), "-i", str(keep / "app.wav"),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", *G.NVENC, "-c:a", "aac", "-b:a", "192k",
           "-ar", str(SR), *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-1500:])
    print(dest.name, subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                     str(dest)], capture_output=True, text=True).stdout.strip(), "с", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["--append"]:
        ads = ROOT / "downloads" / "dramashorts" / "ads"
        out = ROOT / "output" / "1818_dramifly_appstore"
        out.mkdir(parents=True, exist_ok=True)
        append_appstore(ads / "01 Tide of Forbidden Touch.mp4", "Tide of Forbidden Touch",
                        out / "01_tide_of_forbidden_touch_appstore_1818.mp4")
        append_appstore(ads / "02 Slam Dunked.mp4", "Slam Dunked",
                        out / "02_slam_dunked_appstore_1818.mp4")
        append_appstore(ads / "03 Drive Him Wild.mp4", "Drive Him Wild", out / "03_drive_him_wild_appstore_1818.mp4")
        return 0
    only = sys.argv[1:]
    for v in VARIANTS:
        if not only or v["name"] in only:
            render(v)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
