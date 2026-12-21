"""Яндекс «ES YA», концепция 5 «Угадай ответ» (подключается: es_ya_core.py … --concept guess).

До основы 3.2 с — карточка-крючок в цветах бренда: «Угадаете, что ответит ИИ?» + вопрос в кавычках (перенос по смыслу)
+ отсчёт 3-2-1 с тиками; в конце карточка улетает вверх с размытием в движении (вжух) и открывает первый кадр Егора.
В основе — плашка в верхней полосе над телефоном (plan_kw: scale 0.86, top 336; полоса y 200–330, мимо ответа и лица):
  P.t_find+1.25 … P.t_full  «Ваша версия?» + «думающие» три точки;
  P.t_full … P.t_out        «Совпало? / Пишите в комментариях» (поп), на P.t_out улетает вверх вместе с телефоном.

Переменные ролика — номер варианта v (Hooks(a, v) / окружение ES_YA_VAR / a["var"] / иначе по хэшу вопроса):
  формулировка крючка (5) · дизайн карточки и плашек (3) · стиль отсчёта (3) · формулировки плашек (3) · музыка (4);
  вопрос и ответ — из a. v = 0 — каноничный вариант (красная карточка, кольцо, «Угадаете…», «Ваша версия?»).
  v 0…59 дают разные сочетания (5·3·4 по остаткам), 25 роликов — 25 разных карточек.

  python es_ya_c_guess.py --preview [out.jpg] [v0 v1 …]   — лист карточек/плашек без рендера ролика (проверка дизайна)
"""
from __future__ import annotations

import hashlib
import math
import os
import subprocess
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as core
from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
W, H, FPS, SR = core.W, core.H, core.FPS, core.SR
DEV = core.DEV
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (16, 16, 18), (255, 255, 255)
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
MUSIC = ["funk_527077", "lofi_568164", "warm_acoustic_232912", "funk_614901"]  # лёгкие/любопытные подложки (Pixabay, без CID)

# ---------- переменные ----------
HOOKS = [("Угадаете,", "что ответит ИИ?"),
         ("Как думаете,", "что ответит ИИ?"),
         ("Спорим,", "не угадаете", "ответ ИИ?"),
         ("Угадайте", "ответ ИИ", "за 3 секунды"),
         ("Сможете угадать,", "что ответит ИИ?")]
ASK = ["Ваша версия?", "Ваш вариант?", "А вы как думаете?"]
DONE = [("Совпало?", "Пишите в комментариях"),
        ("Угадали?", "Пишите в комментариях"),
        ("Совпало с вашим?", "Пишите в комментариях")]
COUNT = ["ring", "disk", "dots"]
DESIGNS = [
    dict(name="red", bg=RED, bg2=(214, 40, 10), head=WHT, accent=YEL, shadow=True, card=WHT, card_txt=BLK, quote=RED,
         ring=YEL, track=(255, 255, 255, 64), num=WHT, num_on_disk=RED, deco=(255, 255, 255, 22),
         pill=RED, pill_txt=WHT, pill_acc=YEL, dots=YEL, bubble=(255, 255, 255, 50)),
    dict(name="yellow", bg=YEL, bg2=(246, 176, 0), head=BLK, accent=RED, shadow=False, card=BLK, card_txt=WHT, quote=YEL,
         ring=RED, track=(0, 0, 0, 40), num=BLK, num_on_disk=WHT, deco=(0, 0, 0, 16),
         pill=YEL, pill_txt=BLK, pill_acc=RED, dots=RED, bubble=(0, 0, 0, 34)),
    dict(name="black", bg=(30, 30, 33), bg2=(8, 8, 10), head=WHT, accent=YEL, shadow=True, card=RED, card_txt=WHT, quote=YEL,
         ring=RED, track=(255, 255, 255, 46), num=WHT, num_on_disk=WHT, deco=(252, 63, 29, 40),
         pill=WHT, pill_txt=BLK, pill_acc=RED, dots=RED, bubble=(0, 0, 0, 26)),
]

