"""POST-2376 PolyAlertHub — ролики 9:16 ≥15 с из записи экрана (output/_work/2376/rec, record_2376.py).
B: реакция лица (UGC Влада, fr) + «I need to find whoever showed me this» → демо: Polymarket Copy link → PolyAlertHub
   (вставка → Analyze → рынок → YES/NO) → Polymarket Buy → $25 (Trade не жмём).
A: «3 websites they don't want you to know about»: сайт 1 → PolyAlertHub («might actually be the craziest») → сайт 3.
Голос — TikTok TTS (downloads/2376/tts), музыка noCID тихо, −14 LUFS. Подписи — внизу в рамке (y ≤ 1540), крюк сверху.
  python build_2376.py --tests"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402

REC = ROOT / "output" / "_work" / "2376" / "rec"
TTS = ROOT / "downloads" / "2376" / "tts"
POOL = ROOT / "downloads" / "1781" / "pool"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
WORK = ROOT / "output" / "_work" / "2376" / "build"
EMO = ROOT / "assets" / "emoji_apple_64"
FONT = str(ROOT / "fonts" / "TikTokSans-Bold.ttf")
W, H, FPS = 1080, 1920, 30
X0, X1 = 150, 930                         # рамка текста 9:16 (x 140–940)
CAP_BOTTOM = 1500                         # низ подписей (рамка y ≤ 1540)
HOOK_TOP = 250                            # верх крюка (рамка y ≥ 200)

# лица (клип, начало, конец) — окна по листам 4 к/с
FACE_SHOCK = [("v_fr3_IMG_8077", 0.20, 2.45), ("v_fr3_IMG_8079", 0.00, 2.20), ("v_fr3_IMG_8084", 0.00, 2.30),
              ("v_fr3_IMG_8085", 0.70, 2.95), ("v_fr2_IMG_5721", 1.75, 4.00)]
FACE_TALK = [("v_fr2_IMG_5724", 0.00, 2.40), ("v_fr2_IMG_5722", 0.00, 2.40)]
B_HOOKS = {"b_hook": "I need to find whoever / showed me this 😭",
           "b_hook2": "I'm going to kiss / the person who / showed me this 😭"}
CAPS = {"copy": "take any Polymarket market / & copy the link",
        "paste": "paste it into PolyAlertHub / & pick the market",
        "result": "it shows which side has more / historically profitable traders 👀",
        "trade": "then you decide for yourself",
        "a_hook": "3 websites they don't / want you to know about",
        "a_two": "2. PolyAlertHub / this one might actually / be the craziest 🤯"}
SITES = {"radio": "{n}. radio.garden / live radio from anywhere on earth",       # « / » — перенос; {n} — 1 или 3
         "spend": "{n}. neal.fun/spend / spend Bill Gates' money",
         "tpdne": "{n}. thispersondoesnotexist.com / every refresh = a new AI face"}
SITE_NAME = {"radio": "radio.garden", "spend": "neal.fun/spend", "tpdne": "thispersondoesnotexist.com"}
VO_TEXT = {"copy": "Take any | Polymarket market | and copy the link.",   # = tts_2376.py; « | » — куски субтитров по смыслу
           "paste": "Paste it into | PolyAlertHub, | pick the market,",
           "result": "and it shows you | which side has more | historically | profitable traders.",
           "trade": "Then you decide | for yourself.",
           "a_two": "Number two | might actually be | the craziest.",
           "radio": "Number {n}. | Radio Garden. | Spin the globe | and listen | to live radio | from anywhere.",
           "spend": "Number {n}. | Spend | Bill Gates' money, | and see | how fast | it runs out.",
           "tpdne": "Number {n}. | This person | does not exist. | Every refresh | is a brand new | AI face."}
NUM = {1: "one", 3: "three"}
SUB_FONT = str(ROOT / "fonts" / "inter" / "Inter-Bold.ttf")
SUB_PX, SUB_STROKE, SUB_COLOR = 58, 6, (255, 221, 0, 255)   # жёлтый, КАПС, 2–3 слова под голос (юзер 16.12: «жёлтый, поменьше»)
SUB_CY = 1496                                               # центр строки субтитров — на чёрном под квадратом (рамка y ≤ 1540)
# v2 (16.12, Карина: «графики не оч, $25 → To win = гарантированный выигрыш, обрежем квадратом в середине»):
# весь ролик — квадрат 1080×1080 по центру, сверху/снизу чёрное (как 1816); тайтл на чёрном сверху, субтитры — под квадратом;
# экрана покупки нет — демо кончается на результате PolyAlertHub; Polymarket — кадр страницы рынка со списком из старой записи pm_trade (без графика, без покупки).
SQ = 1080
SQ_Y = 380                                                  # квадрат y 380–1460; тайтл в полосе 200–380
CROP_Y = {"face": 220, "pm_trade": 0, "pah": 300, "site_radio": 500, "site_spend": 0, "site_tpdne": 420}   # верх окна в кадре 1080×1920
VER = "v2"
HOOK_TOP_V2 = 200                                           # тайтл — по центру полосы 200–380 (рамка y ≥ 200)
WEAK = {"the", "a", "an", "and", "to", "any", "of", "it", "you", "which", "from", "into", "is", "has", "more", "how",
        "be", "for", "see", "this", "brand", "historically"}
TRACKS = ["lofi_568156.mp3", "house_538759.mp3", "funk_503900.mp3", "lofi_573883.mp3", "hiphop_525029.mp3"]
EMOJI = {"😭": "1f62d", "👀": "1f440", "🤯": "1f92f"}


def marks(name: str) -> dict:
    return json.loads((REC / f"{name}.json").read_text())


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


def _save(img, p: Path) -> None:
    """Слой пишется один раз и целиком (temp → rename): ПК и ноутбук берут его из общей папки."""
    if p.exists():
        return
    tmp = p.with_name(f"{p.stem}.{os.getpid()}.{threading.get_ident()}.tmp.png")
    img.save(tmp)
    try:
        os.replace(tmp, p)
    except OSError:
        tmp.unlink(missing_ok=True)


@lru_cache(maxsize=64)
def text_png(text: str, style: str) -> tuple[str, int, int]:
    """Строки « / » по смыслу. style: hook — белый с чёрной обводкой; plate — белый на тёмных плашках (читается и на белом Polymarket, и на тёмном PAH).
    Возвращает (png, ширина, высота); эмодзи в конце строки — картинкой Apple."""
    px = 62 if style == "hook" else 46
    lines = [s.strip() for s in text.split(" / ")]
    while style == "hook" and px > 44 and max(ImageFont.truetype(FONT, px).getbbox(ln)[2] for ln in lines) + 16 + px > X1 - X0:
        px -= 2                               # длинный адрес сайта — мельче, в одну строку
    f = ImageFont.truetype(FONT, px)
    rows = []
    for ln in lines:
        emo = None
        for ch, code in EMOJI.items():
            if ln.endswith(ch):
                emo, ln = code, ln[: -len(ch)].rstrip()
        w = f.getbbox(ln)[2] + (int(px * 1.15) if emo else 0)
        rows.append((ln, emo, w))
    lh = int(px * 1.28) if style == "hook" else int(px * 1.62)
    width = min(X1 - X0, max(r[2] for r in rows) + 60)
    assert max(r[2] for r in rows) + (44 if style == "plate" else 16) <= X1 - X0, f"широко: {text}"
    img = Image.new("RGBA", (X1 - X0, lh * len(rows) + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, (ln, emo, w) in enumerate(rows):
        x = (img.width - w) // 2
        y = 10 + i * lh
        if style == "plate":
            d.rounded_rectangle((x - 22, y, x + w + 22, y + lh - 8), radius=16, fill=(12, 12, 14, 215))
            d.text((x, y + (lh - 8 - px) // 2 - int(px * 0.12)), ln, font=f, fill=(255, 255, 255, 255))
        else:
            d.text((x, y), ln, font=f, fill=(255, 255, 255, 255), stroke_width=7, stroke_fill=(0, 0, 0, 255))
        if emo:
            e = Image.open(EMO / f"{emo}.png").convert("RGBA").resize((int(px * 1.05),) * 2, Image.LANCZOS)
            ex = x + f.getbbox(ln)[2] + int(px * 0.12)
            ey = y + (lh - 8 - e.height) // 2 if style == "plate" else y + int(px * 0.08)
            img.alpha_composite(e, (ex, max(0, ey)))
    del width
    bb = img.getbbox()
    img = img.crop((0, 0, img.width, bb[3] + 4))
    WORK.mkdir(parents=True, exist_ok=True)
    p = WORK / f"txt_{hashlib.md5((style + text).encode()).hexdigest()[:12]}.png"
    _save(img, p)
    return str(p), img.width, img.height


@lru_cache(maxsize=1)
def _words() -> dict:
    return json.loads((TTS / "words.json").read_text(encoding="utf-8"))


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


@lru_cache(maxsize=256)
def word_times(key: str, voice: str, text: str) -> tuple:
    """Слова текста голоса с временем (whisper по словам, сопоставление по буквам: «3» ↔ «three», «Polyaller Thub»)."""
    wh = _words()[f"{key}_{voice}"]
    script = text.split()
    sc = "".join(_norm(w) for w in script)
    ws, owner = "", []
    for i, (w, a, b) in enumerate(wh):
        ws += _norm(w); owner += [i] * len(_norm(w))
    cmap = [None] * len(sc)
    for blk in difflib.SequenceMatcher(None, sc, ws, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            cmap[blk.a + k] = blk.b + k
    known = [(i, c) for i, c in enumerate(cmap) if c is not None]
    for i in range(len(sc)):                  # несовпавшие буквы — между соседними совпавшими
        if cmap[i] is None:
            lo = max((k for k in known if k[0] < i), default=(-1, -1))
            hi = min((k for k in known if k[0] > i), default=(len(sc), len(ws)))
            cmap[i] = min(len(ws) - 1, max(0, round(lo[1] + (hi[1] - lo[1]) * (i - lo[0]) / (hi[0] - lo[0]))))
    out, pos = [], 0
    for w in script:
        n = len(_norm(w))
        if not n:
            continue
        a = wh[owner[cmap[pos]]][1]; b = wh[owner[cmap[pos + n - 1]]][2]
        out.append((w, a, max(b, a + 0.08))); pos += n
    return tuple(out)


def _sub_text(ws) -> str:
    return " ".join(w for w, *_ in ws).upper().rstrip(".,!")


def _sub_w(txt: str) -> float:
    return ImageFont.truetype(SUB_FONT, SUB_PX).getlength(txt) + 2 * SUB_STROKE


def sub_chunks(key: str, voice: str, text: str, t0: float) -> list:
    """Субтитры кусками по смыслу (« | » в VO_TEXT), время — по словам голоса → [(текст, a, b)]."""
    wt = word_times(key, voice, text.replace(" | ", " "))
    groups, i = [], 0
    for part in text.split(" | "):
        n = len([w for w in part.split() if _norm(w)])
        groups.append(wt[i:i + n]); i += n
    out = []
    for g in groups:
        out.append((_sub_text(g), t0 + g[0][1], t0 + g[-1][2] + 0.3))
    return out


def fix_subs(caps: list) -> list:
    """Субтитр держится до следующего (пауза < 0,6 с), не наезжает на следующий."""
    subs = sorted((c for c in caps if c[1] == "sub"), key=lambda c: c[2])
    out = [c for c in caps if c[1] != "sub"]
    for j, (txt, st, a, b) in enumerate(subs):
        b = max(a + 0.25, b)
        if j + 1 < len(subs):
            nxt = subs[j + 1][2]
            b = nxt if nxt - b < 0.3 else min(b, nxt)
        out.append((txt, st, a, b))
    return out


@lru_cache(maxsize=512)
def sub_png(text: str) -> tuple[str, int, int]:
    f = ImageFont.truetype(SUB_FONT, SUB_PX)
    w = int(_sub_w(text))
    assert w <= X1 - X0, f"широко: {text}"
    img = Image.new("RGBA", (X1 - X0, int(SUB_PX * 1.45)), (0, 0, 0, 0))
    ImageDraw.Draw(img).text(((img.width - f.getlength(text)) / 2, SUB_STROKE + 2), text, font=f, fill=SUB_COLOR,
                             stroke_width=SUB_STROKE, stroke_fill=(0, 0, 0, 255))
    WORK.mkdir(parents=True, exist_ok=True)
    p = WORK / f"sub_{hashlib.md5(text.encode()).hexdigest()[:12]}.png"
    _save(img, p)
    return str(p), img.width, img.height


def plan(kind: str, cand: str, voice: str, face: tuple, hook: str = "b_hook", track: int = 0, mirror: bool = False,
         sites: tuple = ("radio", "spend")) -> dict:
    """Сегменты [(источник, начало, конец)], подписи [(текст, стиль, t0, t1)], голос [(ключ, t)]."""
    segs, caps, vo = [], [], []
    t = 0.0

    def add(src, a, b):
        nonlocal t
        segs.append((src, a, b)); t0 = t; t += b - a
        return t0

    def say(key, t0, text):                  # голос + жёлтые субтитры по его словам
        vo.append((key, t0))
        caps.extend((txt, "sub", a, b) for txt, a, b in sub_chunks(key, voice, text, t0))

    def site_seg(tag, n):
        sd = dur(REC / f"site_{tag}.mp4")
        key = f"{tag}_{n}"
        need = max(3.6, dur(TTS / f"{key}_{voice}.wav") + 0.4)
        a = max(0.3, sd - need) if tag == "radio" else 0.3     # радио: конец записи — станция LA → глобус Калифорнии
        t0 = add(("rec", f"site_{tag}"), a, a + need)          # нехватку — тем же кадром
        caps.append((f"{n}. {SITE_NAME[tag]}", "hook", t0, t))
        say(key, t0 + 0.1, VO_TEXT[tag].replace("{n}", NUM[n]))
        return t0

    f, fa, fb = face
    if kind == "B":
        t0 = add(("face", f), fa, fb)
        caps.append((B_HOOKS[hook], "hook", t0, t)); vo.append((hook, t0 + 0.12))
    else:
        t0 = add(("face", f), fa, fb)
        caps.append((CAPS["a_hook"], "hook", t0, t)); vo.append(("a_hook", t0 + 0.08))
        site_seg(sites[0], 1)
    # v2: Polymarket — кадр страницы рынка со списком (без графика и без покупки) из старой записи pm_trade, держим под голос
    st = "newsom" if cand == "pritzker" else cand          # у Pritzker запись проскочила список — та же страница события
    ts = marks(f"pm_trade_{st}")["buy"] - 0.15
    hold = max(2.6, dur(TTS / f"{'a_two' if kind == 'A' else 'copy'}_{voice}.wav") + 0.5)
    t_demo = add(("still", f"pm_trade_{st}"), ts, ts + hold)
    if kind == "A":                          # «Number two might actually be the craziest»
        say("a_two", t_demo + 0.05, VO_TEXT["a_two"])
    else:
        say("copy", t_demo + 0.1, VO_TEXT["copy"])
    m = marks(f"pah_{cand}")
    a = m["input"] - 0.4
    tr = m["result"] - a                     # от начала куска
    t_tr = tr + 0.35 + dur(TTS / f"result_{voice}.wav") + 0.3          # «Then you decide…» — на том же результате
    end = max(tr + 3.6, t_tr + dur(TTS / f"trade_{voice}.wav") + 0.6)  # экрана покупки ($25 → To win) больше нет
    t0 = add(("rec", f"pah_{cand}"), a, a + end)
    say("paste", t0 + 0.3, VO_TEXT["paste"])
    say("result", t0 + tr + 0.35, VO_TEXT["result"])
    say("trade", t0 + t_tr, VO_TEXT["trade"])
    if kind == "A":
        caps.append(("2. PolyAlertHub 🤯", "hook", t_demo, t))   # номер пункта сверху всё демо
        site_seg(sites[1], 3)
    caps = fix_subs(caps)
    return {"kind": kind, "cand": cand, "voice": voice, "segs": segs, "caps": caps, "vo": vo, "T": round(t, 3),
            "track": TRACKS[track % len(TRACKS)], "mirror": mirror}


def render(p: dict, out: Path) -> Path:
    args, fc, k = ["ffmpeg", "-v", "error", "-y"], [], 0
    vlabels = []
    for i, (src, a, b) in enumerate(p["segs"]):
        path = POOL / f"{src[1]}.mp4" if src[0] == "face" else REC / f"{src[1]}.mp4"
        tin = 0.3 if src[0] == "still" else b - a
        args += ["-c:v", "h264_cuvid", "-surfaces", "8", "-ss", f"{a:.3f}", "-t", f"{tin:.3f}", "-i", str(path)]   # распаковка NVDEC → кадры в памяти
        flt = f"[{k}:v]fps={FPS},setpts=PTS-STARTPTS,setsar=1"
        have = dur(path) - a
        if src[0] == "still":                 # один кадр страницы — держим
            flt += f",trim=end_frame=1,tpad=stop_mode=clone:stop_duration={b - a + 0.1:.3f}"
        elif have < b - a:                    # статичный конец записи (страница не менялась) — тем же кадром
            flt += f",tpad=stop_mode=clone:stop_duration={b - a - have + 0.1:.3f}"
        if src[0] == "face":                  # лицо — на весь экран, зум 1,08 (юзер 16.12: «девушка в квадрат не нужна»)
            flt += ",scale=1166:2074,crop=1080:1920" + (",hflip" if p["mirror"] else "")
        else:                                 # запись экрана — квадрат по месту действия (без зума), сверху/снизу чёрное
            flt += (f",crop={SQ}:{SQ}:0:{CROP_Y[src[1] if src[1].startswith('site_') else src[1].rsplit('_', 1)[0]]}"
                    f",pad={W}:{H}:0:{SQ_Y}:black")
        fc.append(flt + f",setsar=1,trim=duration={b - a:.3f}[v{i}]")
        vlabels.append(f"[v{i}]"); k += 1
    fc.append("".join(vlabels) + f"concat=n={len(vlabels)}:v=1:a=0,format=yuv420p[base]")
    last = "base"
    for j, (text, style, t0, t1) in enumerate(p["caps"]):
        png, w, h = sub_png(text) if style == "sub" else text_png(text, style)
        args += ["-i", png]
        if style == "hook":                   # на лице (с 0 с) — как в v1; над квадратом — по центру чёрной полосы
            y = HOOK_TOP if t0 < 0.01 else max(HOOK_TOP_V2, (HOOK_TOP_V2 + SQ_Y - h) // 2)
        else:
            y = SUB_CY - h // 2 if style == "sub" else CAP_BOTTOM - h
        fc.append(f"[{last}][{k}:v]overlay=x={X0}:y={y}:enable='between(t,{t0:.3f},{t1:.3f})'[o{j}]")
        last = f"o{j}"; k += 1
    T = p["T"]
    alabels = []
    for j, (key, t) in enumerate(p["vo"]):
        args += ["-i", str(TTS / f"{key}_{p['voice']}.wav")]
        ms = int(t * 1000)
        fc.append(f"[{k}:a]aresample=48000,adelay={ms}|{ms}[a{j}]"); alabels.append(f"[a{j}]"); k += 1
    args += ["-i", str(NOCID / p["track"])]
    fc.append(f"[{k}:a]aresample=48000,atrim=0:{T:.3f},volume=0.16,afade=t=out:st={T - 0.5:.3f}:d=0.5[mus]")
    alabels.append("[mus]")
    fc.append("".join(alabels) + f"amix=inputs={len(alabels)}:normalize=0:duration=longest,atrim=0:{T:.3f},"
              "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    args += ["-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "[aout]", "-t", f"{T:.3f}", "-r", str(FPS)]
    enc = list(gpu_ffmpeg.NVENC)
    enc[enc.index("-cq") + 1] = "21"
    enc[enc.index("-maxrate") + 1] = "12M"
    enc[enc.index("-bufsize") + 1] = "24M"
    args += enc + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"] + gpu_ffmpeg.CLEAN + [str(out)]
    subprocess.run(args, check=True, timeout=240)
    return out


TESTS = [  # вид, кандидат, голос, лицо, крюк, трек, зеркало, сайты A (1-й, 3-й)
    ("B", "newsom", "en_us_001", FACE_SHOCK[0], "b_hook", 0, False, None),
    ("B", "shapiro", "en_us_006", FACE_SHOCK[3], "b_hook2", 1, False, None),
    ("A", "buttigieg", "en_us_001", FACE_TALK[0], "b_hook", 3, False, ("radio", "spend")),
    ("A", "newsom", "en_us_006", FACE_TALK[1], "b_hook", 4, True, ("spend", "tpdne")),
]

CANDS = ["newsom", "shapiro", "buttigieg", "pritzker", "beshear"]
VOICES = ["en_us_001", "en_us_006"]
PAIRS = [("radio", "spend"), ("radio", "tpdne"), ("spend", "radio"), ("spend", "tpdne"), ("tpdne", "radio"),
         ("tpdne", "spend")]
NAME = f"2376_polyalerthub_{VER}"           # v2 — новая папка (сданная v1 не трогаем)
NAS = Path(chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi")


def batch(n_b: int = 100, n_a: int = 100) -> list[dict]:
    """B: 100 разных сочетаний кандидат × голос × лицо × крюк; A: кандидат × голос × пара сайтов × лицо. Вперемешку."""
    bs, as_ = [], []
    for i in range(n_b):
        c, v, f, h = i % 5, (i // 5) % 2, (i // 10) % 5, (i // 50) % 2
        bs.append(plan("B", CANDS[c], VOICES[v], FACE_SHOCK[f], ("b_hook", "b_hook2")[h], (i + 2 * f) % 5, (c + f) % 2 == 1))
    for i in range(n_a):
        c, v, pr, f = i % 5, (i // 5) % 2, (i // 10) % 6, (i // 60) % 2
        as_.append(plan("A", CANDS[c], VOICES[v], FACE_TALK[f], "b_hook", (i + 3 * pr) % 5, (i // 5 + c) % 2 == 1, PAIRS[pr]))
    out = []
    for x, y in zip(bs, as_):
        out += [x, y]
    return out


def check(o: Path, T: float) -> str:
    """Готовый ролик: 1080×1920, 30 к/с, звук 48 кГц, длина по плану, без зелёных/чёрных кадров. Пусто — ок."""
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,"
                                    "sample_rate:format=duration", "-of", "json", str(o)], capture_output=True, text=True).stdout)
    v = [x for x in pr["streams"] if x["codec_type"] == "video"][0]
    a = [x for x in pr["streams"] if x["codec_type"] == "audio"]
    if (v["width"], v["height"], v["r_frame_rate"]) != (1080, 1920, "30/1") or not a or a[0]["sample_rate"] != "48000":
        return f"формат {v['width']}x{v['height']} {v['r_frame_rate']}"
    if abs(float(pr["format"]["duration"]) - T) > 0.2:
        return f"длина {pr['format']['duration']} ≠ {T}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-i", str(o),
                          "-vf", "scale_cuda=54:96,hwdownload,format=nv12,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True).stdout   # распаковка и уменьшение на видеокарте — процессор свободен для сборок
    import numpy as np
    m = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16).mean(axis=(1, 2))
    bad = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    return f"зелёные/чёрные кадры {bad[:5]}" if bad else ""


def run_batch(procs: int = 3, reverse: bool = False) -> None:
    """Партия на ПК + ноутбуке: заявки core.farm_node.Claims, каждый готовый — сразу на NAS; ноутбук идёт с конца."""
    import shutil
    from core.farm_node import REMOTE, Claims, Progress
    from core.gpu_slots import gpu_slot
    prog = Progress("build_2376.py")
    out = ROOT / "output" / f"{NAME}_200"
    pj = out / "plan.json"
    if pj.exists():
        plans = json.loads(pj.read_text(encoding="utf-8"))
    else:
        plans = batch()
        out.mkdir(parents=True, exist_ok=True)
        pj.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    N = len(plans)
    nas = NAS / out.name                     # NAS видит только ПК (у ноутбука нет доступа) — ПК и копирует
    cl = Claims(ROOT / "output" / "_work" / "2376" / f"claims_{VER}")
    stop = threading.Event()
    if not REMOTE:
        nas.mkdir(parents=True, exist_ok=True)

        def sync():                          # готовые ноутбуком — на NAS сразу, по мере появления
            while not stop.wait(10):
                for k in range(N):
                    o = out / f"{NAME}_{k + 1:03d}_1.mp4"
                    if cl.is_done(f"{k + 1:03d}") and o.exists() and not nas_ok(o):
                        try:
                            shutil.copy2(o, nas / o.name)
                        except OSError:
                            pass
        threading.Thread(target=sync, daemon=True).start()
    made, t0 = [0], time.time()

    def nas_ok(o: Path) -> bool:
        q = nas / o.name
        return o.exists() and q.exists() and q.stat().st_size == o.stat().st_size

    def go(k):
        key = f"{k + 1:03d}"
        o = out / f"{NAME}_{key}_1.mp4"
        if cl.is_done(key) or not cl.take(key):
            return
        if not nas_ok(o):
            err = "?"
            for _ in range(3):
                try:
                    with gpu_slot():
                        render(plans[k], o)
                    err = check(o, plans[k]["T"])
                except Exception as e:      # noqa: BLE001 — сбой ffmpeg/драйвера: пересобрать
                    err = str(e)[-200:]
                if not err:
                    break
                time.sleep(2)
            if err:
                print(f"{o.name}: БРАК {err}", flush=True)
                o.unlink(missing_ok=True); cl.drop(key)
                return
            if not REMOTE:
                shutil.copy2(o, nas / o.name)    # каждый готовый — сразу на NAS
            made[0] += 1
        cl.done(key)
        nd = len(list(cl.d.glob("*.done")))
        prog("2376 PolyAlertHub: сборка → NAS", nd, N)
        if made[0] and made[0] % 20 == 0:
            print(f"здесь {made[0]}, всего {nd}/{N}, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)

    while True:
        rest = [k for k in range(N) if not cl.is_done(f"{k + 1:03d}")]
        if not rest:
            break
        with ThreadPoolExecutor(procs) as ex:
            list(ex.map(go, rest[::-1] if reverse else rest))
        if any(not cl.is_done(f"{k + 1:03d}") for k in range(N)):
            time.sleep(15)                   # остальное собирает другая машина — ждём, брошенное заберём
    stop.set()
    if not REMOTE:                           # ПК: всё ли на NAS
        for k in range(N):
            o = out / f"{NAME}_{k + 1:03d}_1.mp4"
            if o.exists() and not nas_ok(o):
                shutil.copy2(o, nas / o.name)
        n_nas = len(list(nas.glob(f"{NAME}_*_1.mp4")))
        print(f"ИТОГ: на NAS {n_nas}/{N}, эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
        print(f"NAS: {nas}", flush=True)
    else:
        print(f"ИТОГ ноутбук: собрал {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    prog.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.batch:
        run_batch(a.procs, a.reverse)
        raise SystemExit(0)
    out = ROOT / "output" / "_work" / "2376" / f"test_{VER}"
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i, (kind, cand, voice, face, hook, track, mir, st) in enumerate(TESTS, 1):
        if a.only and str(i) not in a.only.split(","):
            continue
        jobs.append((plan(kind, cand, voice, face, hook, track, mir, st or ("radio", "spend")),
                     out / f"2376_{VER}_test{i}_{kind}_{cand}.mp4"))

    def go(j):
        p, o = j
        render(p, o)
        bad = gpu_ffmpeg.bad_frames(o)
        print(f"{o.name}: {p['T']:.1f} с, плохих кадров {len(bad)}", flush=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(go, jobs))
