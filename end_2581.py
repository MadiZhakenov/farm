#!/usr/bin/env python3
"""POST-2581 Nextale — концовка «сайт на телефоне» (юзер 23.12: «не тайп в браузер, а как-то красиво сам сайт показать»).

Последний кадр серии уменьшается в экран iPhone → в Safari открывается nextale.com/watch (настоящий сайт, снят
Playwright: output/_work/2581/cap) → плавная прокрутка до полки сериалов → нажатие на постер → страница сериала →
нажатие «Watch ep 1 free». Сверху текст «… nextale.com/watch». Всё — torch на видеокарте (кадр = тензор 3×H×W half).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
CAP = ROOT / "output" / "_work" / "2581" / "cap"
INTER = ROOT / "fonts" / "inter"
W, H, FPS = 1080, 1920, 30
CSS_W, CSS_H, DPR = 393, 852, 3
STATUS, BAR = 54, 50                    # css: строка состояния iPhone, адресная строка Safari (сверху)
END_N = 136 if __import__("os").environ.get("MODE_2581", "find") == "find" else 120   # 4,5 с / 4 с
URL_BAR = "nextale.com/watch"          # клиент 24.12: «заменить ссылку в поисковой строке» → nextale.com/watch
T_TAP, T_TAP2 = 88, 118                 # нажатия: постер, «Watch ep 1 free»


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def out3(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def inout3(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _t(im: Image.Image, dev) -> torch.Tensor:
    a = torch.from_numpy(np.asarray(im.convert("RGBA")).copy()).to(dev).permute(2, 0, 1).half() / 255.0
    return a


def _font(name: str, px: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(INTER / f"Inter-{name}.ttf"), max(6, round(px)))


class Site:
    """Снимки сайта (один раз на процесс) → под нужную ширину экрана (кэш по ширине)."""

    def __init__(self, dev):
        self.dev = dev
        self.meta = json.loads((CAP / "meta.json").read_text(encoding="utf-8"))
        self.home = Image.open(CAP / "home_page.png").convert("RGB")
        self.top = Image.open(CAP / "home_top.png").convert("RGB")
        self.heroes = [Image.open(p).convert("RGB") for p in sorted(CAP.glob("hero_*.png"))]
        hb = self.meta["bars"]
        self.hdr_h = hb["header"]["height"]
        self.nav_y, self.nav_h = hb["nav"]["y"], hb["nav"]["height"]
        self.series = {int(k): v for k, v in self.meta["series"].items()}
        self.href2k = {v["href"]: k for k, v in self.series.items()}
        self.extra = self.meta.get("extra", {})               # наши сериалы на сайте: wof, sm (+ Originals)
        self.t10 = self.meta.get("top10")                     # полка «Top 10 this week» (прокрутка вбок)
        for o, e in self.extra.items():
            if (CAP / f"ser_{o}_top.png").exists():
                self.href2k.setdefault(e["href"], o)
        own = self.meta.get("own", {})                        # наши сериалы на сайте (страница Originals + страницы сериалов)
        self.own_series = own.get("series", {})
        self.chip = own.get("chip")
        self.orig = own.get("orig")
        self._cache: dict = {}

    def own_poster(self, own: str) -> dict:
        href = self.extra[own]["href"]
        tail = href.rsplit("/", 1)[-1][-8:]
        return next(l for l in self.meta["home_links"] if l["href"].endswith(tail) and abs(l["y"] - self.t10["y"]) < 5)

    def posters(self, section: str) -> list[dict]:
        """Постеры полки (ссылки на сериалы, у которых снята страница), по порядку слева направо."""
        secs = sorted(self.meta["home_sections"], key=lambda s: s["y"])
        s = next(x for x in secs if x["t"].lower().startswith(section.lower()))
        nxt = min([x["y"] for x in secs if x["y"] > s["y"] + 5] or [s["y"] + 400])
        ps = [l for l in self.meta["home_links"] if s["y"] < l["y"] < nxt and l["href"] in self.href2k
              and l["w"] > 60 and l["x"] + l["w"] <= CSS_W + 1]
        return sorted(ps, key=lambda l: l["x"]), s["y"]

    def scaled(self, sw: int, hero: int):
        # find/direct (2581 с 24.12): главная, обложки, полки не нужны — кэш по размеру телефона и только страницы
        # Originals/сериалов (раньше (sw, hero) × все страницы копились в видеопамяти до ~2 ГБ на процесс)
        lite = __import__("os").environ.get("SITE_LITE", "1") == "1"
        key = (sw, 0 if lite else hero)
        if key in self._cache:
            return self._cache[key]
        k = sw / (CSS_W * DPR)
        sz = lambda im: im.resize((sw, max(1, round(im.height * k))), Image.LANCZOS)  # noqa: E731
        if lite:
            val = dict(home=None, hdr=None, nav=None, ser={}, serx={}, t10=None, k=k * DPR)
            self._own_pages(val, sz)
            self._cache[key] = val
            return val
        home = self.home.copy()
        hcut = round((self.nav_y - 4) * DPR)                # первый экран со своим слайдом обложки (без нижнего меню)
        home.paste(self.heroes[hero % len(self.heroes)].crop((0, 0, CSS_W * DPR, hcut)), (0, 0))
        hdr = self.top.crop((0, 0, CSS_W * DPR, round(self.hdr_h * DPR)))
        nav = self.top.crop((0, round(self.nav_y * DPR), CSS_W * DPR, round((self.nav_y + self.nav_h) * DPR)))
        sz = lambda im: im.resize((sw, max(1, round(im.height * k))), Image.LANCZOS)  # noqa: E731
        ser = {}
        for i in self.series:
            p = CAP / f"ser_{i}_top.png"
            if p.exists():
                ser[i] = _t(sz(Image.open(p).convert("RGB")), self.dev)[:3]
        serx = {o: _t(sz(Image.open(CAP / f"ser_{o}_top.png").convert("RGB")), self.dev)[:3]
                for o in self.extra if (CAP / f"ser_{o}_top.png").exists()}
        t10 = None
        if self.t10:                                           # полоса полки во всю длину: склейка снимков по scrollLeft
            tw, th = round(self.t10["sw"] * DPR), round(self.t10["h"] * DPR)
            wide = Image.new("RGB", (tw, th), (10, 8, 18))
            for i, sl in enumerate(self.t10["strips"]):
                pth = CAP / f"top10_{i}.png"
                if pth.exists():
                    wide.paste(Image.open(pth).convert("RGB"), (round(sl * DPR), 0))
            t10 = _t(wide.resize((max(1, round(tw * k)), max(1, round(th * k))), Image.LANCZOS), self.dev)[:3]
        val = dict(home=_t(sz(home), self.dev)[:3], hdr=_t(sz(hdr), self.dev)[:3], nav=_t(sz(nav), self.dev)[:3], ser=ser,
                   serx=serx, t10=t10, k=k * DPR)
        self._own_pages(val, sz)
        self._cache[key] = val
        return val

    def _own_pages(self, val: dict, sz) -> None:
        if self.orig:                                          # страница «Nextale Originals» целиком + её шапка/меню
            ot = Image.open(CAP / "orig_top.png").convert("RGB")
            ob = self.orig["bars"]
            val["orig"] = _t(sz(Image.open(CAP / "orig_page.png").convert("RGB")), self.dev)[:3]
            val["ohdr"] = _t(sz(ot.crop((0, 0, CSS_W * DPR, round(ob["header"]["height"] * DPR)))), self.dev)[:3]
            val["onav"] = _t(sz(ot.crop((0, round(ob["nav"]["y"] * DPR), CSS_W * DPR,
                                          round((ob["nav"]["y"] + ob["nav"]["height"]) * DPR)))), self.dev)[:3]
            val["own"] = {o: _t(sz(Image.open(CAP / f"own_{o}_top.png").convert("RGB")), self.dev)[:3]
                          for o in self.own_series if (CAP / f"own_{o}_top.png").exists()}
            at = Image.open(CAP / "own_alpha_top.png").convert("RGB")   # нижнее меню на странице сериала
            val["snav"] = _t(sz(at.crop((0, round(ob["nav"]["y"] * DPR), CSS_W * DPR,
                                         round((ob["nav"]["y"] + ob["nav"]["height"]) * DPR)))), self.dev)[:3]
            if (CAP / "own_alpha_page.png").exists():                     # Alpha: страница целиком (до списка серий)
                val["alpha_full"] = _t(sz(Image.open(CAP / "own_alpha_page.png").convert("RGB")), self.dev)[:3]


def _safari_ui(sw: int, sh: int, clock: str, load: float) -> Image.Image:
    """Строка состояния + адресная строка Safari сверху (тёмная тема, как у сайта) + полоска дома — RGBA во весь экран."""
    s = sw / CSS_W
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, sw, round((STATUS + BAR) * s)), fill=(10, 8, 18, 255))
    f = _font("SemiBold", 16.5 * s)
    d.text((round(52 * s), round(29 * s)), clock, font=f, fill=(255, 255, 255, 255), anchor="mm")
    x0, yb = round(300 * s), round(35 * s)                     # связь: 4 столбика
    for i in range(4):
        h = (4 + i * 2.6) * s
        d.rounded_rectangle((x0 + i * 4.6 * s, yb - h, x0 + i * 4.6 * s + 3.2 * s, yb), radius=0.8 * s, fill=(255, 255, 255, 255))
    cx, cy = 333 * s, 35.5 * s                                 # wi-fi: три дуги
    for r in (11.5, 7.6, 3.6):
        d.pieslice((cx - r * s, cy - r * s, cx + r * s, cy + r * s), 225, 315, fill=(255, 255, 255, 255))
        rr = r - 2.3
        if rr > 0:
            d.pieslice((cx - rr * s, cy - rr * s, cx + rr * s, cy + rr * s), 225, 315, fill=(10, 8, 18, 255))
    bx = 350 * s                                               # батарея
    d.rounded_rectangle((bx, 23.5 * s, bx + 25 * s, 35.5 * s), radius=3.6 * s, outline=(255, 255, 255, 150), width=max(1, round(1.1 * s)))
    d.rounded_rectangle((bx + 2 * s, 25.5 * s, bx + 19 * s, 33.5 * s), radius=2 * s, fill=(255, 255, 255, 255))
    d.rounded_rectangle((bx + 26.2 * s, 27.5 * s, bx + 27.8 * s, 31.5 * s), radius=0.8 * s, fill=(255, 255, 255, 150))
    py0, py1 = (STATUS + 3) * s, (STATUS + BAR - 7) * s       # адресная строка
    d.rounded_rectangle((12 * s, py0, sw - 12 * s, py1), radius=12 * s, fill=(44, 42, 52, 255))
    fa = _font("Medium", 15 * s)
    d.text((round(34 * s), round((py0 + py1) / 2)), "aA", font=_font("SemiBold", 14 * s), fill=(255, 255, 255, 255), anchor="mm")
    d.text((sw / 2 + 6 * s, round((py0 + py1) / 2)), URL_BAR, font=_font("Medium", 16.5 * s), fill=(255, 255, 255, 255), anchor="mm")
    lx, ly = sw / 2 + 6 * s - d.textlength(URL_BAR, font=_font("Medium", 16.5 * s)) / 2 - 12 * s, (py0 + py1) / 2   # замок
    d.rounded_rectangle((lx - 4.5 * s, ly - 1.5 * s, lx + 4.5 * s, ly + 6 * s), radius=1.4 * s, fill=(235, 235, 240, 255))
    d.arc((lx - 3.2 * s, ly - 7.5 * s, lx + 3.2 * s, ly + 1.5 * s), 180, 360, fill=(235, 235, 240, 255), width=max(1, round(1.5 * s)))
    rx, ry, rr = sw - 34 * s, (py0 + py1) / 2, 7 * s            # обновить
    d.arc((rx - rr, ry - rr, rx + rr, ry + rr), 300, 240 + 360, fill=(255, 255, 255, 255), width=max(1, round(1.8 * s)))
    d.polygon([(rx + rr * 0.35, ry - rr - 3 * s), (rx + rr * 0.35 + 4.5 * s, ry - rr), (rx + rr * 0.35, ry - rr + 3 * s)], fill=(255, 255, 255, 255))
    del fa
    if 0 < load < 1:                                           # синяя полоска загрузки под строкой
        d.rectangle((0, py1 + 4 * s, sw * load, py1 + 6.5 * s), fill=(10, 132, 255, 255))
    d.rounded_rectangle((sw / 2 - 67 * s, sh - 9 * s, sw / 2 + 67 * s, sh - 4 * s), radius=2.5 * s, fill=(255, 255, 255, 235))
    return im


def _phone_frame(sw: int, sh: int, rad: float) -> tuple[Image.Image, Image.Image, int]:
    """Корпус iPhone (RGBA) и маска экрана; bez — толщина рамки."""
    bez = round(sw * 0.042)
    pw, ph = sw + 2 * bez, sh + 2 * bez
    im = Image.new("RGBA", (pw + 8, ph + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 4 + pw, 4 + ph), radius=rad + bez, fill=(58, 58, 64, 255))         # металл
    d.rounded_rectangle((6, 6, 2 + pw, 2 + ph), radius=rad + bez - 2, fill=(14, 14, 16, 255))     # рамка
    for (y, h) in ((0.20, 0.06), (0.29, 0.10), (0.42, 0.10)):                                    # кнопки слева
        d.rounded_rectangle((0, 4 + ph * y, 6, 4 + ph * (y + h)), radius=3, fill=(48, 48, 54, 255))
    d.rounded_rectangle((pw + 2, 4 + ph * 0.32, pw + 8, 4 + ph * 0.46), radius=3, fill=(48, 48, 54, 255))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((4 + bez, 4 + bez, 4 + bez + sw, 4 + bez + sh), radius=rad, fill=255)
    im.putalpha(Image.fromarray(np.maximum(np.asarray(im.getchannel("A")) - np.asarray(mask), 0).astype(np.uint8)))
    isl = Image.new("RGBA", im.size, (0, 0, 0, 0))                                               # «остров»
    s = sw / CSS_W
    ImageDraw.Draw(isl).rounded_rectangle((im.width / 2 - 62 * s, 4 + bez + 11 * s, im.width / 2 + 62 * s, 4 + bez + 47 * s),
                                          radius=18 * s, fill=(0, 0, 0, 255))
    im = Image.alpha_composite(im, isl)
    return im, mask, bez + 4


def timeline(v: dict) -> dict:
    """Кадры концовки: прокрутка вниз, (вбок по полке), нажатие, переход на страницу сериала, нажатие «Watch ep 1».
    mode "orig": главная → чип «Originals» → страница Originals → прокрутка до постера сериала → его страница → «Watch ep 1».
    mode "direct": сразу страница сериала (его нет среди Originals) → «Watch ep 1»."""
    if v.get("mode") == "orig":
        c = v.get("chip_t", 32)
        return dict(chip=c, p0=c + 6, p1=c + 18, s0=c + 22, s1=c + 52, tap=c + 56, q0=c + 63, q1=c + 75, tap2=c + 88)
    if v.get("mode") == "find":                         # сразу страница Originals → прокрутка, сериал по центру → нажатие
        c = v.get("chip_t", 32) - 30
        return dict(chip=-99, p0=-2, p1=-1, s0=24 + c, s1=62 + c, tap=72 + c, q0=81 + c, q1=93 + c, tap2=106 + c)
    if v.get("mode") == "direct":                       # ссылка сразу на страницу сериала → нажатие «Watch ep 1 free»
        c = v.get("chip_t", 32)
        return dict(chip=-99, tap=-99, tap2=c + 22)
    if v.get("own"):
        return dict(s0=34, s1=62, w0=64, w1=88, tap=90, p0=98, p1=110, tap2=120)
    return dict(s0=40, s1=86, w0=0, w1=1, tap=T_TAP, p0=96, p1=108, tap2=T_TAP2)


class Ending:
    """Кадры концовки для одного ролика. v — параметры варианта (plan): hero, section, poster, sw, rot, clock, text."""

    def __init__(self, site: Site, last: torch.Tensor, v: dict, fonts: dict):
        self.site, self.dev, self.v = site, site.dev, v
        self.sw = v["sw"]
        self.sh = round(self.sw * CSS_H / CSS_W)
        self.s = self.sw / CSS_W
        S = site.scaled(self.sw, v["hero"])
        self.S = S
        rad = 47 * self.s
        frame, mask, off = _phone_frame(self.sw, self.sh, rad)
        self.frame = _t(frame, self.dev)
        self.mask = torch.from_numpy(np.asarray(mask.crop((off, off, off + self.sw, off + self.sh)), np.float32) / 255).to(self.dev).half()
        self.off = off
        self.px = (W - frame.width) // 2
        self.py = v.get("py", 520)
        self.ui = [_t(_safari_ui(self.sw, self.sh, v["clock"], q), self.dev) for q in (0.0, 0.3, 0.6, 0.85)]
        self.ui_done = _t(_safari_ui(self.sw, self.sh, v["clock"], 1.0), self.dev)
        # фон: последний кадр, сильно размыт и затемнён
        sm = F.interpolate(last[None].float(), size=(H // 8, W // 8), mode="area")
        for _ in range(3):
            sm = F.avg_pool2d(sm, 9, stride=1, padding=4)
        self.bg = (F.interpolate(sm, size=(H, W), mode="bilinear", align_corners=False)[0] * 0.42).half()
        self.last = last
        vh = CSS_H - STATUS - BAR                                # высота видимой страницы (css)
        self.vh = vh
        hmax = site.meta["home_h"] - vh
        self.own = v.get("own")
        self.mode = v.get("mode")
        self.tl = timeline(v)
        self.swipe = 0.0
        if self.mode in ("orig", "direct", "find"):              # наш сериал: его настоящая страница на сайте
            e = site.own_series[self.own]
            self.ser = S["own"][self.own]
            self.play = e.get("play")
            if self.mode in ("orig", "find"):
                o = site.orig
                p = e["orig"]
                self.poster = p
                hdr_h, nav_h = o["bars"]["header"]["height"], o["bars"]["nav"]["height"]
                mid = hdr_h + (vh - nav_h - hdr_h) / 2
                self.oscroll = max(0.0, min(o["h"] - vh, p["y"] + p["h"] / 2 - mid + v.get("pad", 0)))
            sec_y = 0
        elif self.own:                                             # сериал из ролика есть на сайте: «Top 10» → вбок → он
            t10 = site.t10
            pp = site.own_poster(self.own)
            cx = pp["x"] - t10["x"]                              # x постера внутри полки
            self.swipe = max(0.0, min(t10["sw"] - t10["w"], cx - 120))
            self.poster = dict(pp, x=pp["x"] - self.swipe)
            self.ser = S["serx"][self.own]
            self.play = site.extra[self.own].get("play")
            sec_y = next(x["y"] for x in site.meta["home_sections"] if x["t"].startswith("Top 10"))
        else:
            posters, sec_y = site.posters(v["section"])
            self.poster = posters[min(v["poster"], len(posters) - 1)]
            sk = site.href2k[self.poster["href"]]
            if isinstance(sk, str):
                self.ser, self.play = S["serx"][sk], site.extra[sk].get("play")
            else:
                self.ser, self.play = S["ser"][sk], site.series[sk].get("play")
        # прокрутка: полка — под шапкой сайта, с запасом сверху; постер — в видимой части
        self.scroll_to = max(0.0, min(hmax, sec_y - site.hdr_h - v.get("pad", 14)))
        self.text = fonts.get("text")
        self.n = END_N

    # ---------- экран ----------
    def _page(self, scroll_css: float, sw_off: float = 0.0) -> torch.Tensor:
        """Видимая часть главной под адресной строкой: страница с прокруткой + шапка сайта + нижнее меню."""
        S, s = self.S, self.s
        top = round((STATUS + BAR) * s)
        hgt = self.sh - top
        y0 = round(scroll_css * s)
        home = S["home"]
        pg = home[:, y0:y0 + hgt, :]
        if pg.shape[1] < hgt:
            pg = torch.cat([pg, home[:, -1:, :].expand(-1, hgt - pg.shape[1], -1)], 1)
        pg = pg.clone()
        if sw_off and S["t10"] is not None:                     # полка Top 10 прокручена вбок
            t10, k = self.site.t10, s
            ry0 = round((t10["y"] - scroll_css) * k)
            band = S["t10"]
            x0 = round(t10["x"] * k)
            wv = round(t10["w"] * k)
            off = round(sw_off * k)
            seg = band[:, :, off:off + wv]
            y_a, y_b = max(0, ry0), min(hgt, ry0 + band.shape[1])
            if y_b > y_a:
                pg[:, y_a:y_b, x0:x0 + seg.shape[2]] = seg[:, y_a - ry0:y_b - ry0]
        hd = S["hdr"]
        pg[:, :hd.shape[1]] = hd
        nv = S["nav"]
        pg[:, hgt - nv.shape[1]:] = nv
        return pg

    def _page_of(self, full: torch.Tensor, hdr: torch.Tensor, nav: torch.Tensor, scroll_css: float) -> torch.Tensor:
        """Видимая часть любой страницы сайта: прокрутка + липкая шапка + нижнее меню."""
        s = self.s
        hgt = self.sh - round((STATUS + BAR) * s)
        y0 = round(scroll_css * s)
        pg = full[:, y0:y0 + hgt, :]
        if pg.shape[1] < hgt:
            pg = torch.cat([pg, full[:, -1:, :].expand(-1, hgt - pg.shape[1], -1)], 1)
        pg = pg.clone()
        pg[:, :hdr.shape[1]] = hdr
        pg[:, hgt - nav.shape[1]:] = nav
        return pg

    @staticmethod
    def _push(old: torch.Tensor, new: torch.Tensor, k: float) -> torch.Tensor:
        """Переход iOS: новая страница въезжает справа, старая уходит влево на 30 % и темнеет."""
        w = old.shape[2]
        dx_new, dx_old = round(w * (1 - k)), round(w * 0.3 * k)
        canvas = old * (1 - 0.35 * k)
        canvas = torch.cat([canvas[:, :, dx_old:], canvas[:, :, -1:].expand(-1, -1, dx_old)], 2) if dx_old else canvas
        if dx_new < w:
            canvas = canvas.clone()
            canvas[:, :, dx_new:] = new[:, :, :w - dx_new]
        return canvas

    def _spot(self, pg: torch.Tensor, r: dict, scroll: float, a: float) -> None:
        """Подсветка найденного сериала: страница вокруг затемняется, вокруг постера — тонкая белая рамка."""
        if a <= 0:
            return
        s = self.s
        x0, x1 = r["x"] * s, (r["x"] + r["w"]) * s
        y0, y1 = (r["y"] - scroll) * s, (r["y"] - scroll + r["h"]) * s
        rad = 10 * s
        yy = torch.arange(pg.shape[1], device=self.dev, dtype=torch.float32)[:, None]
        xx = torch.arange(pg.shape[2], device=self.dev, dtype=torch.float32)[None, :]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        qx = ((xx - cx).abs() - ((x1 - x0) / 2 - rad)).clamp(min=0)
        qy = ((yy - cy).abs() - ((y1 - y0) / 2 - rad)).clamp(min=0)
        d = (qx ** 2 + qy ** 2).sqrt() - rad                        # расстояние до скруглённого прямоугольника постера
        out = (d / 1.5).clamp(0, 1)
        ring = (1 - ((d - 3 * s).abs() / (1.2 * s)).clamp(0, 1))      # рамка на 3 css от постера
        dim = (1 - 0.62 * a * out).half()
        pg.mul_(dim[None])
        rr = (ring * 0.95 * a).half()[None]
        pg.mul_(1 - rr).add_(rr)

    def _press(self, pg: torch.Tensor, r: dict, scroll: float, f: int, t: int) -> None:
        """Нажатый элемент чуть темнеет (8 кадров)."""
        if t <= f < t + 8:
            s = self.s
            y0, y1 = round((r["y"] - scroll) * s), round((r["y"] - scroll + r["h"]) * s)
            x0, x1 = round(r["x"] * s), round((r["x"] + r["w"]) * s)
            pg[:, max(0, y0):max(0, y1), max(0, x0):max(0, x1)] *= 0.82

    def _screen_own(self, f: int) -> torch.Tensor:
        """Экран для нашего сериала: Originals → постер → страница сериала (или сразу страница)."""
        S, T, s = self.S, self.tl, self.s
        top = round((STATUS + BAR) * s)
        scr = torch.zeros(3, self.sh, self.sw, device=self.dev, dtype=torch.float16)
        home = lambda: self._page(0.0)                                                   # noqa: E731
        orig = lambda sc: self._page_of(S["orig"], S["ohdr"], S["onav"], sc)             # noqa: E731
        taps = []
        if self.mode == "direct":
            pg = self._ser().clone()
        elif f < T["p0"]:
            pg = home()
            self._press(pg, self.site.chip, 0.0, f, T["chip"])
            c = self.site.chip
            taps.append((c["x"] + c["w"] / 2, c["y"] + c["h"] / 2, T["chip"]))
        elif f < T["p1"]:
            pg = self._push(home(), orig(0.0), out3((f - T["p0"]) / (T["p1"] - T["p0"])))
        elif f < T["q0"]:
            sc = self.oscroll * inout3((f - T["s0"]) / (T["s1"] - T["s0"]))
            pg = orig(sc)
            if self.mode == "find" and f >= T["s1"] - 4:          # нашли: всё вокруг постера гаснет, постер — в рамке
                self._spot(pg, self.poster, sc, ease((f - T["s1"] + 4) / 7))
            self._press(pg, self.poster, sc, f, T["tap"])
            p = self.poster
            taps.append((p["x"] + p["w"] / 2, p["y"] - sc + p["h"] * 0.45, T["tap"]))
        elif f < T["q1"]:
            pg = self._push(orig(self.oscroll), self._ser(), out3((f - T["q0"]) / (T["q1"] - T["q0"])))
        else:
            pg = self._ser().clone()
        if self.play and f >= T["tap2"] and (self.mode == "direct" or f >= T["q1"]):
            self._press(pg, self.play, 0.0, f, T["tap2"])
            pl = self.play
            taps.append((pl["x"] + pl["w"] / 2, pl["y"] + pl["h"] / 2, T["tap2"]))
        scr[:, top:] = pg
        for x, y, t in taps:
            if t <= f < t + 10:
                self._tap(scr, x, y, (f - t) / 10)
        ui = self.ui[min(3, max(0, (f - 10) // 3))] if f < 22 else self.ui_done
        a = ui[3:4]
        return scr * (1 - a) + ui[:3] * a

    def _ser(self) -> torch.Tensor:
        s = self.s
        top = round((STATUS + BAR) * s)
        hgt = self.sh - top
        sp = self.ser
        pg = sp[:, :hgt]
        if pg.shape[1] < hgt:
            pg = torch.cat([pg, sp[:, -1:].expand(-1, hgt - pg.shape[1], -1)], 1)
        return pg

    def _tap(self, scr: torch.Tensor, x_css: float, y_css: float, q: float) -> None:
        """Касание пальцем: полупрозрачный круг растёт и гаснет (q 0..1)."""
        s = self.s
        cx, cy = x_css * s, (y_css + STATUS + BAR) * s
        r = (20 + 18 * q) * s
        a = 0.42 * (1 - q) if q > 0.25 else 0.42
        yy, xx = torch.meshgrid(torch.arange(scr.shape[1], device=self.dev), torch.arange(scr.shape[2], device=self.dev), indexing="ij")
        d = ((xx - cx) ** 2 + (yy - cy) ** 2).sqrt()
        m = ((r - d).clamp(0, 2) / 2 * a).half()
        scr.mul_(1 - m).add_(m)

    def screen(self, f: int) -> torch.Tensor:
        """Экран телефона на кадре концовки f (3×sh×sw)."""
        if self.mode in ("orig", "direct", "find"):
            return self._screen_own(f)
        s = self.s
        top = round((STATUS + BAR) * s)
        scr = torch.zeros(3, self.sh, self.sw, device=self.dev, dtype=torch.float16)
        T = self.tl
        t_scroll0, t_scroll1, t_tap, t_push0, t_push1, t_tap2 = T["s0"], T["s1"], T["tap"], T["p0"], T["p1"], T["tap2"]
        if f < t_push0:
            if f < t_scroll0:
                sc = 0.0
            else:
                sc = self.scroll_to * inout3((f - t_scroll0) / (t_scroll1 - t_scroll0))
            swo = self.swipe * inout3((f - T["w0"]) / (T["w1"] - T["w0"])) if self.swipe else 0.0
            pg = self._page(sc, swo)
            if t_tap <= f < t_tap + 8:                         # нажатый постер чуть темнеет
                p = self.poster
                y0 = round((p["y"] - sc) * s)
                y1, x0, x1 = round(y0 + p["h"] * s), round(p["x"] * s), round((p["x"] + p["w"]) * s)
                pg[:, max(0, y0):max(0, y1), max(0, x0):x1] *= 0.86
            scr[:, top:] = pg
            if t_tap <= f < t_tap + 10:
                p = self.poster
                self._tap(scr, p["x"] + p["w"] / 2, p["y"] - sc + p["h"] * 0.45, (f - t_tap) / 10)
        else:
            k = out3((f - t_push0) / (t_push1 - t_push0))
            old = self._page(self.scroll_to, self.swipe)
            new = self._ser()
            w = self.sw
            dx_new = round(w * (1 - k))
            dx_old = round(w * 0.3 * k)
            canvas = old * (1 - 0.35 * k)
            canvas = torch.cat([canvas[:, :, dx_old:], canvas[:, :, -1:].expand(-1, -1, dx_old)], 2) if dx_old else canvas
            if dx_new < w:
                canvas = canvas.clone()
                canvas[:, :, dx_new:] = new[:, :, :w - dx_new]
            scr[:, top:] = canvas
            if self.play and f >= t_tap2:
                pl = self.play
                q = (f - t_tap2) / 10
                if q < 0.8:
                    y0, y1 = round(pl["y"] * s) + top, round((pl["y"] + pl["h"]) * s) + top
                    x0, x1 = round(pl["x"] * s), round((pl["x"] + pl["w"]) * s)
                    scr[:, y0:y1, x0:x1] *= 0.85
                if q < 1:
                    self._tap(scr, pl["x"] + pl["w"] / 2, pl["y"] + pl["h"] / 2, q)
        ui = self.ui[min(3, max(0, (f - 10) // 3))] if f < 22 else self.ui_done
        a = ui[3:4]
        scr = scr * (1 - a) + ui[:3] * a
        return scr

    # ---------- кадр ----------
    def frame_at(self, f: int) -> torch.Tensor:
        """Кадр концовки f (3×H×W half): уменьшение последнего кадра в экран → сайт в телефоне."""
        sw, sh = self.sw, self.sh
        sx0, sy0 = self.px + self.off, self.py + self.off           # экран в кадре
        k = out3(f / 14)                                            # 0..14: кадр серии «уходит» в экран
        out = self.bg.clone() if k >= 1 else self.last * (1 - k) + self.bg * k
        # что на экране
        if f < 12:
            src = self.last                                          # кадр серии в пропорции экрана
            cw = round(H * sw / sh)
            crop = src[:, :, (W - cw) // 2:(W - cw) // 2 + cw]
            content = F.interpolate(crop[None].float(), size=(sh, sw), mode="bilinear", align_corners=False)[0].half()
        elif f < 20:
            q = (f - 12) / 8
            cw = round(H * sw / sh)
            crop = self.last[:, :, (W - cw) // 2:(W - cw) // 2 + cw]
            a = F.interpolate(crop[None].float(), size=(sh, sw), mode="bilinear", align_corners=False)[0].half()
            content = a * (1 - q) + self.screen(f) * q
        else:
            content = self.screen(f)
        # прямоугольник экрана: от всего кадра к месту в телефоне
        x0 = sx0 * k
        y0 = sy0 * k
        ww = W + (sw - W) * k
        hh = H + (sh - H) * k
        if k < 1:
            sc = ww / sw                                            # масштаб: весь кадр → экран телефона
            cont = F.interpolate(content[None].float(), size=(max(2, round(hh)), max(2, round(ww))), mode="bilinear",
                                 align_corners=False)[0].half()
            xi, yi = round(x0), round(y0)
            out[:, yi:yi + cont.shape[1], xi:xi + cont.shape[2]] = cont[:, :H - yi, :W - xi]
            if k > 0.15:                                            # корпус растёт вместе с экраном
                fr = F.interpolate(self.frame[None].float(), scale_factor=sc, mode="bilinear", align_corners=False)[0].half()
                fx, fy = round(x0 - self.off * sc), round(y0 - self.off * sc)
                a = fr[3:4] * min(1.0, (k - 0.15) / 0.5)
                xa, ya = max(0, fx), max(0, fy)
                xb, yb = min(W, fx + fr.shape[2]), min(H, fy + fr.shape[1])
                if xb > xa and yb > ya:
                    sub = fr[:, ya - fy:yb - fy, xa - fx:xb - fx]
                    aa = a[:, ya - fy:yb - fy, xa - fx:xb - fx]
                    out[:, ya:yb, xa:xb] = out[:, ya:yb, xa:xb] * (1 - aa) + sub[:3] * aa
        else:
            m = self.mask[None]
            reg = out[:, sy0:sy0 + sh, sx0:sx0 + sw]
            out[:, sy0:sy0 + sh, sx0:sx0 + sw] = reg * (1 - m) + content * m
            fr = self.frame
            a = fr[3:4]
            reg = out[:, self.py:self.py + fr.shape[1], self.px:self.px + fr.shape[2]]
            out[:, self.py:self.py + fr.shape[1], self.px:self.px + fr.shape[2]] = reg * (1 - a) + fr[:3] * a
        return out