PRE_S = 3.2                       # вставка до основы
CD_T0, CD_STEP = 0.55, 0.8         # отсчёт: «3» в 0.55, «2» в 1.35, «1» в 2.15
TR_S = 0.27                        # улёт карточки в конце вставки
SAFE = (140, 200, 940, 1540)
BAND_CY = 266                     # центр плашки над телефоном (телефон с y 336)

_fonts: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    k = (name, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)
    return _fonts[k]


# ---------- перенос по смыслу ----------
FUNC = set("в во на с со к ко о об обо у из от до за по про для без над под при через перед между и или а но что чтобы как "
           "если когда не ни же ли бы где куда чем".split())
ADJ_END = ("ый", "ий", "ой", "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ого", "его", "ому", "ему", "ым", "ым", "ых", "их")


def wrap_meaning(text: str, measure, max_w: float, max_lines: int = 4) -> list[str]:
    """Перенос по смыслу: строки ≤ max_w, не кончаются предлогом/союзом/прилагательным/числом, по ширине ровнее,
    лишняя строка — штраф. measure(line, first, last) → ширина в пикселях."""
    words = text.split()
    n = len(words)
    best, kmin = None, None
    for k in range(1, min(max_lines, n) + 1):
        for cuts in combinations(range(1, n), k - 1):
            idx = (0,) + cuts + (n,)
            lines = [" ".join(words[a:b]) for a, b in zip(idx, idx[1:])]
            ws = [measure(ln, i == 0, i == len(lines) - 1) for i, ln in enumerate(lines)]
            if max(ws) > max_w:
                continue
            kmin = k if kmin is None else kmin
            cost = 70.0 * (k - kmin) + ((max(ws) - min(ws)) / max_w * 100 if k > 1 else 0)
            for c in cuts:
                raw = words[c - 1]
                prev, nxt = raw.lower().strip(",.?!:;«»\""), words[c].lower().strip(",.?!:;«»\"")
                if prev in FUNC:
                    cost += 300
                if prev.isdigit():
                    cost += 200
                if len(prev) > 3 and prev.endswith(ADJ_END):
                    cost += 90
                if nxt in FUNC:
                    cost -= 25
                if raw.endswith((",", ":", "—")):
                    cost -= 30
            if n > 3 and any(len(ln.split()) == 1 for ln in lines) and k > 1:
                cost += 60
            if best is None or cost < best[0]:
                best = (cost, lines)
        if kmin is not None and k >= kmin + 1:
            break
    return best[1] if best else [text]


# ---------- спрайты (RGBA → torch half на видеокарте, предумноженные) ----------
class Spr:
    def __init__(self, img: Image.Image, x: float, y: float):
        a = np.asarray(img.convert("RGBA"), dtype=np.float32)
        al = a[..., 3:4] / 255.0
        self.p = torch.from_numpy(a[..., :3] * al).to(DEV).half()
        self.a = torch.from_numpy(al[..., 0].copy()).to(DEV).half()
        self.x, self.y = float(x), float(y)
        self.h, self.w = self.a.shape

    @property
    def box(self):
        return int(self.x), int(self.y), int(self.x + self.w), int(self.y + self.h)


