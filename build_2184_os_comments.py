#!/usr/bin/env python3
"""2184 OneState — третий повтор ТЗ OneState 5 целиком (реф 3ykYPO-gCXY = наш OS5; до этого OS5 16.11 и 2146 09.12),
новые тексты по образцу старых, 2000 TT + 2000 YT.

Чтобы не уйти в «неоригинальный контент» после 1400 роликов OS5/2146 на белом фоне, формула та же (только комментарий
вместо подписи, к каждому тексту свой исходник, 7 с, логотип, промокод STATE9CNL с 1-й с), но макеты новые:
  reply — светлый фон, окно игры со скруглением, наклейка TikTok «ответ на комментарий» над ним;
  dark  — X в тёмной теме: чёрный/тёмно-синий фон, карточка над или под окном геймплея;
  float — тёмный фон, окно игры, белая панель X с тенью под ним, промокод и логотип сверху окна.
Музыка рефа (Safe and Sound) — четыре разных места песни, высота ±2,5 %. Уникализация не включена (по умолчанию).

  python build_2184_os_comments.py --test                        # 9 тестовых → output/_work/2184/test
  python build_2184_os_comments.py --batch --jobs 4 [--reverse]  # 2000 TT + 2000 YT, заявки на две машины
"""
from __future__ import annotations

import argparse
import os
import random
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2146_os_comments as P  # noqa: E402  (патчит OneState 5: куски, правило окна, зум ≤ 1,35)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

O5 = P.O5
ID, CODE = "2184", "STATE9CNL"
COUNTS = {"tt": 2000, "yt": 2000}
FOLDER = {t: f"{ID}_onestate_{CODE}_{t.upper()}_{COUNTS[t]}" for t in COUNTS}
WORK = ROOT / "output" / "_work" / ID
W, H, FPS, TOTAL, NF = O5.W, O5.H, O5.FPS, O5.TOTAL, O5.NF
MUS = ROOT / "downloads" / "1309" / "music"
MUSIC = [(MUS / "music_29-44s_-14lufs.wav", 0.0), (MUS / "music_29-44s_-14lufs.wav", 7.6),
         (MUS / "music_53-68s_-14lufs.wav", 0.0), (MUS / "music_53-68s_-14lufs.wav", 7.6)]
LAYOUTS = ("reply", "dark", "float")

TEXTS = [  # (текст, вид) — новые, по образцу ТЗ OneState 5 и не повторяют 2146
    ("my grandma can't drive at night irl but she's doing 3am taxi shifts in this game 😭🚕", "taxi"),
    ("my dad left work early saying he had “clients waiting”… he meant taxi passengers in this game 💀🚕", "taxi"),
    ("my brother got fired from food delivery but has 5 stars as a taxi driver in this game 😭", "taxi"),
    ("my mom yells at every driver on the road but drives strangers around all night in this game 💀🚕", "taxi"),
    ("my uncle sold his car to save money and now drives a taxi every night in this game 😭🚕", "taxi"),
    ("my coworker said he finally got a second job… it's driving a taxi in this game 💀", "taxi"),
    ("my dad takes the bus to his office but he's the best cab driver in this game 😭🚕", "taxi"),
    ("my little brother got grounded for a week and got arrested twice in this game that same night 💀🚔", "arrest"),
    ("my dad hasn't missed a day of work in 20 years but spent the whole weekend in jail in this game 😭🚔", "arrest"),
    ("my best friend missed my birthday because he was “in custody”… in this game 💀", "arrest"),
    ("my mom asked why i was whispering at 2am… i was hiding from the cops in this game 😭🚔", "arrest"),
    ("my little sister asked me what a mugshot is… she just got hers taken in this game 💀🚔", "arrest"),
    ("my grandpa got pulled over in this game and tried to show the cop his real license 😭🚔", "arrest"),
    ("my grandma watches crime shows all day and then goes on patrol in this game 😭🚓", "chase"),
    ("my mom drives 10 under the speed limit irl but leads every police chase in this game 💀🚓", "chase"),
    ("my brother can't even catch the bus in the morning but catches criminals all night in this game 😭", "chase"),
    ("my dad can't find his keys every morning but finds every criminal in this game 💀🚓", "chase"),
    ("my brother skipped family dinner because he was “in a chase downtown”… in this game 😭🚓", "chase"),
    ("my landlord takes 2 weeks to fix anything but answers police calls in 2 seconds in this game 💀", "chase"),
    ("my dad says houses are way too expensive these days… then bought two in this game 💀🏠", "home"),
    ("my sister can't keep a plant alive irl but her apartment in this game looks like pinterest 😭", "home"),
    ("my dad said he was “looking at houses” all weekend… he was buying one in this game 💀🏠", "home"),
    ("my friend still sleeps on a mattress on the floor but has a king size bed in this game 😭", "home"),
    ("my sister spent her whole paycheck on furniture… for her apartment in this game 😭🏠", "home"),
    ("my uncle has never opened the hood of his car irl but fixes engines all night in this game 😭🔧", "mech"),
    ("my neighbor asked my dad for help with his car… my dad only knows how to fix cars in this game 💀🔧", "mech"),
    ("my grandpa retired as a mechanic 15 years ago… now he's back fixing cars in this game 😭🔧", "mech"),
    ("my roommate watched one episode of a hospital show and now he's a paramedic in this game 💀🚑", "medic"),
    ("my dad skipped his doctor appointment but drives an ambulance every night in this game 😭🚑", "medic"),
    ("my friend failed biology twice and now saves lives every night in this game 💀🚑", "medic"),
    ("my brother says his backpack is too heavy but carries rocks out of the mine all day in this game 😭⛏️", "mine"),
    ("my grandpa told the whole family he found gold… he was mining in this game 💀⛏️", "mine"),
    ("my dad washes his car every sunday irl… now he washes all 6 of his cars in this game 😭🚗", "cars"),
    ("my brother still can't parallel park but owns 6 sports cars in this game 💀🚗", "cars"),
    ("my sister sent the family chat a pic of her “new car”… it was a screenshot from this game 💀🚗", "cars"),
    ("my friend still borrows his mom's car but just bought a supercar in this game 😭", "cars"),
]


