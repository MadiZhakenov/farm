"""POST-2679 «Уник» v2 — 10 форматов (каждый — свой вид, своя структура и свой звук):
01 podcast   — диктор (женский голос) + «волна голоса»
02 newsreel  — старая кинохроника: сепия, царапины, титр, британский диктор
03 newspaper — газетная полоса: ч/б «фото», заголовок, статья набирается по ходу истории
04 comic     — комикс: рисованный фильтр, панели-стоп-кадры, надписи-звуки
05 quiz      — викторина перед развязкой: вопрос, A/B/C, отсчёт, ответ
06 vhs       — кассета: финал → перемотка назад → просмотр; помехи, счётчик
07 casefile  — досье: фото на скрепке, машинописные строки, штампы, диктор (мужской)
08 trailer   — трейлер: карточки + быстрые куски, «голос трейлера»
09 party     — совместный просмотр: чат зрителей поверх кадра, реакции
10 letter    — письмо герою: рукописные строки, мягкий женский голос"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

import build_2679_uniq as B
from k2679_data import LETTER, NARR, TRAILER
from k2679_eng import (DEV, FPS, F_BEBAS, F_HAND, F_INTER_B, F_INTER_M, F_INTER_SB, F_LILITA, F_MONO, F_NEWS, F_PLAY, F_PLAY_I, F_TYPE, H,
                       TL, TTS, W, drop_shadow, envelope, icon_circle, narr_track, noise_tex, ptext, rot_img, stamp, vfont, vignette, wav_dur, wrap)

KN = {1: "podcast", 2: "newsreel", 3: "newspaper", 4: "comic", 5: "quiz", 6: "vhs", 7: "casefile", 8: "trailer", 9: "party", 10: "letter"}
AMBER, WHITE, INK = B.AMBER, B.WHITE, B.INK
CREAM = (236, 224, 196)

HEAD = {"bell": ["WOMAN RINGS FOG BELL", "BY HAND FOR 20 HOURS"], "ferry": ["CAPTAIN PLUGS SINKING", "FERRY WITH HIS BODY"],
        "ring": ["ENGAGEMENT RING", "WAS RADIOACTIVE"], "elephant": ["ELEPHANT CLIMBS", "270-FOOT CLIFF"],
        "croc": ["GIRL, 12, PULLS MAN", "FROM CROCODILE"], "dog": ["SMALLEST PUPPY", "SAVES MASTER TWICE"],
        "nurse": ["FEVER PATIENT SAVES", "NINE CHILDREN"]}
SUBJ = {"bell": "JULIET NICHOLS", "ferry": "CAPT. THOMAS SCOTT", "ring": "ELIZABETH", "elephant": "BANDOOLA", "croc": "GIRL, AGE 12",
        "dog": "TAMA", "nurse": "MARY McCANN"}
PLACE = {"bell": "SAN FRANCISCO, 1906", "ferry": "NEW YORK, 1870", "ring": "NEW YORK, 1947", "elephant": "BURMA, 1944",
         "croc": "AUSTRALIA, 1981", "dog": "JAPAN", "nurse": "NEW YORK, 1904"}
PORTRAIT = {"bell": 12.3, "ferry": 15.0, "ring": 4.5, "elephant": 7.5, "croc": 6.8, "dog": 16.3, "nurse": 56.5}
QUIZ = {
    "bell": dict(t=27.75, q=["THE MACHINE BREAKS AGAIN.", "WHAT DOES SHE DO?"], opts=["WAITS FOR HELP", "GRABS A NAIL HAMMER", "LIGHTS A FIRE"], ok=1),
    "ferry": dict(t=27.75, q=["THE WATER KEEPS COMING.", "WHAT DOES HE USE?"], opts=["A WOODEN DOOR", "THE ANCHOR", "HIS OWN BODY"], ok=2),
    "ring": dict(t=27.75, q=["SHE GETS THE RING TESTED.", "WHAT DO THEY FIND?"], opts=["IT'S RADIOACTIVE", "IT'S FAKE GOLD", "IT'S POISONED"], ok=0),
    "elephant": dict(t=33.75, q=["ONE FOOT UP. HE FREEZES.", "WHAT DOES HE DO?"], opts=["TURNS BACK", "CLIMBS", "WAITS FOR NIGHT"], ok=1),
    "croc": dict(t=38.25, q=["IT BITES AGAIN.", "WHAT DOES SHE DO?"], opts=["RUNS FOR HELP", "HITS IT WITH A STICK", "RIPS HIM OUT OF ITS MOUTH"], ok=2),
    "dog": dict(t=27.75, q=["HE GIVES UP.", "WHAT DOES TAMA DO?"], opts=["RUNS FOR HELP", "KEEPS DIGGING", "LIES DOWN BESIDE HIM"], ok=1),
    "nurse": dict(t=33.75, q=["SHE CAN HARDLY STAND.", "WHAT DOES SHE DO?"], opts=["GOES BACK IN", "CALLS THE DOCTORS", "FAINTS ON THE SAND"], ok=0),
}
COMIC = {
    "bell": [(6.3, "SNAP!"), (9.2, "CLANG!"), (19.0, "CLANG! CLANG!"), (29.5, "RUN!"), (33.0, "CLANG!!"), (48.0, "DAWN!")],
    "ferry": [(8.8, "CRAAASH!"), (11.5, "SPLASH!"), (14.5, "JUMP!"), (21.0, "STUFF IT!"), (29.0, "HOLD!!"), (43.0, "SAFE!")],
    "ring": [(1.0, "TICK…"), (9.0, "GASP!"), (17.5, "16 YEARS!"), (28.3, "BEEP! BEEP!"), (41.0, "1 IN 1,000!"), (54.5, "OUCH…")],
    "elephant": [(2.6, "BOOM!"), (14.2, "UP!"), (16.5, "CHIP! CHIP!"), (27.5, "FREEZE!"), (34.5, "STOMP!"), (49.5, "HE MADE IT!")],
    "croc": [(1.0, "SNAP!"), (8.8, "PULL!"), (16.0, "CHOMP!"), (23.5, "SPLASH!"), (38.8, "RRRIP!"), (47.6, "VROOM!")],
    "dog": [(6.3, "CRACK!"), (9.0, "DIG! DIG!"), (16.0, "WOOF!"), (20.8, "RUMBLE!"), (31.5, "DIG!!"), (45.6, "ALIVE!")],
    "nurse": [(2.6, "FIRE!"), (6.4, "SPLASH!"), (10.8, "GOT HIM!"), (19.5, "GULP!"), (34.5, "AGAIN!"), (53.2, "ALIVE!")],
}
ART = {"twenty hours and thirty-five minutes": "20 hours and 35 minutes", "eight more years": "8 more years", "It's nineteen forty-seven.": "It's 1947.",
       "about eighteen years": "about 18 years", "Sixteen years go by.": "16 years go by.", "About one piece in a thousand": "About 1 piece in 1,000",
       "Fifty-three elephants.": "53 elephants.", "Two hundred seventy feet": "270 feet", "Fifty feet.": "50 feet.", "Two hundred feet.": "200 feet.",
       "all fifty-three": "all 53", "twelve feet long. She's twelve years old.": "12 feet long. She's 12 years old.", "Over a thousand people": "Over 1,000 people"}


def art(txt: str) -> str:
    for a_, b_ in ART.items():
        txt = txt.replace(a_, b_)
    return txt


NAMES = ["mike_r", "jess.w", "danny_k", "sarah.b", "t_brooks", "emma_w", "noah.p", "liv_h"]
NCOL = [(255, 122, 122), (122, 200, 255), (255, 200, 90), (160, 235, 140), (214, 150, 255), (255, 160, 210), (130, 230, 220), (255, 170, 110)]
CHAT = {
    "bell": [(1.2, 0, "wait this is real??"), (4.0, 1, "a FOG machine 😮"), (6.6, 2, "oh no it broke"), (9.2, 3, "by HAND?!"), (12.4, 4, "all alone out there 🥺"),
             (15.0, 5, "2 hits = stay away"), (19.0, 6, "20 HOURS 😳😳"), (22.6, 0, "finally she can rest"), (25.6, 1, "nooo not again"),
             (29.4, 2, "with a NAIL HAMMER"), (33.0, 3, "she's unstoppable 💪"), (40.5, 7, "her own words 😭"), (48.2, 4, "still there at sunrise"),
             (51.0, 5, "8 more years!!"), (55.0, 6, "legend ❤️")],
    "ferry": [(1.2, 0, "with KIDS on it?!"), (4.0, 1, "nobody can get off 😨"), (9.0, 2, "under the water??"), (11.6, 3, "it's tipping!!"),
              (14.6, 4, "who is this guy"), (17.6, 5, "smart. high side"), (21.2, 6, "even their coats 😮"), (25.0, 7, "it's not enough"),
              (29.0, 0, "HIS OWN BODY 😳"), (33.0, 1, "into the ICE"), (37.5, 2, "a whole hour ❄️"), (43.2, 3, "EVERYONE LIVES 🎉"),
              (46.0, 4, "is he ok??"), (50.6, 5, "he asks about the babies 😭"), (56.0, 6, "what a man 🫡")],
    "ring": [(1.2, 0, "a RING did that??"), (4.4, 1, "1947 💍"), (9.2, 2, "oh no"), (12.0, 3, "her whole finger 😨"), (15.0, 4, "nobody checked the ring?!"),
             (18.0, 5, "16 years…"), (23.4, 6, "strange gold jewelry 👀"), (28.6, 7, "RADIOACTIVE ☢️"), (31.5, 0, "extra gold??"),
             (36.2, 1, "not the only one 😳"), (41.4, 2, "1 in 1,000 wow"), (45.5, 3, "gold seeds?"), (50.6, 4, "they MELTED them"),
             (54.6, 5, "that's so cruel"), (57.0, 6, "the irony 😭")],
    "elephant": [(1.0, 0, "53 elephants 🐘"), (2.8, 1, "an ARMY behind them"), (4.6, 2, "270 feet?!"), (7.4, 3, "Bandoola ❤️"), (12.6, 4, "no way out 😨"),
                 (16.4, 5, "stairs for elephants??"), (20.2, 6, "one foot per step"), (24.0, 7, "no pressure…"), (27.6, 0, "he's scared 🥺"),
                 (31.0, 1, "GO BANDOOLA"), (34.8, 2, "HE'S CLIMBING"), (41.5, 3, "almost standing up 😳"), (46.0, 4, "200 feet!!"),
                 (50.0, 5, "HE MADE IT 🎉"), (55.4, 6, "because one went first ❤️")],
    "croc": [(1.0, 0, "a CROCODILE?!"), (3.8, 1, "she's TWELVE 😳"), (6.8, 2, "like her brother 🥺"), (9.2, 3, "PULL!!"), (11.6, 4, "it let go!!"),
             (14.0, 5, "no no no"), (16.4, 6, "his leg 😱"), (21.6, 7, "death roll…"), (26.0, 0, "she went under too"), (28.6, 1, "STILL holding on 💪"),
             (31.6, 2, "mud!! pull!!"), (36.4, 3, "AGAIN?!"), (39.2, 4, "SHE RIPPED HIM OUT"), (47.8, 5, "she's DRIVING 😳"),
             (53.6, 6, "the hell I will 😂"), (56.6, 7, "both arms ❤️")],
    "dog": [(1.2, 0, "wait is this real??"), (3.8, 1, "buried ALIVE 😨"), (6.6, 2, "her paws 😭"), (9.4, 3, "GO TAMA GO"), (12.0, 4, "smallest of five 🥺"),
            (14.8, 5, "he took her anyway ❤️"), (16.6, 0, "GOOD GIRL"), (18.6, 1, "AGAIN?? no way"), (21.5, 6, "four men 😳"),
            (26.8, 2, "don't give up man"), (28.6, 3, "TAMA DOESN'T 😤"), (32.0, 5, "she did it again!!"), (36.0, 4, "she's going for the others"),
            (42.5, 6, "please be in time 🙏"), (45.8, 0, "ALL FOUR 🎉🎉"), (51.5, 1, "she has STATUES 🥹"), (56.6, 5, "best dog ever ❤️")],
    "nurse": [(1.0, 0, "she has a FEVER"), (2.8, 1, "toward the fire?!"), (4.6, 2, "full of kids 😨"), (7.4, 3, "they can't swim"), (9.4, 4, "over 1,000 😢"),
              (11.2, 5, "a baby!!"), (15.2, 6, "she keeps going"), (19.6, 7, "NO"), (24.8, 0, "she twists free 💪"), (27.0, 1, "they're up!!"),
              (30.0, 2, "she can barely stand"), (34.6, 3, "she's going BACK IN"), (41.0, 4, "caught her!!"), (47.0, 5, "don't sink 🙏"),
              (51.4, 6, "someone got them"), (54.8, 7, "NINE children ❤️"), (57.0, 0, "the patient became a nurse 🥹")],
}


def meta(S: dict) -> dict:
    return B.META[S["key"]]


def lum_of(x: torch.Tensor) -> torch.Tensor:
    return (x * torch.tensor([0.299, 0.587, 0.114], device=x.device)[None, :, None, None]).sum(1, keepdim=True)


def grad_bg(top: tuple, bot: tuple, glow: tuple | None = None, gpos: tuple = (0.5, 0.5), grad: float = 0.9) -> Image.Image:
    a = np.asarray(B.vgrad(W, H, top, bot), np.float32)
    if glow:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((x - gpos[0] * W) / (W * grad)) ** 2 + ((y - gpos[1] * H) / (H * grad * 0.7)) ** 2)
        k = np.clip(1 - d, 0, 1) ** 2
        a = a + (np.array(glow, np.float32)[None, None] - a) * k[..., None] * 0.55
    n = np.random.default_rng(5).normal(0, 1.6, (H, W, 1)).astype(np.float32)   # лёгкий шум против полос градиента
    return Image.fromarray(np.clip(a + n, 0, 255).astype(np.uint8), "RGB")


def ov(img: Image.Image, x: int, y: int, t0: float, t1: float, **kw) -> dict:
    return dict(img=img, x=int(x), y=int(y), t0=t0, t1=t1, **kw)


def cx(img: Image.Image, x_mid: int) -> int:
    return int(x_mid - img.width / 2)


# ═════════════════════════════ 01 podcast ═════════════════════════════
def look_podcast(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (800, 1422, 140, 64, 40)
    w, h, x0, y0, r = lay
    tl = TL(S)
    tl.src(0, S["dur"])
    nt = narr_track(slug, "f_story", [t for t, _ in NARR[slug]], S["dur"])
    env = envelope(nt["path"], tl.n)
    bg = grad_bg((30, 22, 62), (8, 7, 18), glow=(120, 60, 150), gpos=(0.5, 0.92), grad=0.8)
    # затемнение низа кадра под «волну» (в форме кадра, со скруглёнными углами)
    sc_h = 380
    a = np.linspace(0, 1, sc_h)[:, None] ** 1.5 * 0.9
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    m = np.asarray(m, np.float32)[h - sc_h:] / 255
    scr = np.zeros((sc_h, w, 4), np.uint8)
    scr[..., :3] = (14, 10, 30)
    scr[..., 3] = (a * m * 255).astype(np.uint8)
    ovs = [ov(Image.fromarray(scr, "RGBA"), x0, y0 + h - sc_h, 0, 1e9, fade=0, slide=0)]
    chip = B.pill("🎙 STORY TIME · NARRATED", 40, "glass", maxw=620)
    ovs.append(ov(chip, x0 + 22, y0 + h - 300, 0.2, 1e9, fade=0.3))
    title = B.pill(v["title"], 50, "amber", maxw=780)
    ovs.append(ov(title, cx(title, W // 2), 352, 0.25, 4.2, fade=0.25, slide=22))
    n = 36
    bx0, bx1, yc = x0 + 44, x0 + w - 44, y0 + h - 120
    bw = (bx1 - bx0) // n
    cols = [torch.tensor([255 + (255 - 255) * i / (n - 1), 118 + (200 - 118) * i / (n - 1), 96 + (72 - 96) * i / (n - 1)], device=DEV)[:, None, None]
            for i in range(n)]
    ph = np.random.default_rng(7).random(n) * 6.28

    def bars(cvj, fo, t, R, it):
        e = 0.55 * float(env[min(fo, len(env) - 1)]) + 0.45 * float(env[max(0, fo - 1)])
        for i in range(n):
            k = 0.22 + 0.78 * abs(math.sin(i * 0.55 + fo * 0.31 + ph[i]))
            hh = int(8 + e * 132 * k * (0.55 + 0.45 * math.sin(math.pi * (i + 0.5) / n)))
            xa = bx0 + i * bw
            cvj[:, yc - hh // 2: yc + hh // 2 + 1, xa:xa + int(bw * 0.6)] = cols[i]
        k = min(1.0, t / D_)                                   # полоса плеера под кадром
        cvj[:, 1512:1518, 150:930] = cvj[:, 1512:1518, 150:930] * 0.3 + 60
        xe = 150 + int(780 * k)
        cvj[:, 1512:1518, 150:xe] = cols[-1]
        cvj[:, 1505:1525, max(150, xe - 10):xe + 10] = 255.0

    D_ = tl.n / FPS
    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dyn=[bars],
                audio=dict(music="lofi_568164", mgain=0.55, narr=[(nt["path"], 0.0, 1.0)], sfx=[(0.2, "whoosh/" + _sfx("whoosh"), 0.35)]))


_SF: dict = {}


def _sfx(kind: str, i: int = 0) -> str:
    if kind not in _SF:
        _SF[kind] = sorted(p.name for p in (B.SFX / kind).iterdir() if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a"))
    return _SF[kind][i % len(_SF[kind])]


def sfx(kind: str, t: float, g: float = 0.6, i: int = 0) -> tuple:
    return (t, f"{kind}/{_sfx(kind, i)}", g)


# ═════════════════════════════ 02 newsreel ═════════════════════════════
def fx_film(up: torch.Tensor, fo: int, R, full: bool = False) -> torch.Tensor:
    nb, _, h, w = up.shape
    l = lum_of(up) / 255
    l = ((l - 0.5) * 1.22 + 0.5).clamp(0, 1)
    g = torch.Generator(device="cpu").manual_seed(fo * 7 + 3)
    fl = 1 + 0.05 * torch.sin(torch.arange(fo, fo + nb, dtype=torch.float32) * 2.3) + (torch.rand(nb, generator=g) - 0.5) * 0.07
    l = l * fl.to(DEV)[:, None, None, None]
    key = ("vig", h, w)
    if key not in R.cache:
        y, x = torch.meshgrid(torch.linspace(-1, 1, h, device=DEV), torch.linspace(-1, 1, w, device=DEV), indexing="ij")
        R.cache[key] = (1 - 0.42 * ((x ** 2 + y ** 2) / 2) ** 1.6).clamp(0, 1)[None, None]
    l = l * R.cache[key]
    gr = torch.randn(nb, 1, h // 2, w // 2, device=DEV) * 0.032
    l = l + F.interpolate(gr, size=(h, w), mode="bilinear", align_corners=False)
    for j in range(nb):                                    # царапины и пыль
        r = torch.rand(6, generator=g)
        if r[0] < 0.55:
            xs = int(r[1] * (w - 4))
            l[j, :, :, xs:xs + 2] += 0.22 if r[2] < 0.6 else -0.25
        if r[3] < 0.35:
            xs, ys = int(r[4] * (w - 12)), int(r[5] * (h - 12))
            l[j, :, ys:ys + 9, xs:xs + 7] -= 0.4
    l = l.clamp(0, 1)
    out = l * torch.tensor([255.0, 236.0, 198.0], device=DEV)[None, :, None, None]
    sh = int(round(1.6 * math.sin(fo * 0.9)))              # дрожание кадра в окне
    return torch.roll(out, sh, 2) if sh else out


def look_newsreel(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (760, 1352, 100, 250, 20)
    w, h, x0, y0, r = lay
    tl = TL(S)

    gx, gy = x0 + w // 2, y0 + h // 2                       # центр кадрового окна

    def film_bg() -> Image.Image:
        im = Image.new("RGB", (W, H), (9, 8, 7))
        dd = ImageDraw.Draw(im)
        dd.rectangle((x0 - 62, 0, x0 + w + 132, H), fill=(22, 20, 17))     # плёнка
        for yy in range(40, H, 150):                       # перфорация
            dd.rounded_rectangle((x0 + w + 44, yy, x0 + w + 96, yy + 78), 10, fill=(196, 186, 160))
            dd.rounded_rectangle((x0 - 48, yy + 20, x0 - 18, yy + 60), 6, fill=(120, 112, 96))
        head = ptext("THE HISTORY REEL", F_PLAY_I, 42, fill=CREAM, wght=600, maxw=700)
        im.paste(head, (cx(head, gx), 196), head)
        foot = ptext(f"{PLACE[slug]}  ·  A TRUE STORY", F_PLAY, 30, fill=(170, 158, 130), wght=500, maxw=700)
        im.paste(foot, (cx(foot, gx), y0 + h + 22), foot)
        return im

    bg = film_bg()

    def card_base() -> Image.Image:
        im = bg.copy()
        gate = vignette(noise_tex(w, h, (30, 27, 22), amp=3, blur=1.2, seed=11), 0.5, 1.6)
        m_ = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m_).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
        im.paste(gate, (x0, y0), m_)
        return im

    for n_ in ("3", "2"):                                  # ракорд: обратный отсчёт
        c = card_base()
        d = ImageDraw.Draw(c)
        d.ellipse((gx - 290, gy - 290, gx + 290, gy + 290), outline=(200, 186, 150), width=6)
        d.ellipse((gx - 240, gy - 240, gx + 240, gy + 240), outline=(200, 186, 150), width=3)
        d.line((x0 + 30, gy, x0 + w - 30, gy), fill=(200, 186, 150), width=3)
        d.line((gx, gy - 400, gx, gy + 400), fill=(200, 186, 150), width=3)
        t_ = ptext(n_, F_PLAY, 340, fill=(226, 212, 176), wght=800, maxw=600)
        c.paste(t_, (cx(t_, gx), gy - t_.height // 2 - 10), t_)
        tl.card(c, 0.4, tag=f"lead{n_}")
    c = card_base()                                        # титр немого кино
    d = ImageDraw.Draw(c)
    bx0_, bx1_, by0_, by1_ = x0 + 40, x0 + w - 40, gy - 430, gy + 430
    d.rectangle((bx0_, by0_, bx1_, by1_), outline=CREAM, width=5)
    d.rectangle((bx0_ + 18, by0_ + 18, bx1_ - 18, by1_ - 18), outline=CREAM, width=2)
    for px_, py_ in ((bx0_, by0_), (bx1_, by0_), (bx0_, by1_), (bx1_, by1_)):
        d.regular_polygon((px_, py_, 16), 4, rotation=45, fill=CREAM)
    t1 = ptext("", F_PLAY, 84, fill=CREAM, wght=800, align="center", lines=B.T2[slug])
    if t1.width > 600:
        t1 = t1.resize((600, int(t1.height * 600 / t1.width)), Image.LANCZOS)
    t0 = ptext("— A TRUE STORY —", F_PLAY_I, 44, fill=CREAM, wght=500, maxw=600)
    c.paste(t0, (cx(t0, gx), gy - 250), t0)
    d.line((gx - 140, gy - 150, gx + 140, gy - 150), fill=CREAM, width=3)
    c.paste(t1, (cx(t1, gx), gy - 110), t1)
    d.line((gx - 140, gy - 90 + t1.height, gx + 140, gy - 90 + t1.height), fill=CREAM, width=3)
    t2 = ptext(PLACE[slug], F_PLAY, 46, fill=CREAM, wght=600, maxw=600)
    c.paste(t2, (cx(t2, gx), gy - 60 + t1.height), t2)
    tl.card(c, 1.7, tag="title")
    tl.src(0, S["dur"])
    t_main = tl.items[-1]["f0"] / FPS
    c = card_base()
    t3 = ptext("THE END", F_PLAY, 130, fill=CREAM, wght=800, maxw=680)
    c.paste(t3, (cx(t3, gx), gy - 110), t3)
    t4 = ptext("a true story", F_PLAY_I, 50, fill=CREAM, wght=500, maxw=600)
    c.paste(t4, (cx(t4, gx), gy + 60), t4)
    tl.card(c, 1.3, tag="end")
    nt = narr_track(slug, "m_brit", [t for t, _ in NARR[slug]], S["dur"])
    def post(cv, fo, R, it):
        if it["kind"] == "card":                                 # плёночный эффект — только в кадровом окне
            cv[:, :, y0:y0 + h, x0:x0 + w] = fx_film(cv[:, :, y0:y0 + h, x0:x0 + w], fo, R) * R.mask(w, h, r) + \
                cv[:, :, y0:y0 + h, x0:x0 + w] * (1 - R.mask(w, h, r))
        return cv

    return dict(tl=tl, bg=bg, lay=lay, ov=[], vfx=fx_film, post=post, dark_cards=True,
                audio=dict(music="piano_508963", mgain=0.5, narr=[(nt["path"], t_main, 1.0)],
                           sfx=[sfx("click", 0.02, 0.7), sfx("click", 0.42, 0.7), sfx("boom", 0.8, 0.45)]))


# ═════════════════════════════ 03 newspaper ═════════════════════════════
def look_newspaper(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (560, 996, 140, 506, 0)
    w, h, x0, y0, r = lay
    tl = TL(S)
    tl.src(0, S["dur"])
    paper = np.asarray(noise_tex(W, H, (226, 217, 196), amp=7, blur=0.9, seed=21, fibre=3), np.float32)
    blot = np.asarray(Image.fromarray((np.random.default_rng(4).random((24, 14)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32)
    paper = np.clip(paper - (blot[..., None] - 128) * 0.06, 0, 255)
    bg = vignette(Image.fromarray(paper.astype(np.uint8), "RGB"), 0.22, 2.0)
    d = ImageDraw.Draw(bg)
    ink = (30, 27, 24)
    d.line((140, 204, 940, 204), fill=ink, width=5)
    d.line((140, 214, 940, 214), fill=ink, width=2)
    mast = ptext("THE DAILY RECORD", F_PLAY, 76, fill=ink, wght=900, maxw=820)
    bg.paste(mast, (cx(mast, 540), 216), mast)
    d.line((140, 312, 940, 312), fill=ink, width=2)
    dl = ptext(f"TRUE STORIES   ·   {PLACE[slug]}   ·   SPECIAL EDITION", F_NEWS, 24, fill=ink, wght=600, maxw=820)
    bg.paste(dl, (cx(dl, 540), 314), dl)
    d.line((140, 348, 940, 348), fill=ink, width=2)
    d.rectangle((x0 - 4, y0 - 4, x0 + w + 3, y0 + h + 3), outline=ink, width=4)
    d.line((x0 + w + 14, y0, x0 + w + 14, y0 + h), fill=(120, 112, 100), width=1)
    d.line((140, 1560, 940, 1560), fill=ink, width=4)
    more = ptext("MORE TRUE STORIES INSIDE", F_PLAY, 34, fill=ink, wght=800, maxw=800)
    bg.paste(more, (140, 1570), more)
    rng = np.random.default_rng(sum(map(ord, slug)))
    for c_ in range(3):                                     # «набор» внизу полосы — серые строки
        for yy in range(1632, 1900, 22):
            ln = 250 * (0.72 + 0.28 * rng.random()) if (yy - 1632) % 132 != 110 else 120
            d.line((140 + c_ * 275, yy, 140 + c_ * 275 + ln, yy), fill=(150, 142, 128), width=6)
    cap = ptext(f"{meta(S)['doc'][0]}. {meta(S)['doc'][1]}.", F_NEWS, 26, fill=(60, 54, 48), wght=500, maxw=560)
    bg.paste(cap, (x0, y0 + h + 10), cap)
    hl = ptext("", F_PLAY, 58, fill=ink, wght=900, align="center", lines=HEAD[slug], lh=1.02)
    hl = hl.crop(hl.getbbox())
    k_ = min(1.0, 800 / hl.width, 128 / hl.height)
    if k_ < 1:
        hl = hl.resize((int(hl.width * k_), int(hl.height * k_)), Image.LANCZOS)
    ovs = [ov(hl, cx(hl, 540), 356 + (128 - hl.height) // 2, 0.0, 1e9, fade=0.35, slide=26)]
    ex = stamp("EXTRA!", 70, (176, 28, 28), deg=-10, seed=5)
    ovs.append(ov(ex, x0 + w - ex.width - 6, y0 + 12, 0.5, 3.6, fade=0.12, slide=0, pop=True))
    # статья справа: набирается по ходу истории, окно прокручивается
    cw_, colx, win_y0, win_y1 = 206, x0 + w + 28, y0 + 2, y0 + h
    f = vfont(F_NEWS, 27 * 2, 500)
    lines, sent_rows = [], []
    for t_, txt in NARR[slug]:
        ls = wrap(art(txt), f, cw_ * 2)
        sent_rows.append((t_, len(lines), len(lines) + len(ls)))
        lines += ls + [""]
    lhp = 34
    col_img = ptext("", F_NEWS, 27, fill=ink, wght=500, lines=lines, lh=1.0)
    asc, desc = vfont(F_NEWS, 26, 500).getmetrics()
    scale_lh = col_img.height / max(1, len(lines))
    col_t = B.to_t(col_img)
    mark = torch.tensor([250.0, 214.0, 90.0], device=DEV)[:, None, None]
    win_h = win_y1 - win_y0

    def article(cvj, fo, t, R, it):
        cur = max([i for i, (ts, _, _) in enumerate(sent_rows) if ts <= t + 0.05] or [0])
        ts, r0, r1 = sent_rows[cur]
        k = min(1.0, (t - ts) / 0.35)
        y_cur_end = r1 * scale_lh
        prev_end = sent_rows[cur - 1][2] * scale_lh if cur else 0
        shown = prev_end + (y_cur_end - prev_end) * k           # сколько колонки уже «набрано»
        off = max(0.0, shown - (win_h - 30))
        ya, yb = int(off), int(min(shown, off + win_h))
        if yb <= ya:
            return
        my0, my1 = int(r0 * scale_lh - off) + win_y0 + 4, int(min(shown, y_cur_end - scale_lh * 0.2) - off) + win_y0 + 4
        if my1 > my0:                                           # маркер на текущем предложении
            reg = cvj[:, max(win_y0, my0):my1, colx - 4:colx + cw_ + 8]
            reg.mul_(0.35).add_(mark * 0.65)
        B.over(cvj, col_t[:, ya:yb], colx, win_y0, 1.0)

    def fx_print(up, fo, R):
        l = lum_of(up)
        l = ((l / 255 - 0.5) * 1.12 + 0.52).clamp(0, 1) * 255
        return l * torch.tensor([0.97, 0.95, 0.90], device=DEV)[None, :, None, None] + torch.tensor([8.0, 7.0, 5.0], device=DEV)[None, :, None, None]

    sf = [sfx("click", ts + 0.02, 0.4, i) for i, (ts, _, _) in enumerate(sent_rows)]
    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dyn=[article], vfx=fx_print,
                audio=dict(music="hiphop90s_617537", mgain=0.9, sfx=[sfx("pop", 0.5, 0.6)] + sf))


# ═════════════════════════════ 04 comic ═════════════════════════════
def fx_comic(up: torch.Tensor, fo: int, R) -> torch.Tensor:
    x = up / 255
    sm = F.avg_pool2d(x, 3, 1, 1)
    q = torch.round(sm * 9) / 9 * 0.7 + sm * 0.3            # ступени цвета, но без грубых полос на градиентах
    l = q.mean(1, keepdim=True)
    q = (l + (q - l) * 1.35).clamp(0, 1)
    g = lum_of(sm)
    kx = torch.tensor([[-1.0, 0, 1], [-2, 0, 2], [-1, 0, 1]], device=DEV)[None, None]
    e = torch.sqrt(F.conv2d(g, kx, padding=1) ** 2 + F.conv2d(g, kx.transpose(2, 3), padding=1) ** 2)
    e = ((e - 0.38) / 0.3).clamp(0, 1)
    h, w = x.shape[2:]
    key = ("dots", h, w)
    if key not in R.cache:
        yy, xx = torch.meshgrid(torch.arange(h, device=DEV), torch.arange(w, device=DEV), indexing="ij")
        R.cache[key] = (((xx + yy) % 8 < 4) & ((xx - yy) % 8 < 4)).float()[None, None]
    dark = ((0.36 - lum_of(q)) / 0.2).clamp(0, 1) * R.cache[key] * 0.25
    return ((q * (1 - dark)) * (1 - e * 0.8)).clamp(0, 1) * 255


def burst(wd: int, col: tuple, n: int = 14, seed: int = 2, inner: float = 0.72) -> Image.Image:
    SS = 2
    im = Image.new("RGBA", (wd * SS, wd * SS), (0, 0, 0, 0))
    rng = np.random.default_rng(seed)
    pts = []
    for i in range(n * 2):
        a = math.pi * i / n
        rr = (wd * SS / 2 - 6) * (1.0 if i % 2 == 0 else inner * (0.9 + 0.2 * rng.random()))
        pts.append((wd * SS / 2 + rr * math.cos(a), wd * SS / 2 + rr * math.sin(a)))
    d = ImageDraw.Draw(im)
    d.polygon(pts, fill=col + (255,), outline=(10, 10, 10, 255))
    d.line(pts + [pts[0]], fill=(10, 10, 10, 255), width=7 * SS, joint="curve")
    return im.resize((wd, wd), Image.LANCZOS)


def comic_word(text: str, px: int, fill: tuple, deg: float) -> Image.Image:
    SS = 2
    f = vfont(F_LILITA, px * SS)
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    pad = 30 * SS
    im = Image.new("RGBA", (int(tw) + 2 * pad, asc + desc + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((pad + 7 * SS, pad + 7 * SS), text, font=f, fill=(10, 10, 10, 255), stroke_width=7 * SS, stroke_fill=(10, 10, 10, 255))
    d.text((pad, pad), text, font=f, fill=fill + (255,), stroke_width=7 * SS, stroke_fill=(10, 10, 10, 255))
    return rot_img(im.resize((im.width // SS, im.height // SS), Image.LANCZOS), deg)


def look_comic(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (660, 1174, 210, 215, 0)
    w, h, x0, y0, r = lay
    tl = TL(S)
    tl.src(0, S["dur"])
    # фон: поп-арт — жёлтый с точками и красными лучами
    a = np.zeros((H, W, 3), np.float32)
    a[:] = (255, 204, 36)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ang = np.arctan2(yy - 330, xx - 240)
    rays = (np.floor((ang + math.pi) / (math.pi / 14)) % 2 == 0)
    a[rays] = (250, 186, 20)
    rad = np.clip(yy / H, 0, 1) * 13
    dots = ((xx % 34 - 17) ** 2 + ((yy + (np.floor(xx / 34) % 2) * 17) % 34 - 17) ** 2) < rad ** 2
    a[dots] = (238, 96, 40)
    bg = Image.fromarray(a.astype(np.uint8), "RGB").filter(ImageFilter.GaussianBlur(0.6))
    d = ImageDraw.Draw(bg)
    g = 14
    d.rectangle((x0 - g - 8 + 16, y0 - g - 8 + 16, x0 + w + g + 8 + 16, y0 + h + g + 8 + 16), fill=(10, 10, 10))      # «тень»-блок
    d.rectangle((x0 - g - 8, y0 - g - 8, x0 + w + g + 8, y0 + h + g + 8), fill=(10, 10, 10))
    d.rectangle((x0 - g, y0 - g, x0 + w + g, y0 + h + g), fill=(252, 250, 242))
    # мини-панели внизу: стоп-кадры глав
    mw, mh, my = 236, 200, y0 + h + g + 30
    mxs = [150, 422, 694]
    ch = [c[0] for c in v["ch"]] + [S["dur"]]
    ovs = []
    for i, mx in enumerate(mxs):
        d.rectangle((mx - 6 + 8, my - 6 + 8, mx + mw + 6 + 8, my + mh + 6 + 8), fill=(10, 10, 10))
        d.rectangle((mx - 6, my - 6, mx + mw + 6, my + mh + 6), fill=(10, 10, 10))
        d.rectangle((mx, my, mx + mw, my + mh), fill=(252, 250, 242))
        q = ptext("?", F_LILITA, 96, fill=(232, 220, 190), maxw=200)
        bg.paste(q, (cx(q, mx + mw // 2), my + mh // 2 - q.height // 2), q)
        t_fr = B.snap(S, min(S["dur"] - 0.6, (ch[i] + ch[i + 1]) / 2 + 1.0))
        fi = min(S["n"] - 1, int(t_fr * S["fps"]) + 3)
        src = torch.from_numpy(S["fr"][fi:fi + 1, 100:100 + 508, 60:660]).to(DEV).permute(0, 3, 1, 2).float()
        up = F.interpolate(src, size=(mh, mw), mode="bicubic", align_corners=False).clamp_(0, 255)

        class _R:
            cache: dict = {}
        mini = fx_comic(up, 0, _R)[0].permute(1, 2, 0).round().byte().cpu().numpy()
        t_app = min(S["dur"] - 1.5, ch[i + 1] - 0.4) if i < 2 else S["dur"] - 4.5
        ovs.append(ov(Image.fromarray(mini, "RGB"), mx, my, t_app, 1e9, fade=0.1, slide=0, pop=True))
        num = icon_circle(46, (226, 40, 40), str(i + 1), F_LILITA)
        ovs.append(ov(num, mx - 18, my - 18, t_app, 1e9, fade=0.1, slide=0, pop=True))
    bu = burst(250, (226, 40, 40), 14, seed=3)
    tt = comic_word("TRUE", 66, (255, 236, 60), 0)
    t2 = comic_word("STORY!", 66, (255, 255, 255), 0)
    b2 = Image.new("RGBA", (300, 290), (0, 0, 0, 0))
    b2.alpha_composite(bu, (25, 20))
    b2.alpha_composite(tt, (cx(tt, 150), 62))
    b2.alpha_composite(t2, (cx(t2, 150), 128))
    b2 = rot_img(b2, 9)
    ovs.append(ov(b2, 96, 168, 0.15, 1e9, fade=0.1, slide=0, pop=True))
    words = COMIC[slug]
    cols = [(255, 236, 60), (255, 255, 255), (120, 220, 255), (255, 150, 60)]
    sf = []
    for i, (t_, wd) in enumerate(words):
        im = comic_word(wd, 92 if len(wd) <= 8 else 74, cols[i % 4], [-8, 6, -5, 9][i % 4])
        px_ = [x0 + 30, x0 + w - im.width - 20][i % 2]
        ovs.append(ov(im, max(140, min(940 - im.width, px_)), y0 + 250 + (i % 3) * 46, t_, t_ + 1.5, fade=0.12, slide=0, pop=True))
        sf.append(sfx("pop", t_, 0.7, i))
    for i in range(3):
        sf.append(sfx("whoosh", (min(S["dur"] - 1.5, ch[i + 1] - 0.4) if i < 2 else S["dur"] - 4.5) - 0.05, 0.5, i))
    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, vfx=fx_comic, frame=dict(b=8, col=(10, 10, 10), deg=0.0),
                audio=dict(music="funk_614901", mgain=0.9, sfx=[sfx("boom", 0.15, 0.5)] + sf))


# ═════════════════════════════ 05 quiz ═════════════════════════════
def qbutton(letter: str, text: str, state: str, wd: int = 690, ht: int = 112) -> Image.Image:
    SS = 2
    top, bot, edge = {"idle": ((96, 60, 190), (52, 28, 120), (190, 160, 255)), "ok": ((60, 200, 110), (22, 130, 66), (190, 255, 210)),
                      "no": ((60, 50, 90), (36, 30, 58), (110, 100, 140))}[state]
    body = B.vgrad(wd * SS, ht * SS, top, bot).convert("RGBA")
    m = Image.new("L", (wd * SS, ht * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, wd * SS - 1, ht * SS - 1), ht * SS // 2, fill=255)
    body.putalpha(m)
    d = ImageDraw.Draw(body)
    d.rounded_rectangle((3, 3, wd * SS - 4, ht * SS - 4), ht * SS // 2, outline=edge + (255,), width=3 * SS)
    hl = Image.new("RGBA", body.size, (0, 0, 0, 0))
    ImageDraw.Draw(hl).rounded_rectangle((10 * SS, 6 * SS, wd * SS - 10 * SS, ht * SS // 2), ht * SS // 3, fill=(255, 255, 255, 34))
    body = Image.alpha_composite(body, hl)
    d = ImageDraw.Draw(body)
    cd = ht * SS - 28 * SS
    d.ellipse((14 * SS, 14 * SS, 14 * SS + cd, 14 * SS + cd), fill=(255, 196, 50, 255) if state != "no" else (120, 112, 140, 255))
    f = vfont(F_BEBAS, 62 * SS)
    lw = f.getlength(letter)
    asc, desc = f.getmetrics()
    d.text((14 * SS + (cd - lw) / 2, 14 * SS + (cd - asc - desc) / 2 + 4 * SS), letter, font=f, fill=(30, 20, 60, 255))
    px = 56
    while True:
        f2 = vfont(F_BEBAS, px * SS)
        if f2.getlength(text) <= (wd - 150) * SS or px <= 34:
            break
        px -= 2
    a2, d2 = f2.getmetrics()
    d.text((14 * SS + cd + 24 * SS, (ht * SS - a2 - d2) / 2 + 4 * SS), text, font=f2, fill=(255, 255, 255, 255) if state != "no" else (170, 164, 190, 255))
    P = 20 * SS
    can = Image.new("RGBA", (wd * SS + 2 * P, ht * SS + 2 * P), (0, 0, 0, 0))
    sm = Image.new("L", can.size, 0)
    sm.paste(m, (P, P + 8 * SS))
    sh = Image.new("RGBA", can.size, (0, 0, 0, 0))
    sh.putalpha(sm.filter(ImageFilter.GaussianBlur(10 * SS)).point(lambda v_: int(v_ * 0.6)))
    can.alpha_composite(sh)
    can.alpha_composite(body, (P, P))
    return can.resize((can.width // SS, can.height // SS), Image.LANCZOS)


def look_quiz(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    Q = QUIZ[slug]
    lay = (720, 1280, 220, 300, 30)
    w, h, x0, y0, r = lay
    tq = B.snap(S, Q["t"])
    tl = TL(S)
    tl.src(0, tq)
    HOLD = 6.4
    tl.freeze(tq - 1.0 / S["fps"], HOLD, dim=0.3)
    fz0 = tl.items[-1]["f0"]

    def fx_blur(up, fo, R):
        hh, ww = up.shape[2:]
        bl = F.interpolate(F.avg_pool2d(up, 24, 24), size=(hh, ww), mode="bilinear", align_corners=False)
        bl = F.avg_pool2d(bl, 9, 1, 4)
        k = torch.tensor([min(1.0, (fo - fz0 + j + 1) / 8) for j in range(up.shape[0])], device=DEV)[:, None, None, None]
        return up * (1 - k) + bl * k

    tl.items[-1]["fx"] = fx_blur
    tl.src(tq, S["dur"], flash=True)
    T0 = tq                                                  # начало паузы в ролике
    # фон: сцена викторины — лучи + рамка из лампочек
    a = np.asarray(grad_bg((70, 30, 150), (14, 8, 44), glow=(150, 70, 220), gpos=(0.5, 0.25), grad=0.9), np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ang = np.arctan2(yy + 200, xx - 540)
    rays = (np.floor(ang / (math.pi / 22)) % 2 == 0)
    a[rays] = a[rays] * 1.12 + 6
    bg = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle((x0 - 26, y0 - 26, x0 + w + 26, y0 + h + 26), r + 22, fill=(30, 16, 70), outline=(255, 200, 70), width=4)
    lamps = [Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0)) for _ in range(2)]
    pts = []
    for xx_ in range(0, w + 1, 60):
        pts += [(xx_ + 40 - 0, 27), (xx_ + 40, h + 53)]
    for yy_ in range(64, h - 20, 61):
        pts += [(27, yy_ + 40), (w + 53, yy_ + 40)]
    for i, (px_, py_) in enumerate(pts):
        for k_ in range(2):
            on = (i + k_) % 2 == 0
            ImageDraw.Draw(lamps[k_]).ellipse((px_ - 8, py_ - 8, px_ + 8, py_ + 8), fill=(255, 236, 150, 255) if on else (120, 86, 40, 255))
    ovs = []
    for k_ in range(2):
        glow = lamps[k_].filter(ImageFilter.GaussianBlur(5))
        lamps[k_] = Image.alpha_composite(glow, lamps[k_])
    lamp_t = [B.to_t(x) for x in lamps]

    def chase(cvj, fo, t, R, it):
        B.over(cvj, lamp_t[(fo // 9) % 2], x0 - 40, y0 - 40, 1.0)

    head = B.pill("QUIZ · CAN YOU GUESS WHAT HAPPENS?", 44, "amber", maxw=760)
    ovs.append(ov(head, cx(head, 540), 204, 0.2, T0 - 0.2, fade=0.25))
    qimg = B.text_img(Q["q"], F_BEBAS, 84, [WHITE, AMBER], stroke=4, shadow=0.7, maxw=700)
    ovs.append(ov(qimg, cx(qimg, x0 + w // 2), y0 + 250, T0 + 0.15, T0 + HOLD, fade=0.2, slide=30))
    sf = [sfx("boom", T0, 0.7), sfx("riser", T0 + 3.4, 0.5)]
    by = [y0 + 520, y0 + 660, y0 + 800]
    for i, o in enumerate(Q["opts"]):
        b_idle = qbutton("ABC"[i], o, "idle")
        b_fin = qbutton("ABC"[i], o, "ok" if i == Q["ok"] else "no")
        bx = cx(b_idle, x0 + w // 2)
        ta = T0 + 0.7 + i * 0.45
        ovs.append(ov(b_idle, bx, by[i], ta, T0 + 5.0, fade=0.12, slide=0, pop=True))
        ovs.append(ov(b_fin, bx, by[i], T0 + 5.0, T0 + HOLD, fade=0.01, slide=0, pop=(i == Q["ok"])))
        sf.append(sfx("pop", ta, 0.6, i))
    for s_ in range(3):                                      # отсчёт 3-2-1
        num = B.text_img([str(3 - s_)], F_BEBAS, 150, [AMBER], stroke=5, shadow=0.8)
        ta = T0 + 2.0 + s_
        ovs.append(ov(num, cx(num, x0 + w // 2), y0 + 60, ta, ta + 1.0, fade=0.1, slide=0, pop=True))
        sf.append(sfx("marker", ta, 0.7, s_))
    sf.append(sfx("click", T0 + 5.0, 0.9))
    sf.append(sfx("whoosh", T0 + HOLD - 0.1, 0.5))
    okc = B.pill(f"✔ {'ABC'[Q['ok']]} · {Q['opts'][Q['ok']]}", 46, "amber", maxw=700)
    ovs.append(ov(okc, cx(okc, 540), 204, T0 + HOLD + 0.1, T0 + HOLD + 4.5, fade=0.25))
    endq = B.pill("DID YOU GET IT RIGHT? 👇", 46, "glass", maxw=700)
    ovs.append(ov(endq, cx(endq, 540), 204, tl.n / FPS - 4.0, 1e9, fade=0.25))
    bar_col = torch.tensor([255.0, 196.0, 50.0], device=DEV)[:, None, None]

    def timer(cvj, fo, t, R, it):
        if T0 + 0.7 <= t < T0 + 5.0:
            k = 1 - (t - T0 - 0.7) / 4.3
            ww = int((w - 120) * k)
            cvj[:, y0 + 470:y0 + 482, x0 + 60:x0 + 60 + (w - 120)] *= 0.35
            if ww > 0:
                cvj[:, y0 + 470:y0 + 482, x0 + 60:x0 + 60 + ww] = bar_col

    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dyn=[chase, timer],
                audio=dict(music="house_538759", mgain=0.9, sfx=[sfx("whoosh", 0.2, 0.4)] + sf))


# ═════════════════════════════ 06 vhs ═════════════════════════════
def fx_vhs(up: torch.Tensor, fo: int, R, hard: float = 0.0) -> torch.Tensor:
    nb, _, h, w = up.shape
    x = torch.cat([torch.roll(up[:, 0:1], 4, 3), up[:, 1:2], torch.roll(up[:, 2:3], -4, 3)], 1)
    x = F.avg_pool2d(x, (1, 5), 1, (0, 2))
    l = lum_of(x)
    x = (l + (x - l) * 1.25) * 0.9 + 16
    key = ("scan", h, w)
    if key not in R.cache:
        R.cache[key] = (1 - 0.16 * (torch.arange(h, device=DEV) % 3 == 0).float())[None, None, :, None]
    x = x * R.cache[key]
    x = x + torch.randn(nb, 1, h, 1, device=DEV) * 4 + torch.randn(nb, 1, h // 2, w // 2, device=DEV).repeat_interleave(2, 2).repeat_interleave(2, 3)[:, :, :h, :w] * 5
    g = torch.Generator(device="cpu").manual_seed(fo * 13 + 1)
    for j in range(nb):
        f = fo + j
        nbands = 1 + int(hard * 4)
        for b_ in range(nbands):
            yb = int((f * (7 + 5 * b_) + b_ * 400) % (h + 60)) - 30 if not hard else int(torch.rand(1, generator=g).item() * h)
            ya, yz = max(0, yb), min(h, yb + (22 if not hard else 60))
            if yz > ya:
                sh = int((torch.rand(1, generator=g).item() - 0.5) * (30 if not hard else 160))
                x[j, :, ya:yz] = torch.roll(x[j, :, ya:yz], sh, 2) * 0.9 + 30 * torch.rand(1, 1, w, generator=g).to(DEV)
        x[j, :, h - 14:] = torch.roll(x[j, :, h - 14:], int((torch.rand(1, generator=g).item() - 0.5) * 60), 2) + 20
    return x.clamp(0, 255)


def look_vhs(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (900, 1600, 90, 160, 54)
    w, h, x0, y0, r = lay
    fps = S["fps"]
    tl = TL(S)
    t_end0 = B.snap(S, S["dur"] - 4.2, "a")
    tl.src(t_end0, S["dur"] - 0.05, main=False)                 # финал — как будто кассета стояла на конце
    T_REW = tl.n / FPS
    nrew = int(1.5 * FPS)
    idx = np.linspace(int((S["dur"] - 0.1) * fps), 0, nrew).astype(int)
    tl.raw(idx, tag="rew", fx=lambda up, fo, R: fx_vhs(up, fo, R, hard=1.0))
    T_PLAY = tl.n / FPS
    tl.src(0, S["dur"], flash=False)
    bg = grad_bg((30, 30, 34), (10, 10, 12))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle((x0 - 26, y0 - 26, x0 + w + 26, y0 + h + 26), r + 20, fill=(6, 6, 7), outline=(58, 58, 64), width=5)
    osd = lambda s, px=58: ptext(s, F_MONO, px, fill=(245, 245, 245), wght=800, maxw=800, shadow=0.9)     # noqa: E731
    ovs = [ov(osd("PLAY ►"), 150, 214, 0.0, T_REW, fade=0.02, slide=0),
           ov(osd("◄◄ REW"), 150, 214, T_REW, T_PLAY, fade=0.02, slide=0),
           ov(osd("PLAY ►"), 150, 214, T_PLAY, T_PLAY + 3.0, fade=0.02, slide=0),
           ov(osd("SP", 44), 850, 220, 0.0, 1e9, fade=0.02, slide=0),
           ov(osd("THE END OF THE TAPE…", 46), 150, 290, 0.3, T_REW, fade=0.1, slide=0),
           ov(osd("LET'S REWIND", 46), 150, 290, T_REW, T_PLAY, fade=0.02, slide=0),
           ov(osd(PLACE[slug], 40), 150, 1470, T_PLAY, 1e9, fade=0.02, slide=0)]
    glyph = {c: B.to_t(osd(c, 46)) for c in "0123456789:"}
    gw = 30

    def counter(cvj, fo, t, R, it):
        loc = fo - it["f0"]
        ts = it["idx"][min(loc, len(it["idx"]) - 1)] / fps
        s = f"0:{int(ts) // 60:02d}:{int(ts) % 60:02d}"
        for i, c in enumerate(s):
            B.over(cvj, glyph[c], 690 + i * gw, 1466, 1.0)

    def post(cv, fo, R, it):
        for j in range(cv.shape[0]):                             # «снег» на переключениях режима
            t = (fo + j) / FPS
            for tb in (T_REW, T_PLAY):
                if 0 <= t - tb < 0.2:
                    cv[j, :, y0:y0 + h, x0:x0 + w] = cv[j, :, y0:y0 + h, x0:x0 + w] * 0.25 + torch.rand(1, h // 4, w // 4, device=DEV).repeat_interleave(4, 1).repeat_interleave(4, 2)[:, :h, :w] * 190
        return cv

    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dyn=[counter], vfx=lambda up, fo, R: fx_vhs(up, fo, R), post=post,
                audio=dict(music="lofi_573883", mgain=0.9,
                           sfx=[sfx("click", 0.02, 0.8), sfx("riser", max(0, T_REW - 0.2), 0.7), sfx("whoosh", T_REW, 0.8), sfx("click", T_PLAY, 0.9)]))


# ═════════════════════════════ 07 casefile ═════════════════════════════
def look_casefile(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (640, 1138, 230, 398, 0)
    w, h, x0, y0, r = lay
    deg = 1.6
    tl = TL(S)
    tl.src(0, S["dur"])
    tl.freeze(S["dur"] - 0.1, 1.3, dim=0.8)
    nt = narr_track(slug, "m_doc", [t for t, _ in NARR[slug]], S["dur"])
    desk = vignette(noise_tex(W, H, (44, 30, 22), amp=6, blur=1.4, seed=31, fibre=9), 0.5, 1.8)
    folder = noise_tex(980, 1760, (198, 164, 112), amp=6, blur=0.8, seed=32, fibre=2.5)
    m = Image.new("L", (980, 1760), 0)
    dm = ImageDraw.Draw(m)
    dm.rounded_rectangle((0, 46, 979, 1759), 18, fill=255)
    dm.rounded_rectangle((560, 0, 930, 100), 22, fill=255)               # ярлык папки
    drop_shadow(desk, (50, 150, 1030, 1900), r=18, blur=24, alpha=0.6)
    desk.paste(folder, (50, 110), m)
    bg = desk
    d = ImageDraw.Draw(bg)
    ink = (52, 36, 24)
    d.line((140, 340, 940, 340), fill=(150, 118, 76), width=3)
    tab = ptext("CONFIDENTIAL", F_TYPE, 28, fill=(120, 40, 30), maxw=340)
    bg.paste(tab, (cx(tab, 795), 122), tab)
    drop_shadow(bg, (x0 - 16, y0 - 16, x0 + w + 16, y0 + h + 16), r=4, blur=18, alpha=0.5, deg=-deg)
    num = sum(ord(c) for c in slug) % 900 + 100
    typed = [(0.15, f"CASE FILE No. {num}", 46, 204), (0.95, f"SUBJECT: {SUBJ[slug]}", 33, 258), (1.7, f"PLACE: {PLACE[slug]}", 33, 296)]
    ovs, sf = [], []
    for t_, s_, px_, y_ in typed:
        im = ptext(s_, F_TYPE, px_, fill=ink, maxw=780)
        ovs.append(ov(im, 140, y_, t_, 1e9, fade=0, slide=0, wipe=0.6))
        sf += [sfx("click", t_ + k_ * 0.12, 0.35, k_) for k_ in range(5)]
    st = stamp("TRUE STORY", 92, (186, 30, 30), deg=-11, seed=7)
    ovs.append(ov(st, 566, 330, 2.5, 1e9, fade=0.05, slide=0, pop=True, alpha=0.9))
    sf.append(sfx("boom", 2.5, 0.7))
    clip = Image.new("RGBA", (70, 170), (0, 0, 0, 0))                    # скрепка
    dc = ImageDraw.Draw(clip)
    for off, col in ((3, (40, 40, 40, 120)), (0, (196, 200, 208, 255))):
        dc.rounded_rectangle((10 + off, 6 + off, 56 + off, 160 + off), 22, outline=col, width=7)
        dc.rounded_rectangle((22 + off, 34 + off, 46 + off, 136 + off), 12, outline=col, width=6)
    ovs.append(ov(rot_img(clip, 8), x0 + 36, y0 - 58, 0, 1e9, fade=0, slide=0))
    ch = v["ch"]
    for i, (tc, name) in enumerate(ch):
        t1 = ch[i + 1][0] if i + 1 < len(ch) else S["dur"] - 2.6
        lab = ptext(f"EXHIBIT {'ABC'[i]} — {name}", F_TYPE, 32, fill=(40, 30, 22), maxw=720)
        if lab.width > 640:
            lab = lab.resize((640, int(lab.height * 640 / lab.width)), Image.LANCZOS)
        tag = Image.new("RGBA", (lab.width + 44, lab.height + 22), (0, 0, 0, 0))
        dt = ImageDraw.Draw(tag)
        dt.rounded_rectangle((0, 0, tag.width - 1, tag.height - 1), 6, fill=(238, 228, 200, 255), outline=(150, 130, 96, 255), width=2)
        tag.alpha_composite(lab, (22, 11))
        tag = rot_img(tag, -2.5)
        sh = Image.new("RGBA", (tag.width + 30, tag.height + 30), (0, 0, 0, 0))
        sh.putalpha(Image.new("L", sh.size, 0))
        a_ = Image.new("L", sh.size, 0)
        a_.paste(tag.split()[3].point(lambda z: int(z * 0.5)), (15, 22))
        sh.putalpha(a_.filter(ImageFilter.GaussianBlur(8)))
        sh.alpha_composite(tag, (15, 15))
        ovs.append(ov(sh, 132, y0 + h - 150, max(3.2, tc + 0.3) if i == 0 else tc + 0.2, t1, fade=0.15, slide=20))
        sf.append(sfx("click", (max(3.2, tc + 0.3) if i == 0 else tc + 0.2), 0.6, i))
    T_END = S["dur"] - 0.6
    cl = stamp("CASE CLOSED", 110, (30, 120, 60), deg=7, seed=9, sub="VERIFIED TRUE STORY")
    ovs.append(ov(cl, cx(cl, 540), 800, T_END, 1e9, fade=0.05, slide=0, pop=True, alpha=0.95))
    sf.append(sfx("boom", T_END, 0.8, 1))

    def fx_photo(up, fo, R):
        l = lum_of(up)
        return ((l + (up - l) * 0.78) * torch.tensor([1.04, 1.0, 0.93], device=DEV)[None, :, None, None]).clamp(0, 255)

    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, vfx=fx_photo, frame=dict(b=16, col=(246, 243, 235), deg=deg),
                audio=dict(music="drama_491632", mgain=0.5, narr=[(nt["path"], 0.0, 1.0)], sfx=sf))


# ═════════════════════════════ 08 trailer ═════════════════════════════
def look_trailer(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (820, 1458, 130, 380, 0)
    w, h, x0, y0, r = lay
    tl = TL(S)
    black = vignette(noise_tex(W, H, (10, 9, 8), amp=2, blur=1.5, seed=41), 0.6, 1.5)
    ovs, sf, narr = [], [], []

    def gold(lines: list[str], px: int) -> Image.Image:
        im = B.text_img(lines, F_BEBAS, px, [WHITE], shadow=0.0, maxw=780)
        a = np.asarray(im, np.float32)
        g = np.linspace(0, 1, im.height)[:, None, None]
        col = np.array((255, 244, 214), np.float32) * (1 - g) + np.array((224, 150, 30), np.float32) * g
        a[..., :3] = col
        return Image.fromarray(a.astype(np.uint8), "RGBA")

    for i, (card, say, (a, b)) in enumerate(TRAILER[slug]):
        wav = TTS / "wav" / f"{slug}.trailer.{i:02d}.wav"
        dur = wav_dur(wav)
        cd = max(1.6, dur + 0.8)
        t0 = tl.n / FPS
        tl.card(black, cd, tag=f"c{i}")
        words = card.split()
        lines = card.split(" · ") if " · " in card else (B.two(card) if len(card) > 14 else [card])
        im = gold(lines, 132 if len(max(lines, key=len)) <= 12 else 108)
        ovs.append(ov(im, cx(im, 540), 960 - im.height // 2, t0 + 0.05, t0 + cd, fade=0.3, slide=40, on_card=True))
        ln = Image.new("RGBA", (360, 4), (224, 170, 60, 255))
        ovs.append(ov(ln, 360, 960 - im.height // 2 - 26, t0 + 0.05, t0 + cd, fade=0.3, slide=0, on_card=True, wipe=0.5))
        ovs.append(ov(ln, 360, 960 + im.height // 2 + 22, t0 + 0.05, t0 + cd, fade=0.3, slide=0, on_card=True, wipe=0.5))
        narr.append((wav, t0 + 0.45, 1.0))
        sf.append(sfx("boom", t0, 0.5, i))
        tl.src(B.snap(S, a, "a"), B.snap(S, b, "b"), flash=True)
        sf.append(sfx("whoosh", tl.items[-1]["f0"] / FPS - 0.1, 0.6, i))
    t0 = tl.n / FPS
    endw = TTS / "wav" / "all.trailer.end.wav"
    tl.card(black, 3.0, tag="title")
    im = gold(B.T2[slug], 120)
    ovs.append(ov(im, cx(im, 540), 900 - im.height // 2, t0 + 0.1, 1e9, fade=0.4, slide=40, on_card=True))
    sub = ptext("A  TRUE  STORY", F_PLAY, 50, fill=(236, 224, 196), wght=600, maxw=700)
    ovs.append(ov(sub, cx(sub, 540), 900 + im.height // 2 + 40, t0 + 0.7, 1e9, fade=0.4, slide=20, on_card=True))
    pl = ptext(PLACE[slug], F_PLAY_I, 40, fill=(190, 170, 130), wght=500, maxw=700)
    ovs.append(ov(pl, cx(pl, 540), 900 + im.height // 2 + 120, t0 + 1.1, 1e9, fade=0.4, slide=20, on_card=True))
    narr.append((endw, t0 + 0.9, 1.0))
    sf.append(sfx("boom", t0, 0.7, 2))
    bg = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(bg)
    d.line((x0, y0 - 14, x0 + w, y0 - 14), fill=(224, 170, 60), width=3)
    tag = ptext("OFFICIAL TRAILER  ·  A TRUE STORY", F_BEBAS, 44, fill=(236, 224, 196), maxw=780)
    bg.paste(tag, (cx(tag, 540), 236), tag)
    t2 = ptext(v["title"], F_BEBAS, 58, fill=(224, 170, 60), maxw=780)
    bg.paste(t2, (cx(t2, 540), 292), t2)
    def post(cv, fo, R, it):
        if it["kind"] == "card":                               # живое зерно на карточках
            nb = cv.shape[0]
            cv = cv + torch.randn(nb, 1, H // 4, W // 4, device=DEV).repeat_interleave(4, 2).repeat_interleave(4, 3) * 5
        return cv

    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dark_cards=True, post=post,
                audio=dict(music="trailer_576568", mgain=0.7, narr=narr, sfx=sf, nnorm=True, duck=0.006))


# ═════════════════════════════ 09 party ═════════════════════════════
def chat_row(name: str, col: tuple, text: str) -> Image.Image:
    av = icon_circle(52, col, name[0].upper(), F_INTER_B, (20, 20, 24))
    nm = ptext(name, F_INTER_SB, 30, fill=col, maxw=400)
    tx = B.text_img([text], F_INTER_M, 37, [WHITE], shadow=0.0)
    wd = 52 + 16 + max(nm.width, tx.width - 20) + 30
    ht = 106
    SS = 2
    body = Image.new("RGBA", (wd * SS, ht * SS), (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle((0, 0, wd * SS - 1, ht * SS - 1), 26 * SS, fill=(16, 14, 24, 200))
    body = body.resize((wd, ht), Image.LANCZOS)
    body.alpha_composite(av, (12, 27))
    body.alpha_composite(nm, (78, 8))
    body.alpha_composite(tx, (78 - 14, 34))
    return body


def look_party(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    lay = (756, 1344, 162, 210, 34)
    w, h, x0, y0, r = lay
    tl = TL(S)
    tl.src(0, S["dur"])
    bg = grad_bg((24, 16, 40), (8, 8, 12), glow=(90, 40, 120), gpos=(0.5, 0.1), grad=0.7)
    ovs = []
    # шапка поверх верха кадра: красная точка + WATCH PARTY, справа число зрителей
    hd = Image.new("RGBA", (330, 64), (0, 0, 0, 0))
    dh = ImageDraw.Draw(hd)
    dh.rounded_rectangle((0, 0, 329, 63), 32, fill=(16, 14, 24, 210))
    dh.ellipse((20, 22, 40, 42), fill=(255, 60, 70, 255))
    t_ = ptext("WATCH PARTY", F_INTER_B, 30, fill=(255, 255, 255), maxw=300)
    hd.alpha_composite(t_, (52, 12))
    ovs.append(ov(hd, x0 + 22, y0 + 150, 0, 1e9, fade=0.2, slide=0))
    seen = [(0.0, "8.1K"), (9.0, "9.6K"), (18.0, "11.2K"), (27.0, "12.9K"), (36.0, "14.4K"), (46.0, "16.0K")]
    for i, (ts, s_) in enumerate(seen):
        te = seen[i + 1][0] if i + 1 < len(seen) else 1e9
        c = Image.new("RGBA", (190, 64), (0, 0, 0, 0))
        dc = ImageDraw.Draw(c)
        dc.rounded_rectangle((0, 0, 189, 63), 32, fill=(16, 14, 24, 210))
        e = B.text_img(["👀"], F_INTER_B, 30, [WHITE], shadow=0.0)
        c.alpha_composite(e, (4, 2))
        n_ = ptext(s_, F_INTER_B, 30, fill=(255, 255, 255), maxw=120)
        c.alpha_composite(n_, (70, 12))
        ovs.append(ov(c, x0 + w - 212, y0 + 150, ts, te, fade=0.01, slide=0))
    # затемнение низа под чат
    sc_h = 520
    a = np.linspace(0, 1, sc_h)[:, None] ** 1.3 * 0.88
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    m = np.asarray(m, np.float32)[h - sc_h:] / 255
    scr = np.zeros((sc_h, w, 4), np.uint8)
    scr[..., :3] = (10, 8, 18)
    scr[..., 3] = (a * m * 255).astype(np.uint8)
    ovs.append(ov(Image.fromarray(scr, "RGBA"), x0, y0 + h - sc_h, 0, 1e9, fade=0, slide=0))
    msgs = CHAT[slug]
    rows = [B.to_t(chat_row(NAMES[u], NCOL[u], txt)) for _, u, txt in msgs]
    base_y, step = y0 + h - 124, 110

    def chat(cvj, fo, t, R, it):
        vis = [i for i, (ts, _, _) in enumerate(msgs) if ts <= t]
        if not vis:
            return
        last = vis[-1]
        k = min(1.0, (t - msgs[last][0]) / 0.22)
        k = 1 - (1 - k) ** 3
        for rank, i in enumerate(reversed(vis[-4:])):
            y = base_y - rank * step + int((1 - k) * step)
            a_ = [1.0, 0.92, 0.7, 0.4][rank] if rank < 3 else 0.4 * (1 - k)
            if rank == 0:
                a_ = k
            B.over(cvj, rows[i], x0 + 26, y, a_)

    hearts = [B.to_t(B.text_img([e], F_INTER_B, 54, [WHITE], shadow=0.3)) for e in ("❤️", "😮", "👏", "🔥", "🥹")]
    spawn = [(ts + 0.2 + 0.25 * j, (i + j) % 5, (i * 37 + j * 53) % 100 / 100) for i, (ts, _, txt) in enumerate(msgs) if i % 2 == 0 for j in range(2)]

    def floats(cvj, fo, t, R, it):
        for ts, e, ph in spawn:
            k = (t - ts) / 2.2
            if 0 <= k < 1:
                x = x0 + w - 120 + int(26 * math.sin(k * 6 + ph * 6)) - int(ph * 60)
                y = int(y0 + h - 420 - k * 520)
                B.over(cvj, hearts[e], x, y, min(1.0, 4 * k) * (1 - k) ** 0.7)

    sf = [sfx("pop", ts, 0.3, i) for i, (ts, _, _) in enumerate(msgs)]
    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, dyn=[chat, floats],
                audio=dict(music="trap_512482", mgain=0.9, sfx=sf))


# ═════════════════════════════ 10 letter ═════════════════════════════
def look_letter(S: dict) -> dict:
    v = meta(S)
    slug = v["slug"]
    head, body, end = LETTER[slug]
    lay = (612, 1088, 328, 136, 6)
    w, h, x0, y0, r = lay
    deg = -1.2
    tl = TL(S)
    tl.src(0, S["dur"])
    tl.freeze(S["dur"] - 0.1, 2.4, dim=0.85)
    total = tl.n / FPS
    times = [0.35] + [t for t, _ in body] + [S["dur"] - 0.9]
    nt = narr_track(slug, "letter", times, total, max_lag=1.6)
    desk = vignette(noise_tex(W, H, (52, 34, 24), amp=7, blur=1.3, seed=51, fibre=12), 0.55, 1.7)
    glow = Image.new("RGB", (W, H), (255, 190, 110))
    gm = Image.new("L", (W, H), 0)
    ImageDraw.Draw(gm).ellipse((-500, -400, 700, 800), fill=70)
    desk.paste(glow, (0, 0), gm.filter(ImageFilter.GaussianBlur(220)))
    # лист письма
    sw, sh_ = 860, 760
    sheet = noise_tex(sw, sh_, (240, 230, 206), amp=5, blur=0.8, seed=52, fibre=2).convert("RGBA")
    ds = ImageDraw.Draw(sheet)
    for yy in range(118, sh_, 66):
        ds.line((40, yy, sw - 40, yy), fill=(170, 186, 214, 255), width=2)
    ds.line((96, 0, 96, sh_), fill=(226, 150, 150, 255), width=2)
    sheet = rot_img(sheet, 1.4)
    drop_shadow(desk, (96, 1262, 96 + sheet.width, 1262 + sheet.height), r=6, blur=22, alpha=0.55)
    desk.paste(sheet, (96, 1250), sheet)
    drop_shadow(desk, (x0 - 14, y0 - 14, x0 + w + 14, y0 + h + 14), r=6, blur=20, alpha=0.6, deg=-deg)
    # слева: марка и маленькое фото героя
    stp = Image.new("RGBA", (176, 214), (0, 0, 0, 0))
    dsp = ImageDraw.Draw(stp)
    dsp.rectangle((0, 0, 175, 213), fill=(238, 230, 210, 255))
    for i in range(0, 176, 16):
        dsp.ellipse((i - 5, -5, i + 5, 5), fill=(0, 0, 0, 0))
        dsp.ellipse((i - 5, 208, i + 5, 218), fill=(0, 0, 0, 0))
    for i in range(0, 214, 16):
        dsp.ellipse((-5, i - 5, 5, i + 5), fill=(0, 0, 0, 0))
        dsp.ellipse((170, i - 5, 180, i + 5), fill=(0, 0, 0, 0))
    dsp.rectangle((14, 14, 161, 199), fill=(150, 52, 44, 255))
    fi = min(S["n"] - 1, int(PORTRAIT[slug] * S["fps"]))
    pt = Image.fromarray(S["fr"][fi][170:170 + 540, 130:130 + 460]).resize((139, 163), Image.LANCZOS).convert("L")
    pt = Image.merge("RGB", [pt.point(lambda z: min(255, int(z * 0.95 + 30))), pt.point(lambda z: int(z * 0.8 + 16)), pt.point(lambda z: int(z * 0.7 + 12))])
    stp.paste(pt, (18, 18))
    tx = ptext("TRUE STORY", F_BEBAS, 22, fill=(244, 236, 214), maxw=150)
    stp.alpha_composite(tx, (cx(tx, 88), 176))
    stp = rot_img(stp, 7)
    drop_shadow(desk, (118, 236, 118 + stp.width, 236 + stp.height), r=4, blur=10, alpha=0.4, off=(0, 6))
    desk.paste(stp, (118, 230), stp)
    pm = Image.new("RGBA", (230, 230), (0, 0, 0, 0))                     # почтовый штемпель
    dp = ImageDraw.Draw(pm)
    dp.ellipse((8, 8, 221, 221), outline=(30, 30, 40, 150), width=5)
    dp.ellipse((40, 40, 189, 189), outline=(30, 30, 40, 150), width=3)
    pl = ptext(PLACE[slug].split(",")[0], F_TYPE, 24, fill=(30, 30, 40), maxw=140)
    pm.alpha_composite(pl, (cx(pl, 115), 100))
    for k_ in range(4):
        dp.arc((-60 + k_ * 0, 60 + k_ * 26, 300, 400 + k_ * 26), 200, 250, fill=(30, 30, 40, 130), width=4)
    desk.paste(rot_img(pm, -14), (96, 420), rot_img(pm, -14))
    bg = desk
    ink = (30, 38, 92)
    ovs = []
    seg = nt["seg"]
    hd = ptext(head, F_HAND, 64, fill=ink, maxw=640)
    ovs.append(ov(rot_img(hd, 1.4), 150, 1278, seg[0][0], 1e9, fade=0, slide=0, wipe=max(0.5, seg[0][1] - seg[0][0])))
    f = vfont(F_HAND, 58 * 2)
    for i, (_, txt) in enumerate(body):
        a, b = seg[i + 1]
        nxt = seg[i + 2][0] if i + 2 < len(seg) else total
        ls = wrap(txt, f, 700 * 2)
        for j, ln in enumerate(ls[:3]):
            im = ptext("", F_HAND, 58, fill=ink, lines=[ln])
            ta = a + (b - a) * j / len(ls)
            ovs.append(ov(rot_img(im, 1.4), 150 + j * 2, 1366 + j * 66, ta, nxt - 0.05, fade=0.12, slide=0,
                          wipe=max(0.35, (b - a) / len(ls))))
    a, b = seg[-1]
    fin = ptext("", F_HAND, 62, fill=(120, 30, 40), lines=wrap(end, vfont(F_HAND, 62 * 2), 660 * 2), lh=1.1)
    ovs.append(ov(rot_img(fin, 1.4), 150, 1366, a, 1e9, fade=0, slide=0, wipe=max(0.6, b - a)))

    def fx_warm(up, fo, R):
        return (up * torch.tensor([1.03, 0.99, 0.92], device=DEV)[None, :, None, None] + 4).clamp(0, 255)

    return dict(tl=tl, bg=bg, lay=lay, ov=ovs, vfx=fx_warm, frame=dict(b=14, col=(244, 238, 224), deg=deg),
                audio=dict(music="sadpiano_575883", mgain=0.55, narr=[(nt["path"], 0.0, 1.0)], sfx=[]))


LOOKS = {1: look_podcast, 2: look_newsreel, 3: look_newspaper, 4: look_comic, 5: look_quiz, 6: look_vhs, 7: look_casefile, 8: look_trailer,
         9: look_party, 10: look_letter}
