#!/usr/bin/env python3
"""
POST-2559 Live Translator AI Camera — «карусель от лица эксперта» (девушка, которая путешествует одна, нативно делится
приложениями; переводчик — один из них, в середине карусели — настоящая страница App Store с названием).
300 каруселей 3:4 (6 слайдов) + 200 YouTube-роликов 9:16 из тех же каруселей (слайд-шоу, noCID-музыка).

  python build_2559_translator.py test              # 1 карусель + 3 ролика → output/_work/2559/test/
  python build_2559_translator.py car [N]           # карусели → output/2559_translator_carousel_300/ (flat sort_{s}_{c}_1.jpg)
  python build_2559_translator.py vid [N]           # ролики → output/2559_translator_YT_200/

Фоны — output/2559_pool/<слот>/ (harvest_2559.py), отбор глазами → output/_work/2559/selected.json {слот: [файлы]}.
Ассеты приложения — downloads/translator_app/ (README.txt там же).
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
import torch
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_essenherb as E  # noqa: E402  (белый TikTok-текст + тонкая чёрная обводка + Apple-эмодзи)
from core.carousel_gpu import Slides  # noqa: E402
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

POOL = ROOT / "output" / "2559_pool"
WORK = ROOT / "output" / "_work" / "2559"
APP = ROOT / "downloads" / "translator_app"
OUT_CAR = ROOT / "output" / "2559_translator_carousel_300"
OUT_VID = ROOT / "output" / "2559_translator_YT_200"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3", "warm_acoustic_232912.mp3"]

# ---------------------------------------------------------------- тексты (строки разбиты по смыслу вручную)
TITLES = [
    ["apps i actually use", "as a girl who travels solo"],
    ["{n} apps i'd download if i were", "taking my first solo trip tomorrow"],
    ["the apps i open in the first", "30 minutes after landing alone"],
    ["my phone setup for a trip", "where i don't speak the language"],
    ["if you're landing alone at midnight,", "set these up before you fly"],
    ["apps i set up before every solo trip", "because airport wifi will humble you"],
    ["my airport-to-hotel plan", "for a city i've never been to"],
    ["things i stopped winging", "after my first solo trip"],
    ["the solo travel advice i'd text", "my best friend the night", "before her first trip"],
    ["{n} apps that made solo travel", "feel way less scary"],
    ["the only apps on my home screen", "when i travel alone"],
    ["apps that saved me in a country", "where i couldn't read a single sign"],
    ["after 11 solo trips,", "these apps stay on my phone"],
    ["solo travel apps i wish", "someone told me about sooner"],
    ["my non-negotiable apps", "for traveling alone as a girl"],
    ["download these before", "your first solo trip.", "thank me at the airport"],
    ["apps that make me look like", "i know what i'm doing abroad"],
    ["apps i use every single day", "when i travel alone"],
    ["how i travel solo in countries", "where nobody speaks english"],
    ["my solo travel survival kit", "(it's all on my phone)"],
    ["apps i'd put on my little sister's", "phone before her first trip abroad"],
    ["{n} apps that make", "solo travel 10x easier"],
    ["what's actually on my phone", "when i travel alone"],
    ["solo trip checklist,", "but make it apps"],
]
SUBS = ["", "", "", "save this ✈️", "(save this before your trip)", "girls who travel alone, this is for you 🫶"]

# приложение: (подпись, [варианты строк], [слоты фона])
APPS = {
    "google_maps": ("google maps", [["download the whole city offline", "before you fly. no signal, still works"],
                                    ["i star my hotel, the station", "and one café before i land"],
                                    ["offline maps got me out of", "a metro with zero service"]], ["city", "phone"]),
    "citymapper": ("citymapper", [["tells me which metro exit to take.", "sounds small, saves 20 minutes"],
                                  ["live train times + which car to board", "so i'm not sprinting with a suitcase"]],
                   ["train", "city"]),
    "airalo": ("airalo (esim)", [["esim set up at home,", "data the second the plane lands"],
                                 ["no hunting for a sim card kiosk", "at midnight in a new airport"]], ["airport"]),
    "uber": ("uber", [["the price is set before i get in.", "no haggling, no \"broken meter\""],
                      ["i share every ride with my mom.", "she sleeps better, so do i"]], ["city"]),
    "bolt": ("bolt", [["cheaper than taxis in most of europe", "and the price never changes mid-ride"]], ["city"]),
    "booking": ("booking.com", [["i only book places with", "a 24h front desk. one filter, done"],
                                ["free cancellation until", "the night before. always"]], ["hotel"]),
    "hostelworld": ("hostelworld", [["filter by \"female-only dorm\"", "and solo traveler ratings"]], ["hotel"]),
    "trainline": ("trainline", [["train tickets on my phone, in english,", "before i even get to the station"]],
                  ["train"]),
    "flighty": ("flighty", [["knows my gate changed", "before the airport screen does"],
                            ["delay alerts before the airline", "even sends the email"]], ["airport"]),
    "whatsapp": ("whatsapp", [["every host, driver and tour guide", "abroad uses it. download it first"]],
                 ["hotel", "phone", "food"]),
    "getyourguide": ("getyourguide", [["one booked day tour", "= instant friends for the day"]], ["city", "food"]),
    "rome2rio": ("rome2rio", [["how to get from a to b anywhere:", "bus, train, ferry, all of it"]],
                 ["train", "airport"]),
}
GROUP = {"uber": "ride", "bolt": "ride", "booking": "stay", "hostelworld": "stay", "citymapper": "route",
         "rome2rio": "route", "trainline": "route", "google_maps": "map", "airalo": "data", "flighty": "fly",
         "whatsapp": "chat", "getyourguide": "tour"}
TR_LABEL = ["translator: voice, camera & ai", "translator: voice, camera & ai", "the translator app i use"]
TR_LINES = [["point the camera at a menu", "and it's in english right on the screen"],
            ["train machine with zero english?", "camera on it. done before the line sighs"],
            ["i talk, it talks back in their language.", "taxi drivers, hosts, pharmacists"],
            ["works offline too.", "airport wifi can't humble me anymore"],
            ["voice for conversations, camera for signs.", "it's the app i open the most"],
            ["no more dinner roulette.", "i finally know what i'm ordering"]]
CLOSE = [["save this for your", "first solo trip ✈️"],
         ["if you only download one:", "the translator.", "menus, signs, taxis, all of it"],
         ["which one would you add? 👇"],
         ["screenshot this", "before you fly"],
         ["you're braver than you think.", "go book it 🫶"],
         ["the translator is the one", "i'd never travel without"],
         ["solo travel is 10x easier", "when your phone does the talking"]]


# ---------------------------------------------------------------- план
def load_sel() -> dict[str, list[Path]]:
    sel = json.loads((WORK / "selected.json").read_text(encoding="utf-8"))
    return {k: [POOL / k / f for f in v] for k, v in sel.items() if k != "_face"}


def plan(n: int, seed: int = 2559) -> list[dict]:
    sel = load_sel()
    face = set(json.loads((WORK / "selected.json").read_text(encoding="utf-8")).get("_face", []))
    rng = random.Random(seed)
    use = {str(p): 0 for v in sel.values() for p in v}
    seen_sets: set = set()
    out = []

    def pick(slots, taken, no_face=True):
        cands = [p for s in slots for p in sel.get(s, []) if str(p) not in taken
                 and not (no_face and f"{p.parent.name}/{p.name}" in face)]
        if not cands:
            cands = [p for s in sel for p in sel[s] if str(p) not in taken]
        m = min(use[str(p)] for p in cands)
        c = rng.choice([p for p in cands if use[str(p)] <= m + 1])
        use[str(c)] += 1
        taken.add(str(c))
        return c

    for i in range(n):
        for _ in range(200):
            five = rng.random() < 0.4
            k = 4 if five else 3                      # других приложений: 4 (5 всего, без финала) или 3 (+ финал)
            names, groups = [], set()
            for a in rng.sample(list(APPS), len(APPS)):
                if GROUP[a] in groups:
                    continue
                names.append(a); groups.add(GROUP[a])
                if len(names) == k:
                    break
            tpos = rng.choice([1, 2]) if not five else rng.choice([2, 2, 1])   # индекс переводчика среди приложений
            key = (tuple(sorted(names)), tpos, five)
            if key not in seen_sets or len(seen_sets) > 4000:
                break
        seen_sets.add(key)
        order = names[:tpos] + ["translator"] + names[tpos:]
        taken: set = set()
        title = rng.choice(TITLES)
        title = [t.replace("{n}", str(len(order))) for t in title]
        slides = [{"kind": "cover", "photo": str(pick(["girl", "airport"], taken, no_face=False)),
                   "lines": title, "sub": rng.choice(SUBS), "cy": rng.uniform(0.35, 0.55)}]
        for j, a in enumerate(order, 1):
            if a == "translator":
                slides.append({"kind": "tr", "photo": str(pick(["food", "city", "train"], taken)),
                               "label": f"{j}. {rng.choice(TR_LABEL)}", "lines": rng.choice(TR_LINES),
                               "theme": rng.choice(["light", "dark"]), "crop": rng.choice([1340, 1460, 1560]),
                               "cy": rng.uniform(0.4, 0.6)})
            else:
                lab, lines, slots = APPS[a]
                slides.append({"kind": "app", "app": a, "photo": str(pick(slots, taken)), "label": f"{j}. {lab}",
                               "lines": rng.choice(lines), "cy": rng.uniform(0.35, 0.6)})
        if not five:
            slides.append({"kind": "close", "photo": str(pick(["girl", "city", "hotel"], taken)),
                           "lines": rng.choice(CLOSE), "cy": rng.uniform(0.35, 0.6)})
        assert len(slides) == 6, len(slides)
        out.append({"i": i + 1, "slides": slides, "seed": rng.randrange(1 << 30),
                    "icon_px": rng.choice([132, 144, 156]), "top_jit": rng.randint(-14, 14)})
    return out


# ---------------------------------------------------------------- слои (PIL один раз, дальше — тензор на видеокарте)
_LAYERS: dict = {}


def rounded(im: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), r, fill=255)
    im = im.convert("RGBA")
    im.putalpha(Image.fromarray(np.minimum(np.asarray(im.getchannel("A")), np.asarray(m))))
    return im


def icon_layer(app: str, px: int) -> Image.Image:
    key = ("icon", app, px)
    if key not in _LAYERS:
        p = APP / ("icon_1024.png" if app == "translator" else f"other_apps/{app}.png")
        ic = rounded(Image.open(p).convert("RGB").resize((px, px), Image.LANCZOS), round(px * 0.225))
        _LAYERS[key] = add_shadow(ic, blur=10, opacity=0.35, offset=(0, 5), grow=1, pad=24)
    return _LAYERS[key]


def card_layer(theme: str, crop: int, h: int) -> Image.Image:
    """Настоящая страница App Store (телефонный вид) — карточка со скруглением и мягкой тенью."""
    key = ("card", theme, crop, h)
    if key not in _LAYERS:
        im = Image.open(APP / f"store_top_{theme}.png").convert("RGB").crop((0, 0, 1179, crop))
        w = round(im.width * h / im.height)
        im = rounded(im.resize((w, h), Image.LANCZOS), 34)
        _LAYERS[key] = add_shadow(im, blur=18, opacity=0.45, offset=(0, 8), grow=1, pad=40)
    return _LAYERS[key]


def to_t(S: Slides, im: Image.Image) -> torch.Tensor:
    return torch.from_numpy(np.asarray(im.convert("RGBA")).copy()).permute(2, 0, 1).float().to(S.dev)


def paste(S: Slides, t: torch.Tensor, lay: Image.Image, x: int, y: int) -> None:
    key = ("t", id(lay))
    a = _LAYERS.get(key)
    if a is None:
        a = _LAYERS[key] = to_t(S, lay)
    _, lh, lw = a.shape
    al = a[3:4] / 255.0
    t[:, y:y + lh, x:x + lw] = t[:, y:y + lh, x:x + lw] * (1 - al) + a[:3] * al


def shade_top(S: Slides, t: torch.Tensor, h: int, k: float) -> None:
    """Мягкое затемнение сверху под текстом (не плашка): градиент 0→k."""
    g = torch.linspace(k, 0, h, device=S.dev)[None, :, None]
    t[:, :h, :] *= (1 - g)



_PROG = Path(__file__).resolve().parent / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"


def prog(stage: str, done: int, total: int) -> None:
    try:
        _PROG.parent.mkdir(parents=True, exist_ok=True)
        _PROG.write_text(json.dumps({"name": "2559 переводчик · эксперт-карусели", "stage": stage, "done": done,
                                     "total": total}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def save_ok(S: Slides, t: torch.Tensor, dest: Path, quality: int = 94, grain: float = 0.0, seed: int = 0) -> None:
    """Кадр собран на видеокарте, а JPEG кодируем на процессоре: nvjpeg (Slides.save) портил ~2,5 % файлов
    (ffmpeg: «invalid data», PIL часто не замечает) — и из потоков, и под замком."""
    import torchvision
    if grain:
        g = torch.Generator(device=S.dev).manual_seed(seed)
        t = t + torch.randn((1,) + t.shape[1:], device=S.dev, generator=g) * grain
    u8 = t.clamp(0, 255).round().to(torch.uint8).cpu()
    data = torchvision.io.encode_jpeg(u8, quality=quality).numpy().tobytes()
    tmp = dest.with_name(dest.stem + ".part.jpg")
    tmp.write_bytes(data)
    tmp.replace(dest)


# ---------------------------------------------------------------- слайды
def render(S: Slides, car: dict, fmt: str) -> list[torch.Tensor]:
    """fmt '34' — карусель 1080×1440; '916' — кадр ролика 1080×1920 (своя безопасная рамка)."""
    rng = random.Random(car["seed"])
    W, H = S.W, S.H
    y0 = 104 if fmt == "34" else 250              # верх текстового блока (3:4: y ≥ 6 %; 9:16: y ≥ 200)
    y0 += car["top_jit"]
    ybot = round(H * 0.78) if fmt == "34" else 1536
    k = 1.0 if fmt == "34" else 1.12                # в ролике рамка шире — текст крупнее
    res = []
    for s in car["slides"]:
        t = S.photo(Path(s["photo"]), cy=s["cy"], rng=rng, zoom=(1.0, 1.12))
        if s["kind"] == "cover":
            shade_top(S, t, int(H * 0.45), 0.30)
            px = round((66 if len(s["lines"]) <= 2 else 60) * k)
            b = S.text(t, s["lines"], px, W // 2, y0 + 40)
            if s["sub"]:
                S.text(t, [s["sub"]], round(40 * k), W // 2, b[3] + 26)
        elif s["kind"] == "close":
            shade_top(S, t, int(H * 0.45), 0.28)
            S.text(t, s["lines"], round(58 * k), W // 2, y0 + 60)
        elif s["kind"] == "app":
            shade_top(S, t, int(H * 0.5), 0.32)
            ipx = round(car["icon_px"] * k)
            ic = icon_layer(s["app"], ipx)
            paste(S, t, ic, W // 2 - ic.width // 2, y0 - 24)
            b = S.text(t, [s["label"]], round(60 * k), W // 2, y0 + ipx + 22)
            S.text(t, s["lines"], round(44 * k), W // 2, b[3] + 22)
        else:  # переводчик: подпись сверху + настоящая страница App Store
            t *= 0.62                                   # фон приглушён, главный объект — страница стора
            b = S.text(t, [s["label"]], round(54 * k), W // 2, y0 - 6)
            b2 = S.text(t, s["lines"], round(42 * k), W // 2, b[3] + 16)
            if s.get("lines2"):                         # правка 25.12: строки про разработчика QAS DOO — отдельным блоком
                b2 = S.text(t, s["lines2"], round(42 * k), W // 2, b2[3] + 20)
            top = b2[3] + 34
            maxw = 712 if fmt == "34" else 788                # карточка целиком в безопасной рамке (x 180–900 / 140–940)
            h = min(ybot - 6 - top, 900 if fmt == "34" else 1060, int(maxw * s["crop"] / 1179))
            cd = card_layer(s["theme"], s["crop"], h)
            x = W // 2 - cd.width // 2
            y = top - 40                                # pad тени
            if bad := check_box(W, H, (x + 40, top, x + cd.width - 40, top + h)):
                raise SystemExit(f"карточка вне рамки: {bad}")
            paste(S, t, cd, x, y)
        res.append(t)
    return res


def slides_obj(fmt: str) -> Slides:
    if fmt == "34":
        return Slides(W=1080, H=1440, text_layer=E.text_layer, add_shadow=add_shadow)
    return Slides(W=1080, H=1920, text_layer=E.text_layer, add_shadow=add_shadow, safe=(144, 936, 204, 0.80))


def build_cars(cars: list[dict], out: Path, threads: int = 6) -> None:
    out.mkdir(parents=True, exist_ok=True)
    S = slides_obj("34")
    S.preload(sorted({s["photo"] for c in cars for s in c["slides"]}))

    def one(c):
        if all((out / f"sort_{k}_{c['i']}_1.jpg").exists() for k in range(1, 7)):
            return
        for k, t in enumerate(render(S, c, "34"), 1):
            save_ok(S, t, out / f"sort_{k}_{c['i']}_1.jpg", quality=94, grain=1.2, seed=c["seed"] + k)
    with ThreadPoolExecutor(threads) as ex:
        for n, _ in enumerate(ex.map(one, cars), 1):
            prog("карусели 3:4", n, len(cars))
            if n % 25 == 0:
                print(f"  карусели {n}/{len(cars)}", flush=True)


def build_vids(cars: list[dict], out: Path, threads: int = 3) -> list[Path]:
    """Ролик 9:16: 6 слайдов по 2.0–2.4 с, без переходов (кадры — сырой rgb24 → NVENC), музыка noCID −16 LUFS."""
    out.mkdir(parents=True, exist_ok=True)
    S = slides_obj("916")
    S.preload(sorted({s["photo"] for c in cars for s in c["slides"]}))
    from core import gpu_ffmpeg as G
    done = []

    def one(c):
        dest = out / f"{c['i']}_2559_translator.mp4"
        if dest.exists():
            done.append(dest); return
        rng = random.Random(c["seed"] + 7)
        tdir = WORK / "vtmp" / str(c["i"])
        tdir.mkdir(parents=True, exist_ok=True)
        ts = render(S, c, "916")
        durs = [rng.uniform(2.6, 3.0)] + [rng.uniform(2.0, 2.4) for _ in ts[1:]]
        lst = []
        for k, t in enumerate(ts, 1):
            save_ok(S, t, tdir / f"{k}.jpg", quality=96, grain=1.0, seed=c["seed"] + k)
            lst.append(f"file '{(tdir / f'{k}.jpg').as_posix()}'\nduration {durs[k - 1]:.3f}")
        lst.append(f"file '{(tdir / f'{len(ts)}.jpg').as_posix()}'")
        (tdir / "list.txt").write_text("\n".join(lst) + "\n", encoding="utf-8")
        total = sum(durs)
        tr = NOCID / rng.choice(TRACKS)
        ss = rng.uniform(0, 20)
        tmp = dest.with_suffix(".part.mp4")
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tdir / "list.txt"),
               "-ss", f"{ss:.2f}", "-i", str(tr),
               "-filter_complex", f"[0:v]fps=30,trim=duration={total:.3f},setpts=PTS-STARTPTS,"
               f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v];"
               f"[1:a]atrim=0:{total:.3f},asetpts=N/SR/TB,afade=t=in:d=0.3,"
               f"afade=t=out:st={total - 0.6:.3f}:d=0.6,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100[a]",
               "-map", "[v]", "-map", "[a]", *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}",
               *G.CLEAN, str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg {dest.name}: {r.stderr[-400:]}")
        tmp.replace(dest)
        done.append(dest)
    with ThreadPoolExecutor(threads) as ex:
        for n, _ in enumerate(ex.map(one, cars), 1):
            prog("ролики YT 9:16", n, len(cars))
            if n % 20 == 0:
                print(f"  ролики {n}/{len(cars)}", flush=True)
    return done


def check_vids(paths: list[Path]) -> list[str]:
    """bad_frames (пустые/зелёные/чёрные/повторы посреди движения не ждём — слайд-шоу) + длина + громкость."""
    from core import gpu_ffmpeg as G
    bad = []

    def one(p):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,codec_type,"
                            "sample_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True)
        js = json.loads(r.stdout)
        v = [s for s in js["streams"] if s["codec_type"] == "video"][0]
        a = [s for s in js["streams"] if s["codec_type"] == "audio"]
        if (v["width"], v["height"], v["r_frame_rate"]) != (1080, 1920, "30/1") or not a:
            return f"{p.name}: формат {v['width']}x{v['height']} {v['r_frame_rate']} audio={bool(a)}"
        bf = [f for f in G.bad_frames(p) if True]
        # в слайд-шоу «повтор кадра» — норма; ищем только пустые/зелёные/чёрные (bad_frames их тоже отдаёт)
        L = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-map", "0:a", "-af", "ebur128",
                            "-f", "null", "-"], capture_output=True, text=True).stderr
        lufs = float([ln for ln in L.splitlines() if ln.strip().startswith("I:")][-1].split()[1])
        if not -17.5 <= lufs <= -12:
            return f"{p.name}: громкость {lufs}"
        return None if not bf else f"{p.name}: bad_frames {bf[:5]}"
    with ThreadPoolExecutor(6) as ex:
        for r in ex.map(one, paths):
            if r:
                bad.append(r)
    return bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    cars = plan(300)
    (WORK / "plan.json").write_text(json.dumps(cars, ensure_ascii=False, indent=0), encoding="utf-8")
    if mode == "test":
        d = WORK / "test"
        d.mkdir(parents=True, exist_ok=True)
        build_cars(cars[:1], d, threads=1)
        vids = build_vids([cars[1], cars[2], cars[3]], d, threads=3)
        print("проверка роликов:", check_vids(vids) or "ок")
    elif mode == "car":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 300
        build_cars(cars[:n], OUT_CAR)
    elif mode == "vid":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
        vids = build_vids(cars[:n], OUT_VID)
        bad = check_vids(sorted(OUT_VID.glob("*.mp4")))
        print("брак:", bad or "нет", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