def patch() -> None:
    P.TEXTS[:] = TEXTS
    P.patch()
    O5.WORK = WORK


patch()


def init_worker(font: str) -> None:
    patch()
    O5._init_font(font)


# ---------------- карточки ----------------
def _B():
    return O5._M["B"]


def _wrap(text: str, path: Path, px: int, max_w: int) -> list[str]:
    return O5._M["DR"].wrap_width(text, path, px, max_w)


def card_x(text: str, person: tuple, av: Path, theme: str, px: int = 44, width: int = 800) -> Image.Image:
    """Карточка X: аватар, имя, @ник, «···», текст. theme: light | dark | dim (цвета X)."""
    B = _B()
    fg = {"light": (15, 20, 25), "dark": (231, 233, 234), "dim": (247, 249, 249)}[theme] + (255,)
    grey = {"light": (101, 119, 134), "dark": (113, 118, 123), "dim": (139, 152, 165)}[theme] + (255,)
    lines = _wrap(text, B.F_REG, px, width)
    f, adv, av_s = B.font(B.F_REG, px), int(px * 1.3), 104
    h = av_s + 26 + len(lines) * adv
    img = Image.new("RGBA", (width, h + 10), (0, 0, 0, 0))
    img.alpha_composite(B.avatar(av, av_s), (0, 0))
    name, handle = person
    tx = av_s + 24
    B.draw_line(img, tx, 10, name, B.font(B.F_BOLD, 38), 38, fg)
    B.draw_line(img, tx, 58, "@" + handle, B.font(B.F_REG, 33), 33, grey)
    d = ImageDraw.Draw(img)
    for i in range(3):
        cx = width - 8 - i * 14
        d.ellipse([cx - 3.5, 30, cx + 3.5, 37], fill=grey)
    for i, ln in enumerate(lines):
        B.draw_line(img, 0, av_s + 26 + i * adv, ln, f, px, fg)
    return img