def put(fr: torch.Tensor, s: Spr, dx: float = 0, dy: float = 0, scale: float = 1.0, alpha: float = 1.0) -> torch.Tensor:
    """Наложение спрайта (масштаб — вокруг его центра) срезом; fr — float16 H×W×3 (0..255), меняется на месте."""
    if alpha <= 0.003:
        return fr
    p, a = s.p, s.a
    x, y = s.x + dx, s.y + dy
    if abs(scale - 1) > 1e-3:
        h2, w2 = max(2, round(s.h * scale)), max(2, round(s.w * scale))
        t = torch.cat([p, a[..., None]], 2).permute(2, 0, 1)[None].float()
        t = F.interpolate(t, size=(h2, w2), mode="bilinear", align_corners=False, antialias=scale < 1)[0].permute(1, 2, 0).half()
        p, a = t[..., :3], t[..., 3]
        x, y = x + (s.w - w2) / 2, y + (s.h - h2) / 2
    x, y = int(round(x)), int(round(y))
    h, w = a.shape
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + p[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    return fr


SS = 2  # рисуем вдвое крупнее и уменьшаем — ровные края плашек


def _shadow(img: Image.Image, blur: int, op: float, off: tuple[int, int]) -> Image.Image:
    """Мягкая тень под непрозрачным содержимым (img RGBA, поля под размытие уже есть)."""
    a = img.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.putalpha(a)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(sh, off)
    out.alpha_composite(img)
    return out


def rich_lines(lines: list[list[tuple[str, tuple]]], fnt: ImageFont.FreeTypeFont, lh: float, pad: int = 0):
    """Строки из кусков (текст, цвет) по центру → (RGBA, ширины строк, рамки строк внутри картинки)."""
    widths = [sum(fnt.getlength(t) for t, _ in ln) for ln in lines]
    asc, desc = fnt.getmetrics()
    w = int(max(widths)) + 2 * pad
    h = int(lh * (len(lines) - 1) + asc + desc) + 2 * pad
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    boxes = []
    for i, (ln, lw) in enumerate(zip(lines, widths)):
        x, y = pad + (w - 2 * pad - lw) / 2, pad + i * lh
        for t, col in ln:
            d.text((x, y), t, font=fnt, fill=col)
            x += fnt.getlength(t)
        bb = d.textbbox((pad + (w - 2 * pad - lw) / 2, y), "".join(t for t, _ in ln), font=fnt)
        boxes.append(bb)
    return img, widths, boxes


def tokens(line: str, base, accent) -> list[tuple[str, tuple]]:
    """Слово «ИИ» — цветом акцента."""
    out = []
    for i, wd in enumerate(line.split(" ")):
        sep = " " if i < len(line.split(" ")) - 1 else ""
        out.append((wd + sep, accent if wd.strip("?!,.") == "ИИ" else base))
    return out


# ---------- концепция ----------
class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        if v is None:
            env = os.environ.get("ES_YA_VAR")
            v = int(env) if env not in (None, "") else a.get("var")
        if v is None:
            v = int(hashlib.md5(a["q"].encode("utf-8")).hexdigest(), 16) % 60
        self.v = v = int(v)
        self.hook = HOOKS[v % 5]
        self.D = DESIGNS[v % 3]
        self.music = MUSIC_DIR / f"{MUSIC[v % 4]}.mp3"
        self.count = COUNT[(v // 3) % 3]
        self.ask = ASK[(v // 5) % 3]
        self.done = DONE[(v // 4) % 3] if v else DONE[0]
        self.music_db = -22.0
        self.boxes: list = []           # рамки всего текста (для проверки безопасной зоны)
        self._pre = None
        self._band = None

    def plan_kw(self):
        return dict(scale=0.86, top=336, hold=1.3)

    def describe(self) -> str:
        return (f"v={self.v}: крючок «{' '.join(self.hook)}», дизайн {self.D['name']}, отсчёт {self.count}, "
                f"плашки «{self.ask}» → «{' '.join(self.done)}», музыка {self.music.stem}")

    # ---------- вставка до основы ----------
    def _build_pre(self):
        D = self.D
        # фон: радиальный градиент цвета бренда + крупные бледные «?» (декор, не текст)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.45) / H) ** 2 * 0.8)
        k = np.clip(r / 0.75, 0, 1)[..., None] ** 1.4
        bg = (np.array(D["bg"], np.float32) * (1 - k) + np.array(D["bg2"], np.float32) * k)
        bgi = Image.fromarray(bg.clip(0, 255).astype(np.uint8)).convert("RGBA")
        deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(deco)
        for ch, sz, xy, ang in [("?", 880, (560, 1180), -14), ("?", 520, (-120, 40), 12)]:
            g = Image.new("RGBA", (int(sz * 1.1), int(sz * 1.3)), (0, 0, 0, 0))
            ImageDraw.Draw(g).text((sz * 0.1, 0), ch, font=font("display-heavy", sz), fill=D["deco"])
            g = g.rotate(ang, resample=Image.BICUBIC, expand=True)
            deco.alpha_composite(g, (int(xy[0]), int(xy[1])))
        bgi.alpha_composite(deco)
        self.bg = torch.from_numpy(np.asarray(bgi.convert("RGB")).copy()).to(DEV).half()

        boxes = []
        # заголовок-крючок: подбор размера под ширину 780
        size = 108
        while True:
            fnt = font("display-heavy", size)
            if max(fnt.getlength(ln) for ln in self.hook) <= 760 or size <= 60:
                break
            size -= 4
        lines = [tokens(ln, D["head"], D["accent"]) for ln in self.hook]
        pad = 40
        himg, _, hb = rich_lines(lines, fnt, size * 1.04, pad=pad)
        if D["shadow"]:
            himg = _shadow(himg, 14, 0.38, (0, 6))
        head_h = himg.height - 2 * pad

        # карточка с вопросом в кавычках
        inner = 800 - 2 * 42
        q = self.a["q"].strip().rstrip("?")
        q = q[0].upper() + q[1:]
        for qs in (64, 62, 60, 58, 56):                # крупнее, но не больше строк, чем нужно на 56
            qf = font("display-medium", qs)
            qlines = wrap_meaning(q, lambda ln, f, l: qf.getlength(("«" if f else "") + ln + ("»" if l else "")), inner)
            if len(qlines) <= 2 or qs == 56:
                break
        qparts = []
        for i, ln in enumerate(qlines):
            parts = []
            if i == 0:
                parts.append(("«", D["quote"]))
            parts.append((ln, D["card_txt"]))
            if i == len(qlines) - 1:
                parts.append(("»", D["quote"]))
            qparts.append(parts)
        qlh = qs * 1.18
        timg, tw, tb = rich_lines(qparts, qf, qlh)
        cw = int(min(800, max(tw) + 2 * 42))
        ch = timg.height + 2 * 40
        cpad = 40
        card = Image.new("RGBA", ((cw + 2 * cpad) * SS, (ch + 2 * cpad) * SS), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle((cpad * SS, cpad * SS, (cpad + cw) * SS, (cpad + ch) * SS), radius=40 * SS, fill=D["card"])
        card = card.resize((cw + 2 * cpad, ch + 2 * cpad), Image.LANCZOS)
        card = _shadow(card, 18, 0.28, (0, 12))
        card.alpha_composite(timg, (cpad + (cw - timg.width) // 2, cpad + 40))

        # раскладка по вертикали: центр блока ≈ середина безопасной зоны
        R, T = 146, 17
        cd_h = 2 * R + 40
        gap1, gap2 = 70, 84
        total = head_h + gap1 + ch + gap2 + cd_h
        top = max(250, int((SAFE[1] + SAFE[3]) / 2 - total / 2 - 10))
        self.head = Spr(himg, (W - himg.width) / 2, top - pad)
        for bb in hb:
            boxes.append((int(self.head.x + bb[0]), int(self.head.y + bb[1]), int(self.head.x + bb[2]), int(self.head.y + bb[3])))
        cy0 = top + head_h + gap1
        self.card = Spr(card, (W - card.width) / 2, cy0 - cpad)
        boxes.append((int(self.card.x + cpad), int(self.card.y + cpad), int(self.card.x + cpad + cw), int(self.card.y + cpad + ch)))
        self.cd_c = (W / 2, cy0 + ch + gap2 + R + 20)
        cx, cy = self.cd_c

        # отсчёт: цифры, кольцо (карта углов), диск, точки
        nf = font("display-heavy", 196 if self.count != "dots" else 184)
        self.nums = {}
        for nlabel in "321":
            col = D["num_on_disk"] if self.count == "disk" else D["num"]
            g = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
            dg = ImageDraw.Draw(g)
            bb = dg.textbbox((0, 0), nlabel, font=nf)
            dg.text(((260 - (bb[2] - bb[0])) / 2 - bb[0], (260 - (bb[3] - bb[1])) / 2 - bb[1]), nlabel, font=nf, fill=col)
            if D["shadow"] and col == WHT:
                g = _shadow(g, 10, 0.35, (0, 5))
            self.nums[nlabel] = Spr(g, cx - 130, cy - 130 - (24 if self.count == "dots" else 0))
            boxes.append(tuple(int(v) for v in (self.nums[nlabel].x + 30, self.nums[nlabel].y + 30,
                                                 self.nums[nlabel].x + 230, self.nums[nlabel].y + 230)))
        S2 = 2 * (R + T)
        yy, xx = torch.meshgrid(torch.arange(S2, device=DEV).float() + 0.5, torch.arange(S2, device=DEV).float() + 0.5, indexing="ij")
        dx, dy = xx - S2 / 2, yy - S2 / 2
        dist = torch.sqrt(dx * dx + dy * dy)
        self.ring_a = torch.clamp(T / 2 - (dist - R).abs() + 0.5, 0, 1).half()
        self.ring_ang = ((torch.atan2(dx, -dy) / (2 * math.pi)) % 1.0).half()       # 0 сверху, по часовой
        self.disk_a = torch.clamp(R + 6 - dist + 0.5, 0, 1).half()
        self.ring_xy = (int(cx - S2 / 2), int(cy - S2 / 2))
        tr = D["track"]
        self.track_col = torch.tensor(tr[:3], device=DEV).half()
        self.track_op = tr[3] / 255
        self.ring_col = torch.tensor(D["ring"], device=DEV).half()
        dot = Image.new("RGBA", (40 * SS, 40 * SS), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((0, 0, 40 * SS - 1, 40 * SS - 1), fill=D["ring"])
        self.cd_dot = dot.resize((40, 40), Image.LANCZOS)
        self.dots_y = cy + 92
        self.boxes_pre = boxes
        for b in boxes:
            bad = check_box(W, H, b)
            assert not bad, f"текст вставки вне безопасной зоны {b}: {bad}"

        # первый кадр Егора — под улетающую карточку
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(core.SRC), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        self.egor0 = torch.frombuffer(bytearray(raw[:W * H * 3]), dtype=torch.uint8).view(H, W, 3).to(DEV).half()
        self._pre = True

    def _draw_count(self, fr: torch.Tensor, t: float) -> torch.Tensor:
        D = self.D
        if t < CD_T0 - 0.15:
            return fr
        i = min(2, max(0, int((t - CD_T0) // CD_STEP)))
        ts = t - CD_T0 - i * CD_STEP                # время внутри цифры
        lab = "321"[i]
        intro = min(1.0, max(0.0, (t - (CD_T0 - 0.15)) / 0.15))
        x0, y0 = self.ring_xy
        S2 = self.ring_a.shape[0]
        reg = fr[y0:y0 + S2, x0:x0 + S2]
        if self.count == "ring":
            p = 1.0 - min(1.0, max(0.0, ts / CD_STEP)) if t >= CD_T0 else 1.0
            a_tr = self.ring_a * (self.track_op * intro)
            reg[:] = reg * (1 - a_tr[..., None]) + self.track_col * a_tr[..., None]
            act = self.ring_a * torch.clamp((p - self.ring_ang) * 300, 0, 1) * intro
            reg[:] = reg * (1 - act[..., None]) + self.ring_col * act[..., None]
        elif self.count == "disk" and t >= CD_T0:
            s = _pop(ts, 0.2, 0.55)
            da = self.disk_a
            if abs(s - 1) > 1e-3:
                da = F.interpolate(da[None, None].float(), scale_factor=s, mode="bilinear", align_corners=False)[0, 0].half()
                n = da.shape[0]
                if n >= S2:
                    o = (n - S2) // 2
                    da = da[o:o + S2, o:o + S2]
                else:
                    o = (S2 - n) // 2
                    da = F.pad(da, (o, S2 - n - o, o, S2 - n - o))
            reg[:] = reg * (1 - da[..., None]) + self.ring_col * da[..., None]
        if t < CD_T0:
            return fr
        s = _pop(ts, 0.16, 0.7 if self.count != "disk" else 0.8)
        fade = 1.0 if i == 2 or ts < CD_STEP - 0.08 else max(0.0, (CD_STEP - ts) / 0.08)
        put(fr, self.nums[lab], scale=s, alpha=fade)
        if self.count == "dots":
            for j in range(3):
                lit = j < 3 - i
                cx = W / 2 + (j - 1) * 64
                al = 1.0 if lit else 0.28
                sc = 1.0
                if j == 3 - i and ts < 0.2:          # только что погасла — сжимается
                    sc = 1.0 - 0.35 * ts / 0.2
                    al = 1.0 - 0.72 * ts / 0.2
                g = _spr_cached(self, "dot", self.cd_dot)
                put(fr, g, dx=cx - 20 - g.x, dy=self.dots_y - 20 - g.y, scale=sc * (0.6 if not lit and j != 3 - i else 1.0), alpha=al)
        return fr

    def _card_frame(self, t: float) -> torch.Tensor:
        fr = self.bg.clone()
        s = 1.0 + 0.07 * (1 - _ease(t / 0.3))                       # крючок виден с первого кадра, «садится»
        put(fr, self.head, scale=s)
        kc = _ease((t - 0.18) / 0.3)
        put(fr, self.card, dy=70 * (1 - kc), alpha=kc)
        return self._draw_count(fr, t)

    def pre_s(self, P):
        return PRE_S

    def pre_frames(self, P):
        if not self._pre:
            self._build_pre()
        n = int(round(PRE_S * FPS))
        M = int(round(TR_S * FPS))                                      # кадров улёта; последний — карточки уже нет
        card = None
        for f in range(n):
            t = f / FPS
            if f < n - M:
                yield self._card_frame(t)
                continue
            m = f - (n - M)
            card = card if card is not None else self._card_frame(t)
            acc = torch.zeros_like(card)
            sub = 16
            for j in range(sub):                                        # размытие в движении: среднее сдвигов за кадр
                k = min(1.0, (m + 0.5 + j / sub) / M)
                sh = int(round((H + 120) * k * k))
                out = self.egor0.clone()
                if sh < H:
                    out[:H - sh] = card[sh:]
                acc += out
            yield acc / sub
        torch.cuda.empty_cache()

    # ---------- плашка в основе ----------
    def _build_band(self):
        D = self.D
        boxes = []
        # «Ваша версия?» + пузырь с точками
        f = font("display-bold", 57)
        tw = f.getlength(self.ask)
        ph, bw, bh = 102, 120, 58
        pw = int(44 + tw + 24 + bw + 22)
        pad = 24
        img = Image.new("RGBA", ((pw + 2 * pad) * SS, (ph + 2 * pad) * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((pad * SS, pad * SS, (pad + pw) * SS, (pad + ph) * SS), radius=ph // 2 * SS, fill=D["pill"])
        bx = pad + pw - 22 - bw
        by = pad + (ph - bh) // 2
        bub = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(bub).rounded_rectangle((bx * SS, by * SS, (bx + bw) * SS, (by + bh) * SS), radius=bh // 2 * SS, fill=D["bubble"])
        img.alpha_composite(bub)
        img = img.resize((pw + 2 * pad, ph + 2 * pad), Image.LANCZOS)
        img = _shadow(img, 12, 0.35, (0, 6))
        d = ImageDraw.Draw(img)
        asc, desc = f.getmetrics()
        tx, ty = pad + 44, pad + (ph - (asc + desc)) / 2 + 2
        d.text((tx, ty), self.ask, font=f, fill=D["pill_txt"])
        tbb = d.textbbox((tx, ty), self.ask, font=f)
        self.ask_spr = Spr(img, (W - img.width) / 2, BAND_CY - img.height / 2)
        boxes.append((int(self.ask_spr.x + tbb[0]), int(self.ask_spr.y + tbb[1]), int(self.ask_spr.x + tbb[2]), int(self.ask_spr.y + tbb[3])))
        boxes.append((int(self.ask_spr.x + pad), int(self.ask_spr.y + pad), int(self.ask_spr.x + pad + pw), int(self.ask_spr.y + pad + ph)))
        dot = Image.new("RGBA", (16 * SS, 16 * SS), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((0, 0, 16 * SS - 1, 16 * SS - 1), fill=D["dots"])
        self.dot_spr = Spr(dot.resize((16, 16), Image.LANCZOS), 0, 0)
        self.dot_x = [self.ask_spr.x + bx + bw / 2 + (j - 1) * 30 - 8 for j in range(3)]
        self.dot_y = self.ask_spr.y + by + bh / 2 - 8

        # «Совпало? / Пишите в комментариях»
        f1, f2 = font("display-heavy", 55), font("display-bold", 41)
        w1, w2 = f1.getlength(self.done[0]), f2.getlength(self.done[1])
        pw2, ph2 = int(max(w1, w2) + 2 * 46), 128
        img = Image.new("RGBA", ((pw2 + 2 * pad) * SS, (ph2 + 2 * pad) * SS), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((pad * SS, pad * SS, (pad + pw2) * SS, (pad + ph2) * SS), radius=36 * SS, fill=D["pill"])
        img = img.resize((pw2 + 2 * pad, ph2 + 2 * pad), Image.LANCZOS)
        img = _shadow(img, 12, 0.35, (0, 6))
        d = ImageDraw.Draw(img)
        y1 = pad + 11
        d.text((pad + (pw2 - w1) / 2, y1), self.done[0], font=f1, fill=D["pill_acc"])
        b1 = d.textbbox((pad + (pw2 - w1) / 2, y1), self.done[0], font=f1)
        y2 = pad + 11 + 62
        d.text((pad + (pw2 - w2) / 2, y2), self.done[1], font=f2, fill=D["pill_txt"])
        b2 = d.textbbox((pad + (pw2 - w2) / 2, y2), self.done[1], font=f2)
        self.done_spr = Spr(img, (W - img.width) / 2, BAND_CY - img.height / 2)
        for bb in (b1, b2):
            boxes.append((int(self.done_spr.x + bb[0]), int(self.done_spr.y + bb[1]), int(self.done_spr.x + bb[2]), int(self.done_spr.y + bb[3])))
        boxes.append((int(self.done_spr.x + pad), int(self.done_spr.y + pad), int(self.done_spr.x + pad + pw2), int(self.done_spr.y + pad + ph2)))
        for b in boxes:
            bad = check_box(W, H, b)
            assert not bad, f"плашка вне безопасной зоны {b}: {bad}"
        self.boxes_band = boxes
        self._band = True

    def overlay(self, t: float, fr: torch.Tensor, P) -> torch.Tensor:
        a0, b0, c0 = P.t_find + 1.25, P.t_full, P.t_out
        if t < a0 or t > c0 + 0.3:
            return fr
        if not self._band:
            self._build_band()
        if t < b0 + 0.07:
            ta = t - a0
            s = _pop(ta, 0.24, 0.6)
            al = min(1.0, ta / 0.1)
            if t > b0:                                   # смена: «Ваша версия?» сжимается и гаснет
                k = (t - b0) / 0.07
                s, al = s * (1 - 0.15 * k), al * (1 - k)
            put(fr, self.ask_spr, scale=s, alpha=al)
            if s > 0.97 and t <= b0:
                for j in range(3):                       # «думающие» точки: волна по очереди
                    ph = (ta * 2.4 - j * 0.22) % 1.0
                    bob = math.sin(math.pi * min(1.0, ph / 0.45)) if ph < 0.45 else 0.0
                    put(fr, self.dot_spr, dx=self.dot_x[j], dy=self.dot_y - 9 * bob, alpha=al * (0.45 + 0.55 * bob))
        if t >= b0:
            tb = t - b0
            s = _pop(tb, 0.24, 0.7, over=0.04)
            dy, al = 0.0, min(1.0, tb / 0.06)
            if t > c0:                                   # улетает вместе с телефоном (та же кривая, что у телефона в основе) и гаснет
                k = (t - c0) / 0.3
                dy = (-core.DH - 200 - P.top) * k * k
                al *= max(0.0, 1 - k / 0.3)
            put(fr, self.done_spr, dy=dy, scale=s, alpha=al)
        return fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        rnd = np.random.default_rng(self.v + 7)
        off = P.off
        ev = [(0.0, core.sfx("pop", rnd) * 0.7),
              (0.2, core.sfx("whoosh", rnd) * 0.35)]
        for i in range(3):
            ev.append((CD_T0 + i * CD_STEP, _tick(rnd, hi=(i == 2))))
        ev.append((PRE_S - TR_S - 0.12, core.sfx("whoosh", rnd) * 0.9))
        ev.append((off + P.t_find + 1.25, core.sfx("pop", rnd) * 0.55))
        ev.append((off + P.t_full, core.sfx("pop", rnd) * 0.9))
        return ev


# ---------- мелочи ----------
def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _pop(t: float, dur: float, s0: float, over: float = 0.06) -> float:
    """Масштаб «поп»: s0 → 1+over → 1 за dur."""
    if t >= dur:
        return 1.0
    if t <= 0:
        return s0
    k = t / dur
    if k < 0.6:
        return s0 + (1 + over - s0) * _ease(k / 0.6)
    return 1 + over * (1 - _ease((k - 0.6) / 0.4))


def _tick(rnd: np.random.Generator, hi: bool = False) -> np.ndarray:
    """Тик отсчёта: щелчок + короткий деревянный тон (последний — выше)."""
    n = int(0.11 * SR)
    t = np.arange(n) / SR
    f = 2350.0 if hi else 1650.0
    x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 60) * 0.34 + np.sin(2 * np.pi * f * 1.5 * t) * np.exp(-t * 110) * 0.12
         + np.sin(2 * np.pi * 420 * t) * np.exp(-t * 80) * 0.18 + rnd.standard_normal(n) * np.exp(-t * 700) * 0.22)
    return np.stack([x, x], 1).astype(np.float32)


_SPR_CACHE: dict = {}


def _spr_cached(h: Hooks, key: str, img: Image.Image) -> Spr:
    k = (id(h), key)
    if k not in _SPR_CACHE:
        _SPR_CACHE[k] = Spr(img, 0, 0)
    return _SPR_CACHE[k]


# ---------- лист проверки дизайна без рендера ----------
def preview(out: Path, variants: list[int], q_idx: int = 4):
    import json
    from core.safe_zones import draw_overlay
    ans = json.loads((ROOT / "output/_work/es_ya/test_answers.json").read_text(encoding="utf-8"))
    a = ans[q_idx]

    class _P:  # тайминги основы для плашек
        t_find, t_full, t_out, top, off = 10.0, 14.0, 17.0, 336, PRE_S

    tiles = []
    for v in variants:
        h = Hooks(a, v)
        h._build_pre()
        frames = list(h.pre_frames(_P))
        row = []
        for f in (0, 20, 60, 88, 93):
            row.append(Image.fromarray(frames[f].clamp(0, 255).byte().cpu().numpy()))
        dark = (h.egor0 * 0.35).clone()
        row.append(Image.fromarray(h.overlay(11.6, dark.clone(), _P).clamp(0, 255).byte().cpu().numpy()))
        row.append(Image.fromarray(h.overlay(14.6, dark.clone(), _P).clamp(0, 255).byte().cpu().numpy()))
        row[2] = draw_overlay(row[2])
        tiles.append((h.describe(), row))
        print(h.describe())
    tw, th = 216, 384
    sheet = Image.new("RGB", (tw * 7, (th + 30) * len(tiles)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for r, (desc, row) in enumerate(tiles):
        d.text((6, r * (th + 30) + 6), desc, font=font("text-regular", 16), fill=(230, 230, 230))
        for c, im in enumerate(row):
            sheet.paste(im.resize((tw, th), Image.LANCZOS), (c * tw, r * (th + 30) + 30))
    sheet.save(out, quality=88)
    print(out)


if __name__ == "__main__":
    import sys
    if "--preview" in sys.argv:
        rest = [x for x in sys.argv[sys.argv.index("--preview") + 1:]]
        out = Path(rest[0]) if rest and not rest[0].isdigit() else ROOT / "output/_work/es_ya/tests/5_guess_designs.jpg"
        vs = [int(x) for x in rest if x.isdigit()] or [0, 1, 2, 3, 4, 5]
        preview(out, vs)