def reply_sticker(text: str, person: tuple, av: Path, px: int = 46) -> Image.Image:
    """Наклейка TikTok «Reply to …'s comment»: белая скруглённая, сверху аватарка + серая строка, ниже текст."""
    B = _B()
    S = 2
    inner = 720
    lines = _wrap(text, B.F_BOLD, px, inner)
    fb, adv = B.font(B.F_BOLD, px), int(px * 1.28)
    ws = [B.line_w(ln, fb, px) for ln in lines]
    head = f"Reply to {person[0]}'s comment"
    fh = B.font(B.F_REG, 30)
    hw = 44 + 14 + B.line_w(head, fh, 30)
    bw = int(max(max(ws), hw)) + 2 * 30
    bh = 30 + 44 + 18 + len(lines) * adv + 22
    pad = 24
    img = Image.new("RGBA", (bw + 2 * pad, bh + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 4, pad + bw, pad + bh + 4], 28, fill=90)
    sh = sh.filter(ImageFilter.GaussianBlur(12))
    img.putalpha(sh)
    big = Image.new("RGBA", (bw * S, bh * S), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle([0, 0, bw * S - 1, bh * S - 1], 28 * S, fill=(255, 255, 255, 255))
    img.alpha_composite(big.resize((bw, bh), Image.Resampling.LANCZOS), (pad, pad))
    img.alpha_composite(B.avatar(av, 44), (pad + 30, pad + 26))
    B.draw_line(img, pad + 30 + 44 + 14, pad + 30, head, fh, 30, (120, 120, 128, 255))
    for i, ln in enumerate(lines):
        B.draw_line(img, pad + (bw - ws[i]) / 2, pad + 30 + 44 + 18 + i * adv, ln, fb, px, (22, 24, 35, 255))
    return img


def panel(card: Image.Image, fill=(255, 255, 255)) -> Image.Image:
    """Карточка на скруглённой панели с мягкой тенью (как скрин, наклеенный поверх видео)."""
    padx, pady, pad = 32, 30, 26
    bw, bh = card.width + 2 * padx, card.height + 2 * pady
    img = Image.new("RGBA", (bw + 2 * pad, bh + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 6, pad + bw, pad + bh + 6], 30, fill=110)
    img.putalpha(sh.filter(ImageFilter.GaussianBlur(14)))
    big = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle([0, 0, bw * 2 - 1, bh * 2 - 1], 60, fill=fill + (255,))
    img.alpha_composite(big.resize((bw, bh), Image.Resampling.LANCZOS), (pad, pad))
    img.alpha_composite(card, (pad + padx, pad + pady))
    return img


def text_box(img: Image.Image, x: int, y: int) -> tuple[int, int, int, int]:
    bb = img.getbbox()
    return x + bb[0], y + bb[1], x + bb[2], y + bb[3]


# ---------------- раскладка ----------------
def layout(rng: random.Random, mode: str, ch_card: int) -> dict | None:
    """Окно геймплея (wx, b0, ww, bh), карточка (card_y), промокод с логотипом (ban_y — верх плашки); блок по центру.
    Окно — не во всю высоту (юзер 11.12: «во всю высоту не оч, нам нравится, когда меньше»)."""
    _cw, chb = _B().banner_anim()

    def at_bottom(b0: int, bh: int) -> int:
        return b0 + bh - 16 - chb + round(chb * 0.06)
    for _ in range(60):
        if mode == "reply":                               # светлый фон, окно со скруглением, наклейка над ним
            bh = rng.randrange(820, 960, 2)
            body = ch_card - 48
            over = -rng.randint(24, 40)                   # наклейка НАД окном, игру не закрывает (юзер 11.12)
            tot = 24 + body - over + bh
            card_y = (H - tot) // 2 + rng.randint(-40, 30)
            b0 = card_y + 24 + body - over
            b0 += b0 % 2
            if card_y + 50 >= 200 and b0 + bh <= 1560:
                return dict(wx=40, ww=1000, b0=b0, bh=bh, card_y=card_y, ban_y=at_bottom(b0, bh))
        elif mode == "float":                             # тёмный фон, окно во всю ширину, панель под ним
            bh = rng.randrange(780, 920, 2)
            body = ch_card - 52
            over = -rng.randint(24, 40)                   # панель ПОД окном, игру не закрывает (юзер 11.12)
            tot = bh - over + body + 26
            b0 = (H - tot) // 2 + rng.randint(-40, 30)
            b0 -= b0 % 2
            card_y = b0 + bh - over - 26
            if b0 + 16 >= 206 and card_y + ch_card - 56 <= 1540:
                return dict(wx=0, ww=W, b0=b0, bh=bh, card_y=card_y, ban_y=b0 + 16)
        else:                                             # dark: окно + карточка над или под ним
            above = rng.random() < 0.5
            bh = rng.randrange(840, 1000, 2)
            gap = rng.randint(26, 46)
            tot = ch_card + gap + bh
            top = (H - tot) // 2 + rng.randint(-50, 40)
            top -= top % 2
            if above:
                card_y, b0 = top, top + ch_card + gap
            else:
                b0, card_y = top, top + bh + gap
            b0 += b0 % 2
            if card_y >= 210 and card_y + ch_card <= 1545 and b0 >= 0 and b0 + bh <= H:   # = проверке в build()
                return dict(wx=0, ww=W, b0=b0, bh=bh, card_y=card_y, ban_y=at_bottom(b0, bh), above=above)
    return None


def make_card(job: dict) -> Image.Image:
    text = TEXTS[job["comment"]][0]
    av, person = Path(job["avatar"]), tuple(job["person"])
    if job["mode"] == "reply":
        return reply_sticker(text, person, av)
    if job["mode"] == "float":
        return panel(card_x(text, person, av, "light", px=42, width=780))
    return card_x(text, person, av, job["theme"], px=46, width=800)


def pick_pieces(rng: random.Random, kind: str, mode: str) -> list[dict]:
    for _ in range(600):
        pcs = P.candidate(rng, kind)
        if pcs:
            break
    else:
        raise RuntimeError(f"нет плана кусков: {kind}")
    return pcs


def make_job(n: int, tag: str, comment: int, mode: str, rng: random.Random, avatars: list, people: list,
             dest: Path) -> dict:
    kind = O5.KIND[comment]
    return dict(n=n, tag=tag, comment=comment, kind=kind, mode=mode, pieces=pick_pieces(rng, kind, mode),
                person=list(rng.choice(people)), avatar=str(rng.choice(avatars)), seed=rng.randrange(10 ** 9),
                shade=rng.randrange(10 ** 9), theme=rng.choice(("dark", "dark", "dim")),
                light=rng.choice((242, 244, 246, 239)), deep=rng.choice((8, 12, 16, 20)),
                music=rng.randrange(len(MUSIC)), pitch=round(rng.uniform(0.975, 1.025), 4), dest=str(dest),
                segs=dict(O5.SEG))


# ---------------- рендер ----------------
def build(job: dict) -> str:
    import tempfile
    from core.gpu_slots import gpu_slot
    B = _B()
    O5.SEG.update(job["segs"])
    tmp = Path(tempfile.mkdtemp(prefix="os2184_"))
    rng = random.Random(job["seed"])
    mode = job["mode"]
    card = make_card(job)                                 # шрифт воркера (TT — TikTok Sans, YT — шрифты 1309)
    lay_ = None
    for k in range(7, 300):                               # длинный коммент: другие сиды окна (11.12 yt_0346 держал очередь)
        lay_ = layout(random.Random(job["seed"] + k), mode, card.height)
        if lay_ is not None:
            break
    if lay_ is None:
        raise RuntimeError(f"{Path(job['dest']).name}: нет раскладки")
    job.update(lay_)
    b0, bh, wx, ww = job["b0"], job["bh"], job["wx"], job["ww"]
    cx = (W - card.width) // 2 if mode != "dark" else B.X0
    top = job["card_y"] + (card.getbbox()[1] if mode == "dark" else 0)
    pad_b = {"reply": 48, "float": 56}.get(mode, 0)       # тень/поля панели под текстом
    if top < 200 or job["card_y"] + card.height - pad_b > 1545:
        raise RuntimeError(f"{Path(job['dest']).name}: карточка вне безопасной зоны {job['card_y']}+{card.height}")
    lay = np.zeros((H, W, 4), np.uint8)
    v = O5.shade_field(job["shade"], W, H)[b0:b0 + bh, wx:wx + ww]   # мягкие волны света на геймплее (как OS5)
    lay[b0:b0 + bh, wx:wx + ww, :3] = np.where(v < 0, 255, 0)[..., None]
    lay[b0:b0 + bh, wx:wx + ww, 3] = (np.abs(v) * O5.SHADE_AMP * 255).astype(np.uint8)
    layer = Image.fromarray(lay, "RGBA")
    if mode == "dark":
        bg = {"dark": (0, 0, 0), "dim": (21, 32, 43)}[job["theme"]]
    elif mode == "reply":
        bg = (job["light"],) * 3
    else:
        bg = (job["deep"],) * 3
    if mode == "reply":                                   # скруглённые углы окна — цветом фона
        k, r = 4, 34
        m = Image.new("L", (ww * k, bh * k), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, ww * k - 1, bh * k - 1], r * k, fill=255)
        m = m.resize((ww, bh), Image.Resampling.LANCZOS).point(lambda a: 255 - a)
        corner = Image.new("RGBA", (ww, bh), bg + (255,))
        corner.putalpha(m)
        layer.alpha_composite(corner, (wx, b0))
    cw_, ch_ = B.banner_anim()
    bx, by = G._even((W - cw_) // 2), G._even(job["ban_y"])
    lx, ly, _ = B.logo_png(rng, (0, by + ch_ - round(ch_ * 0.06) + 16), tmp / "logo.png")
    layer.alpha_composite(Image.open(tmp / "logo.png").convert("RGBA"), (lx + wx + (10 if wx else 0), ly))
    layer.alpha_composite(card, (cx, job["card_y"]))
    layer.save(tmp / "layer.png", compress_level=1)
    bgc = "0x%02X%02X%02X" % bg
    mf, mt = MUSIC[job["music"]]
    ins = ["-i", str(tmp / "layer.png"), "-i", str(B.BANNER_ANIM), "-ss", f"{mt:.2f}", "-i", str(mf),
           "-f", "lavfi", "-i", f"color=c={bgc}:s={W}x{H}:r={FPS}:d={TOTAL}"]
    fc = [f"[0:v]loop=loop={NF - 1}:size=1:start=0,settb=1/{FPS},setpts=N,format=yuva420p[ly]",
          f"[1:v]fps={FPS},format=yuva420p,setpts=PTS-STARTPTS+{O5.BANNER_T:.3f}/TB[bn]",
          "[3:v]format=yuv420p[c]"]
    for j, p in enumerate(job["pieces"]):
        sg = O5.SEG[p["k"]]
        sc = max(ww * p["z"] / sg["sw"], bh * p["z"] / sg["sh"])
        cw, ch = ww / sc, bh / sc
        x, y, cw, ch = (G._even(t) for t in ((sg["sw"] - cw) * p["ox"], (sg["sh"] - ch) * p["oy"], cw, ch))
        ss = ["-ss", f"{(p['f0'] - 0.5) / FPS:.4f}"] if p["f0"] > 0 else []
        ins += ["-c:v", "h264_cuvid", "-crop", f"{y}x{sg['sh'] - y - ch}x{x}x{sg['sw'] - x - cw}", "-resize",
                f"{ww}x{bh}", *ss, "-i", sg["path"]]
        fc.append(f"[{4 + j}:v]trim=start_frame=0:end_frame={p['frames']},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
                  f"tpad=stop_mode=clone:stop=3,trim=end_frame={p['frames']},setpts=PTS-STARTPTS[p{j}]")
    n = len(job["pieces"])
    fc += ["".join(f"[p{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[g]",
           f"[c][g]overlay={wx}:{b0}:format=yuv420[gg]",
           "[gg][ly]overlay=0:0:format=yuv420[d]",
           f"[d][bn]overlay={bx}:{by}:eof_action=pass:format=yuv420,format=yuv420p,{O5.SP}[v]",
           f"[2:a]asetrate=48000*{job['pitch']},aresample=48000,atrim=0:{TOTAL},afade=t=in:d=0.05,"
           f"afade=t=out:st={TOTAL - 0.3}:d=0.3[a]"]
    dest = Path(job["dest"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
           "-frames:v", str(NF), "-t", f"{TOTAL}", *G.NVENC, "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(dest)]
    with gpu_slot():
        for attempt in range(3):
            r = O5._run_ff(cmd, tmp / f"err{attempt}.txt")
            if r.returncode == 0:
                break
            if attempt == 2:
                raise RuntimeError(f"{dest.name}: {r.stderr[-600:]}")
            time.sleep(3)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest.name


def render_one(job: dict) -> str:
    """Брак (повтор кадра в записи игры) → тот же кусок с другого места; не помогло — новый набор кусков."""
    for attempt in range(6):
        name = build(job)
        err, bad = P.qa(Path(job["dest"]))
        if not err:
            return name
        Path(job["dest"]).unlink(missing_ok=True)
        print(f"{name}: {err} — пересобираю", flush=True)
        if bad and attempt == 0:
            P.fix_job(job, bad)
        else:
            job["pieces"] = pick_pieces(random.Random(job["seed"] + 101 * (attempt + 1)), job["kind"], job["mode"])
    raise RuntimeError(f"{job['dest']}: брак 6 раз")


# ---------------- план ----------------
CHUNK = 200
UPTO = COUNTS["tt"]                                        # --upto: сколько первых роликов на площадку собирать сейчас


def out_path(tag: str, n: int) -> Path:
    """Сразу папками NAS по 200: <ID>_onestate_STATE9CNL_<TT|YT>_<размер>_p<k>; размер последней — остаток до --upto."""
    k = n // CHUNK
    size = min(CHUNK, UPTO - k * CHUNK)
    folder = f"{ID}_onestate_{CODE}_{tag.upper()}_{size}_p{k + 1}"
    return ROOT / "output" / folder / f"{ID}_onestate_{tag}_{n + 1:04d}.mp4"


def plan(test: bool = False) -> list[dict]:
    B = _B()
    avatars = [p for d in B.AVATAR_DIRS if d.is_dir() for p in sorted(d.glob("*.jpg")) if not p.name.startswith("_")]
    people = [tuple(p) for p in B.PEOPLE]
    rng = random.Random(2184)
    jobs = []
    if test:   # по 3 на макет, разные виды: такси, арест, погоня, дом, механик, медик, шахта, машины, такси
        pick = [0, 7, 13, 19, 24, 27, 30, 32, 3]
        for i, c in enumerate(pick):
            tag, mode = ("tt", "yt")[i % 2], LAYOUTS[i % 3]
            jobs.append(make_job(i + 1, tag, c, mode, rng, avatars, people,
                                 WORK / "test" / f"2184_test_{i + 1}_{mode}_{O5.KIND[c]}_{tag}.mp4"))
        return jobs
    order = list(range(len(TEXTS)))
    for tag in ("tt", "yt"):
        rng.shuffle(order)
        for n in range(COUNTS[tag]):
            c = order[n % len(order)]
            mode = LAYOUTS[(n + n // len(order)) % 3]
            jobs.append(make_job(n + 1, tag, c, mode, rng, avatars, people, out_path(tag, n)))
    return jobs


def setup(jobs_n: int) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    O5._init_font("default")
    _B().banner_anim()
    P.WORK = ROOT / "output" / "_work" / "2146"            # заготовки и segs.json 2146 (кэш)
    P.prep_segments()
    return {tag: ProcessPoolExecutor(jobs_n, initializer=init_worker, initargs=(O5.FONT[tag],)) for tag in ("tt", "yt")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--upto", type=int, default=COUNTS["tt"], help="собрать первые N на площадку (остальное — потом)")
    a = ap.parse_args()
    global UPTO
    UPTO = a.upto
    t0 = time.time()
    pools = setup(a.jobs)
    jobs = plan(test=a.test)
    print(f"план: {len(jobs)} роликов, {time.time() - t0:.0f} с", flush=True)
    if a.test:
        out = WORK / "test"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*.mp4"):
            f.unlink()
        futs = [pools[j["tag"]].submit(render_one, j) for j in jobs]
        for f in futs:
            print(f.result(), flush=True)
    else:
        from core.farm_node import Claims, Progress
        cl = Claims(WORK / "claims")
        prog = Progress("build_2184_os_comments.py")
        made = [0]
        jobs = [j for j in jobs if j["n"] <= UPTO]
        todo = jobs[::-1] if a.reverse else jobs
        live: list = []

        def finish(key, fut):
            try:
                fut.result()
                cl.done(key)
                made[0] += 1
            except Exception as e:  # noqa: BLE001
                cl.drop(key)
                print("ошибка", key, str(e)[-300:], flush=True)
            prog("2184 OneState: сборка", len(list(cl.d.glob("*.done"))), len(jobs))
            if made[0] and made[0] % 50 == 0:
                print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        for j in todo:
            key = f"{j['tag']}_{j['n']:04d}"
            if Path(j["dest"]).exists() or not cl.take(key):
                continue
            live.append((key, pools[j["tag"]].submit(render_one, j)))
            while sum(not f.done() for _, f in live) >= a.jobs * 2:
                time.sleep(0.3)
            for key_, f in [x for x in live if x[1].done()]:
                finish(key_, f)
                live.remove((key_, f))
        for key_, f in live:
            finish(key_, f)
        prog.close()
        print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    for p in pools.values():
        p.shutdown()
    print(f"готово за {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
