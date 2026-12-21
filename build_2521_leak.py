#!/usr/bin/env python3
"""POST-2521 Матрёшка (TOPCHIK, RU) / POST-2522 Vibe City (VAMOOO, PT) · «слитый промокод», новые форматы (21.12).

ТЗ (ClickUp): «добавляем роликов любого формата со слитым промокодом, 500+500». Прошлые 5000 сливов (2211/2393/2394) —
одна формула (сплит 50/50 езда + ввод, лицо «тсс»), поэтому здесь новые форматы (вместе с мемом build_2521_meme.py — по ⅓):
  chat — переписка на телефоне поверх размытой игры: друг сливает код → пузырь с кодом → «скопировано» → ввод кода;
  wall — текстволл на лице парня (история про слив) → ввод кода.
Концовка у обоих — настоящая запись ввода кода (TOPCHIK — запись юзера 14.12, VAMOOO — реф 2394) карточкой поверх её же
размытого кадра: «ВВОЖУ… 👀» → на галочке «РАБОТАЕТ 😳» + щелчок. Юзер 21.12: «продакшн левел монтажи и макеты».

  python build_2521_leak.py --game matr|vibe --test
  python build_2521_leak.py --game matr|vibe --batch --fmt chat,wall --tt 167 --yt 167 --jobs 6
"""
from __future__ import annotations

import argparse
import functools
import json
import shutil
import os
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2211_matreshka as B11  # noqa: E402  (кропы записи TOPCHIK, текст с обводкой/тенью)
import matreshka_rp as R
import promo_badge_2521 as PB  # noqa: E402  (шрифты, эмодзи, звук)
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS = 1080, 1920, 30
FI = ROOT / "fonts" / "inter"
F_REG, F_MED, F_SEMI, F_BOLD = (FI / f"Inter-{w}.ttf" for w in ("Regular", "Medium", "SemiBold", "Bold"))
F_MONO = ROOT / "fonts" / "jetbrains" / "JetBrainsMono[wght].ttf"
F_TT_BOLD = R.FONTS / "TikTokSans12pt-Bold.ttf"

GAMES = {
    "matr": dict(id="2521", code="TOPCHIK", lang="ru", name="matreshka"),
    "vibe": dict(id="2522", code="VAMOOO", lang="pt", name="vibecity"),
}
WK = {g: ROOT / "output" / "_work" / c["id"] for g, c in GAMES.items()}

# ---------------- концовка: запись ввода кода ----------------
# Матрёшка: запись юзера 2556×1180 (кропы как 2211 B): поле → набор TOPCHIK → «TOPCHIK ✓» + Continue (ровно 1×, без стоп-кадра)
M_SEG = [("p", 0.90, 1.45), ("k", 3.85, 5.60), ("k", 6.20, 7.55), ("p", 8.00, 9.55)]
ENTRY = {
    "matr": dict(len=round(sum(b - a for _, a, b in M_SEG) * FPS), ok=round((0.55 + 1.75 + 1.35) * FPS), size=(1080, 1080)),
    "vibe": dict(len=167, ok=round(3.0 * FPS), size=(1080, 952)),       # реф 2394: VAMOOO → Loading → Promo Code Activated
}
VIBE_BOTTOM = ROOT / "output" / "_work" / "2394" / "bottom.mp4"


def entry_path(game: str, zi: int) -> Path:
    return WK[game] / "entry" / f"{game}_{zi}.mp4"


def prep_entry(game: str) -> None:
    (WK[game] / "entry").mkdir(parents=True, exist_ok=True)
    e = ENTRY[game]
    for zi in range(2 if game == "matr" else 1):
        dest = entry_path(game, zi)
        if dest.exists():
            continue
        tmp = dest.with_suffix(".tmp.mp4")
        if game == "matr":
            fc, labs = "", []
            for j, (kind, a, b) in enumerate(M_SEG):
                x, y, w, h = B11.crop_p(B11.ZP[zi]) if kind == "p" else B11.crop_k(B11.ZK[zi])
                fc += (f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,crop={w}:{h}:{x}:{y},"
                       f"scale=1080:1080:flags=lanczos,fps={FPS},setsar=1,format=yuv420p[s{j}];")
                labs.append(f"[s{j}]")
            fc += f"{''.join(labs)}concat=n={len(labs)}:v=1:a=0,trim=end_frame={e['len']}[v]"
            cmd = ["ffmpeg", "-v", "error", "-y", "-t", "10", "-i", str(B11.PROMO), "-filter_complex", fc, "-map", "[v]"]
        else:
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(VIBE_BOTTOM), "-vf", f"trim=end_frame={e['len']},setsar=1",
                   "-an"]
        subprocess.run([*cmd, "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-g", "15", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), str(tmp)], check=True)
        tmp.replace(dest)


# ---------------- игра (фон переписки) ----------------
SEG_M = ROOT / "downloads" / "2418" / "seg"
GPX = ROOT / "downloads" / "2352" / "gpx"
VIBE_WIN = [("new_car_customisation_ride", 123.0, 247.0), ("police_car_chase", 33.0, 177.0),
            ("1st_car_roadrage", 9.0, 174.0), ("car_1", 33.0, 118.0), ("car_1", 190.0, 300.0)]


@functools.lru_cache(maxsize=None)
def vlen(p: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def game_pool(game: str) -> list[tuple[str, float, float]]:
    if game == "vibe":
        return [(str(GPX / f"{n}.mp4"), a, b) for n, a, b in VIBE_WIN if (GPX / f"{n}.mp4").exists()]
    out = []
    for p in sorted(SEG_M.glob("*.mp4")):
        if ".part" in p.name:
            continue
        ln = vlen(str(p))
        if ln > 7:
            out.append((str(p), 0.3, ln - 0.3))
    return out


# ---------------- тексты ----------------
T = {
    "ru": dict(
        typing="печатает…", online="в сети", today="Сегодня",
        hist=[("out", "го катку вечером?", "20:58"), ("in", "давай после 9", "21:02"), ("out", "ок 👍", "21:03")], msg="Сообщение", copied="Промокод скопирован", time="21:47",
        cap1=["ВВОЖУ… 👀", "ПРОВЕРЯЮ… 👀", "ЩА ПРОВЕРИМ 👀"], cap2=["РАБОТАЕТ 😳", "ОН РАБОЧИЙ 😳🔥", "ЗАШЛО 😳"],
        promo="промокод {c}",
        contacts=[("Кент", (255, 138, 76), (232, 70, 98)), ("Братан", (92, 170, 255), (110, 92, 255)),
                  ("Тёма", (70, 210, 160), (40, 150, 210)), ("Дэн 🎮", (255, 190, 70), (255, 120, 60))],
        admin=("Знакомый админ", (150, 150, 165), (90, 90, 110)),
        titles=["МНЕ СЛИЛИ ПРОМИК|НА МАТРЁШКУ 😳", "КЕНТ СКИНУЛ ПРОМИК|НА МАТРЁШКУ РП", "ПРОВЕРЯЮ СЛИТЫЙ|ПРОМИК 👀",
                "ЭТО ПРАВДА|РАБОТАЕТ?? 😳"],
        chats=[
            dict(m=[("in", "бро ты тут?"), ("in", "только никому 🤫"), ("in", "слили промик на матрёшку"), ("code",),
                    ("out", "ща проверю 👀")]),
            dict(m=[("in", "срочно заходи в матрёшку"), ("in", "промик слили, пока не прикрыли"), ("code",),
                    ("out", "если это рофл, я тебя найду 😭")]),
            dict(admin=True, m=[("in", "я тебе ничего не скидывал"), ("in", "понял?"), ("code",),
                                ("in", "удали через минуту"), ("out", "уже ввожу 😳")]),
            dict(m=[("out", "есть чё на матрёшку?"), ("in", "держи, только тихо 🤫"), ("code",), ("out", "ахах ща")]),
            dict(m=[("in", "в чате кто-то слил промик"), ("in", "сообщение уже удалили"), ("in", "но я успел скопировать"),
                    ("code",)]),
            dict(m=[("in", "ты всё ещё на лесопилке пашешь?"), ("out", "ну да 💀"), ("in", "забей, введи это"), ("code",)]),
        ],
        walls=[
            "мой кент модерит|в матрёшке рп|сегодня он случайно|скинул промик в общий чат|через минуту удалил|"
            "но я успел скопировать 🤫",
            "три недели копил|на тачку на лесопилке|а потом кент скинул промик|я думал, это рофл|но решил проверить…",
            "в матрёшке слили промик|админы уже ищут,|кто это сделал|так что вводите,|пока не прикрыли 🤫",
            "кент скинул промик|в 3 ночи со словами|«введи и всё»|он так же говорил,|перед тем как|меня затроллить|"
            "но в этот раз…",
            "в чате слили промик|и сразу удалили сообщение|половина сервера|не успела|а я успел 😳",
            "ни один стример|не покажет этот промик|его слили случайно|проверяю, пока работает 👀",
        ]),
    "pt": dict(
        typing="digitando…", online="online", today="Hoje",
        hist=[("out", "bora jogar mais tarde?", "20:58"), ("in", "depois das 9", "21:02"), ("out", "fechou 👍", "21:03")], msg="Mensagem", copied="Código copiado", time="21:47",
        cap1=["TESTANDO… 👀", "DIGITANDO… 👀", "BORA VER 👀"], cap2=["FUNCIONOU 😳", "É REAL 😳🔥", "DEU CERTO 😳"],
        promo="código {c}",
        contacts=[("Parça", (255, 138, 76), (232, 70, 98)), ("Mano", (92, 170, 255), (110, 92, 255)),
                  ("Lucas", (70, 210, 160), (40, 150, 210)), ("Primo 🎮", (255, 190, 70), (255, 120, 60))],
        admin=("Conhecido (adm)", (150, 150, 165), (90, 90, 110)),
        titles=["VAZARAM UM CÓDIGO|DO VIBE CITY 😳", "MEU PARÇA ME MANDOU|UM CÓDIGO VAZADO", "TESTANDO O CÓDIGO|VAZADO 👀",
                "ISSO FUNCIONA|MESMO?? 😳"],
        chats=[
            dict(m=[("in", "mano tá aí?"), ("in", "não conta pra ninguém 🤫"), ("in", "vazaram um código do vibe city"),
                    ("code",), ("out", "vou testar agora 👀")]),
            dict(m=[("in", "entra no vibe city agora"), ("in", "vazaram um código, antes que apaguem"), ("code",),
                    ("out", "se for zoeira eu te pego 😭")]),
            dict(admin=True, m=[("in", "eu não te mandei nada"), ("in", "entendeu?"), ("code",),
                                ("in", "apaga em 1 minuto"), ("out", "já tô digitando 😳")]),
            dict(m=[("out", "tem algum código do vibe city?"), ("in", "toma, mas fica quieto 🤫"), ("code",),
                    ("out", "kkkkk bora")]),
            dict(m=[("in", "alguém vazou um código no grupo"), ("in", "já apagaram a mensagem"),
                    ("in", "mas eu copiei antes"), ("code",)]),
            dict(m=[("in", "ainda tá trampando no jogo sem carro?"), ("out", "tô sim 💀"),
                    ("in", "esquece isso, coloca esse código"), ("code",)]),
        ],
        walls=[
            "meu parça é moderador|no vibe city|hoje ele mandou sem querer|um código no grupo|apagou em um minuto|"
            "mas eu copiei antes 🤫",
            "três semanas juntando grana|pra comprar um carro|aí meu parça|me mandou um código|achei que era zoeira|"
            "mas resolvi testar…",
            "vazaram um código|do vibe city|os adm já tão procurando|quem vazou|então corre|antes que apaguem 🤫",
            "meu primo mandou um código|às 3 da manhã|“só digita e pronto”|ele falou isso antes|de me trollar|"
            "mas dessa vez…",
            "vazaram um código no grupo|e apagaram na hora|metade do servidor perdeu|eu não 😳",
            "nenhum streamer|vai te mostrar esse código|vazou sem querer|testando enquanto funciona 👀",
        ]),
}

# ---------------- телефон с перепиской: iPhone 15 Pro, тёмный мессенджер, всё со сглаживанием ----------------
SW_ = 800                                  # экран: x 140–940 (безопасная зона по ширине)
SCR_Y = 380                                # верх экрана в кадре; низ телефона уходит за кадр
SH_ = H - SCR_Y                            # видимая часть экрана
BZ, BD = 12, 7                             # чёрная рамка экрана, титановый ободок
SRAD = 110                                 # скругление экрана (55 pt)
PX, PY = 112, SCR_Y - BZ - BD - 6          # слой телефона в кадре (+ боковые кнопки)
LW_, LH_ = 856, H - PY
SX_, SY_ = 140 - PX, SCR_Y - PY            # экран внутри слоя
STAT, NAV = 110, 92
CH0 = STAT + NAV                           # верх области сообщений (экран)
CH1 = 1530 - SCR_Y                         # низ последнего сообщения = 1530 в кадре (безопасная зона)
INP = CH1 + 12                             # поле ввода — уже ниже безопасной зоны, в тени
KB = INP + 100                             # клавиатура (открыта: человек отвечает)
FADE_Y0, FADE_Y1 = 1585, 1890              # затемнение низа кадра (телефон «уходит» вниз)
SHD_XY = (40, 250)                         # тень телефона: слой обрезан до x 40–1040, y 250–1920
THEMES = {
    "violet": dict(nav=(22, 22, 26), wall=[(40, 26, 74), (20, 30, 64), (56, 24, 66), (18, 42, 62)],
                   out0=(160, 116, 255), out1=(112, 88, 244), inn=(40, 40, 48), accent=(160, 140, 255),
                   sub=(140, 140, 152), tin=(150, 150, 164), tout=(236, 228, 255)),
    "blue": dict(nav=(20, 23, 29), wall=[(18, 38, 66), (30, 28, 62), (14, 50, 66), (34, 26, 54)],
                 out0=(82, 156, 255), out1=(52, 116, 240), inn=(36, 42, 52), accent=(100, 170, 255),
                 sub=(134, 146, 162), tin=(146, 158, 174), tout=(226, 238, 255)),
}
BACK = {"ru": "Чаты", "pt": "Conversas"}
KEYS = {"ru": ["йцукенгшщзх", "фывапролджэ", "ячсмитьбю"], "pt": ["qwertyuiop", "asdfghjkl", "zxcvbnm"]}
SUGG = {"ru": ["да", "ок", "щас"], "pt": ["sim", "ok", "agora"]}
TAILW = 12


@functools.lru_cache(maxsize=None)
def fnt(path: str, px: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, px)
    if "JetBrains" in path:
        try:
            f.set_variation_by_name("ExtraBold")
        except Exception:  # noqa: BLE001
            pass
    return f


def tw(f, s: str) -> float:
    return sum(f.size * 1.15 if e else f.getlength(t) for e, t in R.runs(s))


def text_at(img: Image.Image, x: float, base: float, s: str, f, fill) -> None:
    d = ImageDraw.Draw(img)
    for e, t in R.runs(s):
        if e:
            em = R.emoji_img(t, round(f.size * 1.05))
            img.alpha_composite(em, (round(x + f.size * 0.04), round(base - f.size * 0.9)))
            x += f.size * 1.15
        else:
            d.text((x, base), t, font=f, anchor="ls", fill=fill)
            x += f.getlength(t)


def wrap(s: str, f, maxw: float) -> list[str]:
    out, cur = [], ""
    for w_ in s.split(" "):
        t = (cur + " " + w_).strip()
        if tw(f, t) <= maxw or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w_
    return out + [cur]


def ss_draw(size, draw, k: int = 3) -> Image.Image:
    """Рисуем фигуры ×k и уменьшаем — гладкие края (PIL сам не сглаживает)."""
    im = Image.new("RGBA", (size[0] * k, size[1] * k), (0, 0, 0, 0))
    draw(ImageDraw.Draw(im), k)
    return im.resize(size, Image.Resampling.LANCZOS)


def rrect(size, r, fill) -> Image.Image:
    return ss_draw(size, lambda d, k: d.rounded_rectangle((0, 0, size[0] * k - 1, size[1] * k - 1), r * k, fill=fill))


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def vgrad(w: int, h: int, c0, c1) -> np.ndarray:
    g = np.linspace(0, 1, h)[:, None, None]
    return np.broadcast_to(np.array(c0) * (1 - g) + np.array(c1) * g, (h, w, 3)).astype(np.uint8)


def bezier(p0, c, p1, n=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in np.linspace(0, 1, n)]


def bubble_mask(bw: int, bh: int, out: bool, tail: bool, k: int = 3) -> Image.Image:
    """Форма пузыря (L, ×1): скругление 34, у отправителя внизу — хвостик (последний в группе) или малый угол."""
    W_ = bw + TAILW
    m = Image.new("L", (W_ * k, bh * k), 0)
    d = ImageDraw.Draw(m)
    x0 = 0 if out else TAILW
    r = min(34, bh // 2)
    d.rounded_rectangle((x0 * k, 0, (x0 + bw) * k - 1, bh * k - 1), r * k, fill=255)
    # малый угол со стороны отправителя внизу
    if out:
        d.rounded_rectangle(((x0 + bw // 2) * k, (bh // 2) * k, (x0 + bw) * k - 1, bh * k - 1), 8 * k, fill=255)
    else:
        d.rounded_rectangle((x0 * k, (bh // 2) * k, (x0 + bw // 2) * k, bh * k - 1), 8 * k, fill=255)
    if tail:
        # хвостик: от стенки пузыря плавно к острию внизу
        A, C, T_ = (TAILW + 2, bh - 30), (TAILW + 1, bh - 3), (0, bh)
        pts = bezier(A, C, T_) + [(TAILW + 26, bh), (TAILW + 26, bh - 30)]
        if out:
            pts = [(W_ - x, y) for x, y in pts]
        d.polygon([(x * k, y * k) for x, y in pts], fill=255)
    return m.resize((W_, bh), Image.Resampling.LANCZOS)


class Phone:
    def __init__(self, th: dict, lang: str, contact: tuple, code: str):
        self.th, self.lang, self.L, self.code = th, lang, T[lang], code
        self.contact = contact
        self.f_txt = fnt(str(F_REG), 35)
        self.f_time = fnt(str(F_REG), 21)
        self.f_code = fnt(str(F_MONO), 50)
        self._b: dict = {}
        self._top: dict = {}
        self._bot: dict = {}
        self._typ: dict = {}
        self.wall = self._wall()
        self.frame_img = phone_frame()

    # ---- фон чата: мягкие цветные пятна (как градиентные обои мессенджера) + шум против полос
    def _wall(self) -> Image.Image:
        th = self.th
        h, w = SH_ // 4, SW_ // 4
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        pts = [(0.15, 0.10), (0.90, 0.30), (0.20, 0.70), (0.85, 0.92)]
        acc = np.zeros((h, w, 3), np.float32)
        ws = np.zeros((h, w, 1), np.float32)
        for (px_, py_), c in zip(pts, th["wall"]):
            dd = ((xx / w - px_) ** 2 + (yy / h - py_) ** 2 * 0.35)
            wgt = np.exp(-dd / 0.08)[..., None]
            acc += wgt * np.array(c, np.float32)
            ws += wgt
        im = Image.fromarray(np.clip(acc / ws, 0, 255).astype(np.uint8), "RGB").resize((SW_, SH_), Image.Resampling.BICUBIC)
        a = np.asarray(im).astype(np.int16) + np.random.default_rng(7).integers(-2, 3, (SH_, SW_, 1))
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    # ---- статус-бар + шапка чата (непрозрачные, сообщения уходят под них)
    def top(self, status: str) -> Image.Image:
        if status in self._top:
            return self._top[status]
        th, L = self.th, self.L
        im = Image.new("RGBA", (SW_, CH0), (*th["nav"], 255))
        k = 3

        def icons(d, k):
            d.rounded_rectangle(((400 - 128) * k, 22 * k, (400 + 128) * k, 98 * k), 38 * k, fill=(0, 0, 0, 255))
            for i in range(4):                                         # связь
                x = 572 + i * 10
                d.rounded_rectangle((x * k, (72 - 9 - i * 4) * k, (x + 7) * k, 72 * k), 2 * k, fill=(255, 255, 255, 255))
            cx, cy = 638, 73                                           # вай-фай
            for r in (25, 16):
                d.arc(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), 225, 315, fill=(255, 255, 255, 255),
                      width=5 * k)
            d.pieslice(((cx - 8) * k, (cy - 8) * k, (cx + 8) * k, (cy + 8) * k), 225, 315, fill=(255, 255, 255, 255))
            bx = 676                                                   # батарея
            d.rounded_rectangle((bx * k, 49 * k, (bx + 50) * k, 73 * k), 8 * k, fill=(255, 255, 255, 95))
            d.rounded_rectangle(((bx + 3) * k, 52 * k, (bx + 37) * k, 70 * k), 5 * k, fill=(255, 255, 255, 255))
            d.rounded_rectangle(((bx + 52) * k, 57 * k, (bx + 56) * k, 65 * k), 2 * k, fill=(255, 255, 255, 110))
            # назад
            d.line((40 * k, 134 * k, 24 * k, 156 * k), fill=th["accent"], width=5 * k)
            d.line((24 * k, 156 * k, 40 * k, 178 * k), fill=th["accent"], width=5 * k)
            d.ellipse((21.5 * k, 153.5 * k, 26.5 * k, 158.5 * k), fill=th["accent"])
            d.line((0, (CH0 - 1) * k, SW_ * k, (CH0 - 1) * k), fill=(255, 255, 255, 24), width=2 * k)

        im.alpha_composite(ss_draw((SW_, CH0), icons, k))
        d = ImageDraw.Draw(im)
        d.text((128, 72), L["time"], font=fnt(str(F_SEMI), 33), anchor="ms", fill=(255, 255, 255))
        d.text((54, 168), BACK[self.lang], font=fnt(str(F_REG), 33), anchor="ls", fill=th["accent"])
        name, c0, c1 = self.contact
        fn = fnt(str(F_SEMI), 33)
        text_at(im, 400 - tw(fn, name) / 2, 150, name, fn, (255, 255, 255))
        fs = fnt(str(F_REG), 25)
        d.text((400, 184), status, font=fs, anchor="ms", fill=th["accent"] if status != L["online"] else th["sub"])
        av = 76                                                        # аватар справа
        ag = Image.fromarray(vgrad(av, av, c0, c1), "RGB").convert("RGBA")
        mk = ss_draw((av, av), lambda dd, k: dd.ellipse((0, 0, av * k - 1, av * k - 1), fill=(255, 255, 255, 255)))
        ag.putalpha(mk.getchannel("A"))
        ImageDraw.Draw(ag).text((av / 2, av / 2 + 1), name[0], font=fnt(str(F_SEMI), 32), anchor="mm", fill=(255, 255, 255))
        im.alpha_composite(ag, (SW_ - 26 - av, 156 - av // 2))
        self._top[status] = im
        return im

    # ---- поле ввода + открытая клавиатура; field — набираемый текст
    def bottom(self, field: str) -> Image.Image:
        if field in self._bot:
            return self._bot[field]
        th, L = self.th, self.L
        hh = SH_ - INP
        im = Image.new("RGBA", (SW_, hh), (*th["nav"], 255))
        kb = KB - INP
        kbg = (34, 34, 37)
        send = bool(field)

        def shapes(d, k):
            im_ = d._image
            d.rectangle((0, kb * k, SW_ * k, hh * k), fill=(*kbg, 255))
            d.line((0, 0, SW_ * k, 0), fill=(255, 255, 255, 22), width=2 * k)
            d.rounded_rectangle((78 * k, 18 * k, (SW_ - 92) * k, 82 * k), 32 * k, fill=(46, 46, 52, 255),
                                outline=(255, 255, 255, 18), width=2 * k)
            # скрепка
            clip = Image.new("RGBA", (40 * k, 56 * k), (0, 0, 0, 0))
            dc = ImageDraw.Draw(clip)
            col = th["sub"] + (255,)
            w4 = int(3.5 * k)
            dc.arc((8 * k, 4 * k, 30 * k, 26 * k), 180, 360, fill=col, width=w4)
            dc.line((8 * k + w4 // 2, 15 * k, 8 * k + w4 // 2, 40 * k), fill=col, width=w4)
            dc.line((30 * k - w4 // 2, 15 * k, 30 * k - w4 // 2, 36 * k), fill=col, width=w4)
            dc.arc((8 * k, 30 * k, 30 * k, 50 * k), 0, 180, fill=col, width=w4)
            dc.arc((14 * k, 10 * k, 24 * k, 20 * k), 180, 360, fill=col, width=w4)
            dc.line((14 * k + w4 // 2, 15 * k, 14 * k + w4 // 2, 36 * k), fill=col, width=w4)
            dc.line((24 * k - w4 // 2, 15 * k, 24 * k - w4 // 2, 40 * k), fill=col, width=w4)
            clip = clip.rotate(-38, resample=Image.Resampling.BICUBIC, expand=True)
            im_.alpha_composite(clip, (int(18 * k), int(18 * k)))
            mx = SW_ - 48
            if send:
                d.ellipse(((mx - 30) * k, 20 * k, (mx + 30) * k, 80 * k), fill=th["accent"])
                d.line((mx * k, 34 * k, mx * k, 66 * k), fill=(255, 255, 255), width=5 * k)
                d.line(((mx - 13) * k, 47 * k, mx * k, 34 * k), fill=(255, 255, 255), width=5 * k)
                d.line(((mx + 13) * k, 47 * k, mx * k, 34 * k), fill=(255, 255, 255), width=5 * k)
            else:
                d.rounded_rectangle(((mx - 9) * k, 26 * k, (mx + 9) * k, 56 * k), 9 * k, fill=th["sub"])
                d.arc(((mx - 17) * k, 36 * k, (mx + 17) * k, 66 * k), 0, 180, fill=th["sub"], width=4 * k)
                d.line((mx * k, 66 * k, mx * k, 74 * k), fill=th["sub"], width=4 * k)
            # подсказки
            for i in (1, 2):
                x = SW_ * i / 3
                d.line((x * k, (kb + 26) * k, x * k, (kb + 62) * k), fill=(255, 255, 255, 40), width=2 * k)
            # клавиши
            rows = KEYS[self.lang]
            y = kb + 96
            for ri, row in enumerate(rows):
                n = len(row)
                gap = 11
                kw = (SW_ - 12 - gap * (max(len(r) for r in rows) - 1)) / max(len(r) for r in rows)
                tot = n * kw + (n - 1) * gap
                x = (SW_ - tot) / 2
                if ri == 2:
                    fw = 86
                    d.rounded_rectangle((6 * k, y * k, (6 + fw) * k, (y + 84) * k), 10 * k, fill=(62, 62, 66, 255))
                    d.rounded_rectangle(((SW_ - 6 - fw) * k, y * k, (SW_ - 6) * k, (y + 84) * k), 10 * k,
                                        fill=(62, 62, 66, 255))
                for j in range(n):
                    d.rounded_rectangle(((x + j * (kw + gap)) * k, y * k, (x + j * (kw + gap) + kw) * k, (y + 84) * k),
                                        10 * k, fill=(96, 96, 100, 255))
                y += 84 + 22

        im.alpha_composite(ss_draw((SW_, hh), shapes, 2))
        d = ImageDraw.Draw(im)
        fm = fnt(str(F_REG), 31)
        if field:
            s = field
            while tw(fm, s) > SW_ - 92 - 110 and len(s) > 1:
                s = s[1:]
            text_at(im, 106, 61, s, fm, (255, 255, 255))
            cx = 106 + tw(fm, s) + 3
            d.rectangle((cx, 32, cx + 2, 68), fill=th["accent"])
        else:
            d.text((106, 61), L["msg"], font=fm, anchor="ls", fill=th["sub"])
        fsu = fnt(str(F_REG), 30)
        for i, s in enumerate(SUGG[self.lang]):
            d.text((SW_ * (i + 0.5) / 3, kb + 56), f"«{s}»" if i == 1 else s, font=fsu, anchor="ms", fill=(235, 235, 240))
        fk = fnt(str(F_REG), 38)
        rows = KEYS[self.lang]
        y = kb + 96
        mx_n = max(len(r) for r in rows)
        for ri, row in enumerate(rows):
            n = len(row)
            kw = (SW_ - 12 - 11 * (mx_n - 1)) / mx_n
            tot = n * kw + (n - 1) * 11
            x = (SW_ - tot) / 2
            for j, ch in enumerate(row):
                d.text((x + j * (kw + 11) + kw / 2, y + 56), ch, font=fk, anchor="ms", fill=(255, 255, 255))
            y += 106
        self._bot[field] = im
        return im

    def bubble(self, kind: str, text: str = "", tm: str = "", tail: bool = True) -> Image.Image:
        key = (kind, text, tm, tail)
        if key in self._b:
            return self._b[key]
        th, L = self.th, self.L
        out = kind == "out"
        tcol = th["tout"] if out else th["tin"]
        stamp = tm or L["time"]
        stw = self.f_time.getlength(stamp) + (30 if out else 0)
        pad_x, pad_y = 24, 15
        if kind == "code":
            sp = 3.0
            cw = sum(self.f_code.getlength(c) for c in self.code) + sp * (len(self.code) - 1)
            iw, ih = int(cw + 40 + 58), 92
            bw, bh = iw + 2 * 12, ih + 12 + 40
        else:
            lines = wrap(text, self.f_txt, 520)
            lh = 46
            last_w = tw(self.f_txt, lines[-1])
            wmax = max(tw(self.f_txt, s) for s in lines)
            same = last_w + stw + 18 <= 540
            bw = int(max(wmax, last_w + stw + 18 if same else 0, stw) + 2 * pad_x)
            bh = int(len(lines) * lh + 2 * pad_y + (0 if same else 26)) + 4
        m = bubble_mask(bw, bh, out, tail)
        Wb = bw + TAILW
        if out:
            fill = Image.fromarray(vgrad(Wb, bh, th["out0"], th["out1"]), "RGB").convert("RGBA")
        else:
            fill = Image.new("RGBA", (Wb, bh), (*th["inn"], 255))
        fill.putalpha(m)
        im = fill
        x0 = 0 if out else TAILW
        if kind == "code":
            ib = rrect((iw, ih), 18, (0, 0, 0, 70))
            im.alpha_composite(ib, (x0 + 12, 12))
            d = ImageDraw.Draw(im)
            x = x0 + 12 + 20
            for ch in self.code:
                d.text((x, 12 + ih / 2 + 1), ch, font=self.f_code, anchor="lm", fill=(255, 255, 255))
                x += self.f_code.getlength(ch) + sp
            cx0, cy0 = x0 + 12 + iw - 46, 12 + ih / 2 - 14              # значок «копировать»

            def cp(dd, k):
                dd.rounded_rectangle((8 * k, 0, 30 * k, 22 * k), 5 * k, outline=th["accent"], width=3 * k)
                dd.rounded_rectangle((0, 8 * k, 22 * k, 30 * k), 5 * k, outline=th["accent"], width=3 * k,
                                     fill=lerp(th["inn"], (0, 0, 0), 0.28) + (255,))
            im.alpha_composite(ss_draw((31, 31), cp), (round(cx0), round(cy0)))
            self._stamp(im, x0 + bw - 18, bh - 13, stamp, out, tcol)
        else:
            for i, s in enumerate(lines):
                text_at(im, x0 + pad_x, pad_y + 35 + i * lh, s, self.f_txt, (255, 255, 255))
            self._stamp(im, x0 + bw - 18, bh - 13, stamp, out, tcol)
        self._b[key] = im
        return im

    def _stamp(self, im: Image.Image, xr: float, base: float, stamp: str, out: bool, col) -> None:
        """Время внизу справа; у своих — две галочки «прочитано» (рисуем со сглаживанием)."""
        if out:
            def ck(d, k):
                for dx in (0, 9):
                    d.line(((2 + dx) * k, 8 * k, (7 + dx) * k, 13 * k), fill=col, width=int(2.4 * k))
                    d.line(((7 + dx) * k, 13 * k, (16 + dx) * k, 2 * k), fill=col, width=int(2.4 * k))
            im.alpha_composite(ss_draw((27, 16), ck), (round(xr - 26), round(base - 15)))
            xr -= 32
        ImageDraw.Draw(im).text((xr, base), stamp, font=self.f_time, anchor="rs", fill=col)

    def typing(self, phase: int) -> Image.Image:
        if phase in self._typ:
            return self._typ[phase]
        bw, bh = 112, 68
        im = Image.new("RGBA", (bw + TAILW, bh), (*self.th["inn"], 255))
        im.putalpha(bubble_mask(bw, bh, False, True))

        def dots(d, k):
            for j in range(3):
                a = 0.5 + 0.5 * math.sin((phase - j * 4) / 4.0)
                c = lerp(self.th["sub"], (235, 240, 245), a)
                y = 34 - a * 4
                x = TAILW + 30 + j * 24
                d.ellipse(((x - 7) * k, (y - 7) * k, (x + 7) * k, (y + 7) * k), fill=c + (255,))
        im.alpha_composite(ss_draw((bw + TAILW, bh), dots))
        self._typ[phase] = im
        return im

    def compose(self, screen: Image.Image) -> Image.Image:
        im = Image.new("RGBA", (LW_, LH_), (0, 0, 0, 0))
        screen.putalpha(screen_mask())
        im.alpha_composite(screen, (SX_, SY_))
        im.alpha_composite(self.frame_img)
        return im


@functools.lru_cache(maxsize=None)
def screen_mask() -> Image.Image:
    """Скруглённые углы экрана (верх), сглаженные."""
    k = 3
    m = Image.new("L", (SW_ * k, SH_ * k), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, SW_ * k - 1, (SH_ + 300) * k), SRAD * k, fill=255)
    return m.resize((SW_, SH_), Image.Resampling.LANCZOS)


@functools.lru_cache(maxsize=None)
def phone_frame() -> Image.Image:
    """Корпус iPhone 15 Pro (титан + чёрная рамка + кнопки), экран — прозрачное окно со сглаженными углами."""
    k = 3
    ox0, oy0 = SX_ - BZ - BD, SY_ - BZ - BD
    ox1 = SX_ + SW_ + BZ + BD
    oy1 = LH_ + 400                                                   # низ за кадром
    ro = SRAD + BZ + BD
    m_outer = Image.new("L", (LW_ * k, LH_ * k), 0)
    d = ImageDraw.Draw(m_outer)
    d.rounded_rectangle((ox0 * k, oy0 * k, ox1 * k, oy1 * k), ro * k, fill=255)
    # боковые кнопки: слева действие + громкость, справа питание
    for (y0, y1) in ((215, 262), (330, 425), (450, 545)):
        d.rounded_rectangle(((ox0 - 5) * k, (oy0 + y0) * k, (ox0 + 4) * k, (oy0 + y1) * k), 3 * k, fill=255)
    d.rounded_rectangle(((ox1 - 4) * k, (oy0 + 370) * k, (ox1 + 5) * k, (oy0 + 520) * k), 3 * k, fill=255)
    m_bez = Image.new("L", (LW_ * k, LH_ * k), 0)
    ImageDraw.Draw(m_bez).rounded_rectangle(((ox0 + BD) * k, (oy0 + BD) * k, (ox1 - BD) * k, oy1 * k), (ro - BD) * k, fill=255)
    m_scr = Image.new("L", (LW_ * k, LH_ * k), 0)
    ImageDraw.Draw(m_scr).rounded_rectangle((SX_ * k, SY_ * k, (SX_ + SW_) * k - 1, oy1 * k), SRAD * k, fill=255)
    m_outer, m_bez, m_scr = (x.resize((LW_, LH_), Image.Resampling.LANCZOS) for x in (m_outer, m_bez, m_scr))
    # титан: светлые края, тёмная середина ободка
    xx = np.linspace(0, 1, LW_)[None, :]
    ti = 112 + 40 * np.abs(xx - 0.5) * 2
    ti = np.broadcast_to(ti, (LH_, LW_))
    rgb = np.dstack([ti, ti, ti + 6]).astype(np.uint8)
    body = Image.fromarray(rgb, "RGB").convert("RGBA")
    body.putalpha(m_outer)
    bez = Image.new("RGBA", (LW_, LH_), (6, 6, 8, 255))
    bez.putalpha(m_bez)
    body.alpha_composite(bez)
    # блик на ободке
    hl = Image.new("L", (LW_ * k, LH_ * k), 0)
    ImageDraw.Draw(hl).rounded_rectangle(((ox0 + 1.5) * k, (oy0 + 1.5) * k, (ox1 - 1.5) * k, oy1 * k), (ro - 1.5) * k,
                                         outline=255, width=int(1.5 * k))
    hl = hl.resize((LW_, LH_), Image.Resampling.LANCZOS).point(lambda v: int(v * 0.55))
    body.alpha_composite(Image.merge("RGBA", (*(Image.new("L", (LW_, LH_), 225),) * 3, hl)))
    a = np.asarray(body.getchannel("A")).astype(np.int16) - np.asarray(m_scr).astype(np.int16)
    body.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
    return body


@functools.lru_cache(maxsize=None)
def phone_fx() -> tuple[Path, Path]:
    """Тень телефона и затемнение низа кадра — статичные PNG 1080×1920."""
    d = R.MW / "layers"
    d.mkdir(parents=True, exist_ok=True)
    sp, fp = d / "2521_phone_shadow_v3.png", d / "2521_fade_v3.png"
    if not sp.exists():
        s = Image.new("L", (W, H), 0)
        ox0, oy0 = PX + SX_ - BZ - BD, PY + SY_ - BZ - BD
        ImageDraw.Draw(s).rounded_rectangle((ox0 + 10, oy0 + 34, ox0 + SW_ + 2 * (BZ + BD) - 10, H + 300),
                                            SRAD + BZ + BD, fill=255)
        s = s.filter(ImageFilter.GaussianBlur(38)).point(lambda v: int(v * 0.70))
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        im.putalpha(s)
        im.crop((SHD_XY[0], SHD_XY[1], W - SHD_XY[0], H)).save(sp)
    if not fp.exists():
        y = np.arange(H, dtype=np.float32)
        a = np.clip((y - FADE_Y0) / (FADE_Y1 - FADE_Y0), 0, 1) ** 1.3 * 0.93
        col = np.zeros((H, W, 4), np.uint8)
        col[..., 3] = (a * 255).astype(np.uint8)[:, None]
        Image.fromarray(col, "RGBA").crop((0, FADE_Y0, W, H)).save(fp)
    return sp, fp


@functools.lru_cache(maxsize=None)
def touch_img(r: int) -> Image.Image:
    """Касание пальцем (как в записи экрана с показом нажатий)."""
    s = 2 * r + 8
    return ss_draw((s, s), lambda d, k: (d.ellipse((4 * k, 4 * k, (s - 4) * k, (s - 4) * k), fill=(255, 255, 255, 95),
                                                   outline=(255, 255, 255, 150), width=2 * k)))


def ease_out(p: float) -> float:
    return 1 - (1 - p) ** 3


def ease_back(p: float) -> float:
    c1 = 1.6
    return 1 + (c1 + 1) * (p - 1) ** 3 + c1 * (p - 1) ** 2


def chat_timeline(chat: dict) -> tuple[list[dict], int, int]:
    """→ (события, кадр «скопировано», всего кадров переписки). Свои сообщения сначала набираются в поле."""
    t, ev, prev = 0.45, [], None
    for m in chat["m"]:
        kind = m[0]
        if kind in ("in", "code"):
            ty = 0.55 if kind == "code" else (0.42 if prev != "in" else 0.34)
            ev.append(dict(kind=kind, text=m[1] if kind != "code" else "", typing=(round(t * FPS), round((t + ty) * FPS)),
                           field=None, f=round((t + ty) * FPS)))
            t += ty + (0.62 if kind == "code" else 0.30 + 0.012 * len(m[1]))
        else:
            tt = 0.22 + 0.012 * len(m[1])
            ev.append(dict(kind="out", text=m[1], typing=None, field=(round(t * FPS), round((t + tt) * FPS)),
                           f=round((t + tt + 0.06) * FPS)))
            t += tt + 0.06 + 0.30 + 0.008 * len(m[1])
        prev = kind
    copy_f = round((t + 0.05) * FPS)
    return ev, copy_f, copy_f + round(0.85 * FPS)


def chat_frames(ph: Phone, chat: dict):
    """Генератор RGBA-кадров слоя телефона (LW_×LH_) — по кадру на кадр видео."""
    L = ph.L
    ev, copy_f, nf = chat_timeline(chat)
    hist = [dict(kind=k_, text=t_, tm=tm_, f=-99) for k_, t_, tm_ in L["hist"]]
    last_key, last = None, None
    for f in range(nf):
        vis = [e for e in ev if e["f"] <= f]
        typing = next((e for e in ev if e["typing"] and e["typing"][0] <= f < e["typing"][1]), None)
        fe = next((e for e in ev if e["field"] and e["field"][0] <= f < e["f"]), None)
        field = ""
        if fe:
            n = len(fe["text"])
            p = min(1.0, (f - fe["field"][0] + 1) / max(1, fe["field"][1] - fe["field"][0]))
            field = fe["text"][:max(1, round(n * p))]
        status = L["typing"] if typing else L["online"]
        newest = vis[-1] if vis and f - vis[-1]["f"] < 8 else None
        tph = f % 25 if typing else -1
        hl = f - copy_f if 0 <= f - copy_f < 10 else -1
        toast = min(7, f - copy_f - 3) if f - copy_f >= 3 else -1
        intro = f if f < 10 else -1
        key = (len(vis), (f - newest["f"]) if newest else -1, status, tph, hl, toast, intro, field)
        if key == last_key:
            yield last
            continue
        scr = ph.wall.copy()
        items = hist + vis
        if typing:
            items = items + [dict(kind="typing", f=-99)]
        sides = ["out" if e["kind"] == "out" else "in" for e in items]
        y = CH1
        code_pos = None
        for idx in range(len(items) - 1, -1, -1):
            e = items[idx]
            side = sides[idx]
            tail = idx == len(items) - 1 or sides[idx + 1] != side
            if e["kind"] == "typing":
                b = ph.typing(tph)
            else:
                b = ph.bubble(e["kind"], e.get("text", ""), e.get("tm", ""), tail)
            gap = 6 if idx + 1 < len(items) and sides[idx + 1] == side else 16
            if idx == len(items) - 1:
                gap = 0
            y -= gap
            p = 1.0
            if newest is not None and e is newest:
                p = min(1.0, (f - e["f"] + 1) / 7)
            hgt = b.height * ease_out(p)
            if y - hgt + b.height < CH0 - 20:
                break
            bb = b
            if p < 1.0:
                s = 0.72 + 0.28 * ease_back(p)
                bb = b.resize((max(1, round(b.width * s)), max(1, round(b.height * s))), Image.Resampling.BICUBIC)
                a = np.asarray(bb).copy()
                a[..., 3] = (a[..., 3] * min(1.0, p * 1.6)).astype(np.uint8)
                bb = Image.fromarray(a, "RGBA")
            if e["kind"] == "code" and hl >= 0:                       # нажатие на код: чуть вдавился + подсветка
                s = 0.965 + 0.035 * min(1.0, abs(hl - 3) / 3) if hl < 7 else 1.0
                bb = bb.resize((round(bb.width * s), round(bb.height * s)), Image.Resampling.BICUBIC)
                a = np.asarray(bb).copy()
                lift = (1 - hl / 10) * 0.16
                a[..., :3] = np.clip(a[..., :3] * (1 - lift) + 255 * lift, 0, 255).astype(np.uint8)
                bb = Image.fromarray(a, "RGBA")
            x = SW_ - 14 - bb.width if side == "out" else 14
            yy = round(y - bb.height + (b.height - bb.height) / 2) if p >= 1.0 else round(y - bb.height)
            scr.alpha_composite(bb, (x, yy)) if yy > -bb.height else None
            if e["kind"] == "code":
                code_pos = (x + bb.width - 52, yy + bb.height * 0.40)
            y -= hgt
        else:
            ft = fnt(str(F_SEMI), 24)
            dw = int(ft.getlength(L["today"]) + 40)
            if y - 66 > CH0 + 10:
                chip = rrect((dw, 42), 21, (0, 0, 0, 100))
                ImageDraw.Draw(chip).text((dw / 2, 22), L["today"], font=ft, anchor="mm", fill=(235, 238, 245))
                if toast >= 0 and y - 60 < CH0 + 110:                # под всплывающим «скопировано» — прячем
                    a = np.asarray(chip).copy()
                    a[..., 3] = (a[..., 3] * max(0.0, 1 - (toast + 1) / 4)).astype(np.uint8)
                    chip = Image.fromarray(a, "RGBA")
                scr.alpha_composite(chip, ((SW_ - dw) // 2, round(y - 60)))
        if hl >= 0 and code_pos:
            r = round(34 - hl * 1.2)
            tp = touch_img(r)
            a = np.asarray(tp).copy()
            a[..., 3] = (a[..., 3] * (1 - max(0, hl - 5) / 5)).astype(np.uint8)
            scr.alpha_composite(Image.fromarray(a, "RGBA"), (round(code_pos[0] - tp.width / 2), round(code_pos[1] - tp.height / 2)))
        scr.alpha_composite(ph.top(status), (0, 0))
        scr.alpha_composite(ph.bottom(field), (0, INP))
        if toast >= 0:
            p = ease_out((toast + 1) / 8)
            ft = fnt(str(F_MED), 28)
            txt = L["copied"]
            bw = int(ft.getlength(txt) + 104)
            tb = rrect((bw, 72), 22, (16, 16, 18, round(238 * p)))

            def ic(d, k):
                d.ellipse((0, 0, 34 * k - 1, 34 * k - 1), outline=(255, 255, 255, round(255 * p)), width=3 * k)
                d.line((9 * k, 17 * k, 15 * k, 23 * k), fill=(255, 255, 255, round(255 * p)), width=3 * k)
                d.line((15 * k, 23 * k, 25 * k, 11 * k), fill=(255, 255, 255, round(255 * p)), width=3 * k)
            tb.alpha_composite(ss_draw((34, 34), ic), (28, 19))
            ImageDraw.Draw(tb).text((76, 37), txt, font=ft, anchor="lm", fill=(255, 255, 255, round(255 * p)))
            scr.alpha_composite(tb, ((SW_ - bw) // 2, CH0 + 22 - round((1 - p) * 14)))
        fr = ph.compose(scr)
        if intro >= 0:
            p = ease_out((intro + 1) / 10)
            a = np.asarray(fr).copy()
            a[..., 3] = (a[..., 3] * p).astype(np.uint8)
            fr2 = Image.new("RGBA", (LW_, LH_), (0, 0, 0, 0))
            fr2.alpha_composite(Image.fromarray(a, "RGBA"), (0, round(70 * (1 - p))))
            fr = fr2
        last_key, last = key, np.asarray(fr).tobytes()
        yield last


# ---------------- слои текста ----------------
def cap_layer(text: str, cy: int, px: int = 64, style: str = "outline", maxw: int = 780, maxh: int = 260,
              path: Path = R.F_BLACK) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _, _, th = B11._block(text, px, maxw, maxh, path)
    B11._draw(img, text, cy - th / 2, px, maxw, maxh, style, path)
    return img


def layer(key: str, make) -> tuple[Path, int, int]:
    return R.cached_layer("2521|" + key, make, key[:40])


def promo_layer(text: str, cy: int) -> Image.Image:
    """Код мелко (правило Матрёшки/Vibe City: мелко, долго, не закрывает) — белый текст с тенью, без плашки."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f = R.font(40, F_TT_BOLD)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    R.draw_line(sh, W / 2, cy + 14 + 3, text, f, (0, 0, 0, 220))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
    R.draw_line(img, W / 2, cy + 14, text, f, (255, 255, 255, 255), stroke=3, sfill=(0, 0, 0, 255))
    return img


def flash_png() -> Path:
    p = R.MW / "layers" / "2521_flash.png"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (W, H), (255, 255, 255, 150)).save(p)
    return p


def card_assets(cw: int, ch: int, r: int = 34) -> tuple[Path, Path]:
    """Маска скругления карточки и её тень (один раз на размер)."""
    d = R.MW / "layers"
    d.mkdir(parents=True, exist_ok=True)
    mp, sp = d / f"2521_mask_{cw}x{ch}.png", d / f"2521_shadow_{cw}x{ch}.png"
    if not mp.exists():
        m = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, cw - 1, ch - 1), r, fill=255)
        m.save(mp)
    if not sp.exists():
        s = Image.new("RGBA", (cw + 120, ch + 120), (0, 0, 0, 0))
        ImageDraw.Draw(s).rounded_rectangle((60, 72, cw + 60, ch + 72), r, fill=(0, 0, 0, 200))
        s.filter(ImageFilter.GaussianBlur(24)).save(sp)
    return mp, sp


# ---------------- лица (текстволл) ----------------
FLOW = ROOT / "downloads" / "2211" / "flow" / "z2"
FACES = [  # (файл, с какой секунды, кадры Veo 24 → 30 кадр в кадр)
    (str(FLOW / "Man_gesturing_silence_2d21f761.mp4"), 0.15, True),
    (str(FLOW / "Man_making_shh_gesture_ec63d3c4.mp4"), 0.15, True),
    (str(FLOW / "Man_making_shushing_gesture_f76904f4.mp4"), 0.15, True),
] + [(str(p), 0.0, False) for p in sorted((ROOT / "downloads" / "2352" / "px").glob("*.mp4"))]


def faces() -> list:
    return [f for f in FACES if Path(f[0]).exists()]


# ---------------- план ----------------
CHAT_TITLE_CY = 268
CARD_Y = {"matr": 410, "vibe": 470}


def plan(game: str, fmt: str, i: int, plat: str, salt: int = 0) -> dict:
    g = GAMES[game]
    L = T[g["lang"]]
    rng = random.Random(f"2521-{game}-{fmt}-{plat}-{i}-{salt}")
    v = dict(game=game, fmt=fmt, i=i, plat=plat, salt=salt)
    zi = rng.randrange(2) if game == "matr" else 0
    v["entry"] = str(entry_path(game, zi))
    v["cap1"], v["cap2"] = rng.randrange(len(L["cap1"])), rng.randrange(len(L["cap2"]))
    v["card"] = rng.choice(["card", "card", "full"])
    if fmt == "chat":
        ci = (i + (3 if plat == "YT" else 0)) % len(L["chats"])
        chat = L["chats"][ci]
        v["chat"] = ci
        v["contact"] = -1 if chat.get("admin") else rng.randrange(len(L["contacts"]))
        v["theme"] = rng.choice(list(THEMES))
        v["title"] = (i // 2 + ci) % len(L["titles"])
        _, _, nf = chat_timeline(chat)
        v["nc"] = nf
        pool = game_pool(game)
        src, a, b = pool[rng.randrange(len(pool))]
        dur = nf / FPS + 0.4
        S = rng.uniform(a, max(a, b - dur))
        v["bg"] = src
        v["S"] = round(S * FPS) / FPS
        cw = 608
        v["bgx"] = rng.randrange(0, 2340 - cw) // 2 * 2
    else:
        wi = (i + (2 if plat == "YT" else 0)) % len(L["walls"])
        v["wall"] = wi
        fs = faces()
        fk = (i * 5 + salt + (1 if plat == "YT" else 0)) % len(fs)
        v["face"] = fk
        v["fmir"] = rng.random() < 0.5
        nw = len(L["walls"][wi].split("|"))
        path, ss, veo = fs[fk]
        avail = int((8.0 - ss) * 24) - 3 if veo else int((vlen(path) - ss) * FPS) - 3
        v["nc"] = min(avail, round((4.3 + 0.28 * nw) * FPS))     # время прочитать стену
        v["fz"] = round(rng.uniform(1.0, 1.12), 3)
    music = sorted((ROOT / "downloads" / "2335" / "music").glob("*.mp3")) if plat == "TT" else sorted(R.FUNNY.glob("*.mp3"))
    tr = music[rng.randrange(len(music))]
    v["track"] = str(tr)
    v["m_ss"] = round(max(0.0, R.music_ss(tr) + rng.uniform(-2, 2)), 2)
    v["ne"] = ENTRY[game]["len"]
    v["nf"] = v["nc"] + v["ne"]
    v["wi"] = rng.randrange(2)
    return v


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    n = v["nf"] * R.SR // FPS
    dur = n / R.SR
    t = np.arange(n, dtype=np.float32) / R.SR
    mu = R.load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    mu *= np.minimum(np.clip(t / 0.15, 0, 1), np.clip((dur - t) / 0.6, 0, 1))[:, None]
    hits = []
    cut = v["nc"] / FPS
    if v["fmt"] == "chat":
        g = GAMES[v["game"]]
        chat = T[g["lang"]]["chats"][v["chat"]]
        ev, copy_f, _ = chat_timeline(chat)
        for e in ev:
            hits.append((R.POP[0 if e["kind"] != "out" else 1], e["f"] / FPS, 0.4, -21.0 if e["kind"] != "out" else -24.0))
        hits.append((R.POP[1], copy_f / FPS, 0.4, -19.0))
    hits.append((R.WHOOSH[v["wi"]], cut - 0.28, 0.9, -19.0))
    hits.append((R.POP[v["wi"]], cut + ENTRY[v["game"]]["ok"] / FPS, 0.5, -15.0))
    sfx = np.zeros_like(mu)
    for path, t_, ln, db in hits:
        s_ = R.load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - R.loud_db(s_)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s_), n - i0)
        if k > 0:
            sfx[i0:i0 + k] += s_[:k]
    mix = mu + sfx
    fo = int(0.35 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
# видеокарта кодирует не больше 8 роликов сразу (лимит NVENC); при свободном процессоре вторая очередь кодирует x264
CPU_ENC = os.environ.get("ENC_2521") == "x264"
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "6M", "-bufsize", "12M",
        "-pix_fmt", "yuv420p", "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709"]
def render(v: dict, dest: Path, keep: Path) -> None:
    game, g = v["game"], GAMES[v["game"]]
    L = T[g["lang"]]
    keep.mkdir(parents=True, exist_ok=True)
    audio(v, keep / "a.wav")
    nc, ne, nf = v["nc"], v["ne"], v["nf"]
    ok_t = ENTRY[game]["ok"] / FPS
    ew, eh = ENTRY[game]["size"]
    cw = 1000 if v["card"] == "card" else (940 if game == "matr" else W)
    chh = round(eh * cw / ew / 2) * 2
    cx = (W - cw) // 2
    cy = CARD_Y[game] if cw < W else CARD_Y[game] - 20
    mp, sp = card_assets(cw, chh, 34 if cw < W else 1)
    c1 = layer(f"cap1|{L['cap1'][v['cap1']]}", lambda: cap_layer(L["cap1"][v["cap1"]], cy - 120, 70))
    c2 = layer(f"cap2|{L['cap2'][v['cap2']]}", lambda: cap_layer(L["cap2"][v["cap2"]], cy - 120, 70))
    bpat, bw_, bh_ = PB.badge_seq(game)
    bcy = min(1540 - PB.CH // 2 - 4, cy + chh + 20 + PB.CH // 2)
    assert PB.bbox_ok(W // 2, bcy), bcy
    ins, pipe = [], None
    if v["fmt"] == "chat":
        chat = L["chats"][v["chat"]]
        contact = L["admin"] if v["contact"] < 0 else L["contacts"][v["contact"]]
        ph = Phone(THEMES[v["theme"]], g["lang"], contact, g["code"])
        tl = layer(f"title|{L['titles'][v['title']]}", lambda: cap_layer(L["titles"][v["title"]], CHAT_TITLE_CY, 60,
                                                                      maxh=130))
        vin = G.gpu_input(Path(v["bg"]), crop=(v["bgx"], 0, 608, 1080), resize=(540, 960))
        shp, fdp = phone_fx()
        ins = ["-ss", f"{v['S']:.4f}", "-t", f"{nc / FPS + 0.5:.3f}", *vin,
               "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{LW_}x{LH_}", "-r", str(FPS), "-i", "pipe:0",
               "-i", str(tl[0]), "-i", str(shp), "-i", str(fdp)]
        head = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={nc},setpts=PTS-STARTPTS,gblur=sigma=10,"
                f"eq=brightness=-0.15:saturation=1.2,scale={W}:{H}:flags=bicubic,setsar=1,format=yuv420p[bg0];"
                f"[bg0][3:v]overlay={SHD_XY[0]}:{SHD_XY[1]}[bgs];[bgs][1:v]overlay={PX}:{PY}:format=auto[c0];"
                f"[c0][4:v]overlay=0:{FADE_Y0}[c1];"
                f"[c1][2:v]overlay={tl[1]}:{tl[2]}[head];")
        pipe = chat_frames(ph, chat)
        k = 5
    else:
        L_w = L["walls"][v["wall"]]
        path, ss, veo = faces()[v["face"]]
        wl = layer(f"wall|{L_w}", lambda: cap_layer(L_w, 560, 52, "outline", 780, 640, F_TT_BOLD))
        z = v["fz"]
        sw_, sh_ = (720, 1280) if veo else (1080, 1920)
        cwf, chf = round(sw_ / z / 2) * 2, round(sh_ / z / 2) * 2
        fm = ",hflip" if v["fmir"] else ""
        sp_ = f"setpts=N/{FPS}/TB" if veo else f"fps={FPS},setpts=PTS-STARTPTS"
        ins = ["-ss", f"{ss:.3f}", "-i", path, "-i", str(wl[0])]
        head = (f"[0:v]{sp_},trim=end_frame={nc},setpts=PTS-STARTPTS,crop={cwf}:{chf},"
                f"scale={W}:{H}:flags=lanczos"
                f"{fm},eq=brightness=-0.04,setsar=1,format=yuv420p[f0];[f0][1:v]overlay={wl[1]}:{wl[2]}[head];")
        k = 2
    ei = k
    ins += ["-i", v["entry"], "-i", str(mp), "-i", str(sp), "-i", str(c1[0]), "-i", str(c2[0]), "-framerate", str(FPS), "-i", bpat,
            "-i", str(flash_png()), "-i", str(keep / "a.wav")]
    sx, sy = cx - 60, cy - 60
    tail = (f"[{ei}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={ne},setpts=PTS-STARTPTS,setsar=1,split[e1][e2];"
            f"[e2]scale={f'{round(480 * ew / eh / 2) * 2}:480' if ew / eh > W / H else '270:-2'},crop=270:480,boxblur=6:2,"
            f"eq=brightness=-0.20:saturation=1.15,scale={W}:{H}:flags=bilinear,setsar=1,format=yuv420p[ebg];"
            f"[e1]scale={cw}:{chh}:flags=lanczos,format=rgba[ec];[{ei + 1}:v]format=gray[mk];"
            f"[ec][mk]alphamerge[card];[ebg][{ei + 2}:v]overlay={sx}:{sy}[eb1];[eb1][card]overlay={cx}:{cy}[eb2];"
            f"[eb2][{ei + 3}:v]overlay={c1[1]}:{c1[2]}:enable='lt(t,{ok_t:.3f})'[eb3];"
            f"[eb3][{ei + 4}:v]overlay={c2[1]}:{c2[2]}:enable='gte(t,{ok_t:.3f})'[eb4];"
            f"[{ei + 5}:v]setpts=PTS-STARTPTS+0.12/TB[bd];"
            f"[eb4][bd]overlay={(W - bw_) // 2}:{bcy - bh_ // 2}:eof_action=repeat,format=yuv420p[entry];"
            f"[head]format=yuv420p[h2];[h2][entry]concat=n=2:v=1:a=0[cat];"
            f"[cat][{ei + 6}:v]overlay=0:0:enable='between(t,{(nc - 2) / FPS:.4f},{(nc + 1.5) / FPS:.4f})',"
            f"format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", head + tail, "-map", "[v]", "-map", f"{ei + 7}:a",
           "-frames:v", str(nf), "-r", str(FPS), *(X264 if CPU_ENC else G.NVENC), *R.LOUD, "-t", f"{nf / FPS:.3f}",
           *G.CLEAN, str(tmp)]
    import contextlib
    from core.gpu_slots import gpu_slot
    with (contextlib.nullcontext() if CPU_ENC else gpu_slot()):
        errf = keep / "ff.err"
        with open(errf, "w", encoding="utf-8") as ef:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE if pipe else subprocess.DEVNULL, stderr=ef)
            if pipe:
                try:
                    for fr in pipe:
                        p.stdin.write(fr)
                except BrokenPipeError:
                    pass
                except BaseException:                         # кадр не дорисовался (нет памяти) — ffmpeg не ждёт вечно
                    p.kill()
                    raise
                finally:
                    try:
                        p.stdin.close()
                    except OSError:
                        pass
            try:
                rc = p.wait(timeout=600)
            except subprocess.TimeoutExpired:
                p.kill()
                raise
    if rc:
        raise RuntimeError("ffmpeg: " + errf.read_text(encoding="utf-8", errors="replace")[-800:])
    tmp.replace(dest)


def _small(args: list, n: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8)
    a = a[: a.size // (96 * 54 * 3) * (96 * 54 * 3)].reshape(-1, 96, 54, 3)[:n]
    return a.astype(np.int16).mean(axis=3)


@functools.lru_cache(maxsize=None)
def _dup_frames(args: tuple, n: int) -> frozenset:
    """Повторы кадров в исходнике (считаются один раз на файл и окно — исходники одни на всю партию)."""
    arr = _small(list(args), n)
    d = np.abs(np.diff(arr, axis=0)).mean(axis=(1, 2))
    return frozenset(i + 1 for i, x in enumerate(d) if x < 0.25)


def src_dups(v: dict) -> set[int]:
    """Кадры ролика, где повтор есть уже в исходнике (игра < 30 к/с, запись экрана): это не фриз сборки.
    Фон переписки не нужен: там любой одиночный повтор не виден (размытая игра) и не считается."""
    nc, ne = v["nc"], v["ne"]
    out = set()
    if v["fmt"] != "chat":
        path, ss, veo = faces()[v["face"]]
        vf = (f"setpts=N/{FPS}/TB" if veo else f"fps={FPS}") + ",scale=54:96"
        out |= {f for f in _dup_frames(("-ss", f"{ss:.3f}", "-i", path, "-vf", vf), 400) if f < nc}
    out |= {nc + f for f in _dup_frames(("-i", v["entry"], "-vf", "scale=54:96"), ne)}
    return out


def check(v: dict, dest: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_frames,width,height", "-of", "json", str(dest)], capture_output=True, text=True)
    st = json.loads(r.stdout)["streams"][0]
    raw = G.bad_frames(dest)
    sd = src_dups(v)
    sd |= {f + k for f in sd for k in (-1, 1)}                         # -ss распаковщика: ±1 кадр
    if v["fmt"] == "chat":                 # фон переписки — сильно размытая игра (<30 к/с): одиночный повтор не виден
        sd |= set(range(v["nc"]))
    bad = [f for f in raw if f not in sd and abs(f - v["nc"]) > 2]      # склейка со вспышкой — не фриз
    ok = st["width"] == W and st["height"] == H and int(st["nb_read_frames"]) == v["nf"] and not bad
    return dict(ok=ok, frames=int(st["nb_read_frames"]), bad=bad, raw=raw)


# ---------------- тесты / партия ----------------
def test(game: str) -> int:
    prep_entry(game)
    d = WK[game] / "test"
    d.mkdir(parents=True, exist_ok=True)
    picks = [("chat", 0, "TT"), ("chat", 2, "YT"), ("chat", 4, "TT"), ("wall", 0, "TT"), ("wall", 4, "YT"),
             ("wall", 3, "TT")]
    t0 = time.time()

    def one(p):
        fmt, i, plat = p
        v = plan(game, fmt, i, plat)
        dest = d / f"{fmt}_{i + 1}_{plat.lower()}.mp4"
        render(v, dest, WK[game] / "keep" / dest.stem)
        return dest, v, check(v, dest)

    with ThreadPoolExecutor(3) as ex:
        out = list(ex.map(one, picks))
    for dest, v, res in out:
        R.log(f"{dest.name}: {v['nf'] / FPS:.1f} с, кадров {res['frames']}/{v['nf']} ok={res['ok']} bad={res['bad'][:8]}")
    (d / "plans.json").write_text(json.dumps([v for _, v, _ in out], ensure_ascii=False, indent=1), encoding="utf-8")
    R.log(f"{GAMES[game]['id']}: тестов {len(out)} за {time.time() - t0:.0f} с")
    return 0


def out_path(game: str, plat: str, i: int, n: int) -> Path:
    g = GAMES[game]
    return (ROOT / "output" / f"{g['id']}_{g['name']}_{g['code']}_{plat}_{n}"
            / f"{g['id']}_{g['name']}_{plat.lower()}_{i + 1:03d}_1.mp4")


def batch(game: str, fmt: str, plat: str, n: int, offset: int, out: str, jobs: int, reverse: bool) -> int:
    """Партия одного формата: файлы offset+1 … offset+n в общей папке платформы. Заявки — на обе машины."""
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    g = GAMES[game]
    if fmt == "chat" and jobs > 1 and not os.environ.get("W2521"):
        # кадры телефона рисует Python: потоки одного процесса ждут друг друга (GIL) — переписку собирают процессы
        argv = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--game", game, "--batch", fmt, "--plat", plat,
                "--n", str(n), "--offset", str(offset), "--out", str(out), "--jobs", "1"] + (["--reverse"] if reverse else [])
        env = dict(os.environ, W2521="1")
        ps = [subprocess.Popen(argv, env=env) for _ in range(jobs)]
        return max(p_.wait() for p_ in ps)
    if shutil.which("nvidia-smi"):
        os.environ.setdefault("GF_HWDEC", "1")                       # проверка готового — распаковка видеокартой
    prep_entry(game)
    PB.badge_seq(game)
    if fmt == "chat":
        phone_fx()
    od = Path(out) if out else ROOT / "output" / f"{g['id']}_{g['name']}_{g['code']}_{plat}_500"
    od.mkdir(parents=True, exist_ok=True)
    cl = Claims(WK[game] / f"claims_{fmt}" / plat)
    keep_root = local_dir(WK[game] / "jobs")
    prog = Progress(f"build_2521_leak.py {game} {fmt} {plat}")
    made, t0 = [0], time.time()

    def one(i):
        key = f"{i:04d}"
        dest = od / f"{g['id']}_{g['name']}_{plat.lower()}_{offset + i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        keep = Path(keep_root) / f"{fmt}_{plat}_{key}"
        for salt in range(6):
            v = plan(game, fmt, i, plat, salt)
            tmp = dest.with_name(dest.stem + ".chk.mp4")
            try:
                render(v, tmp, keep)
                r = check(v, tmp)
                if r["ok"]:
                    tmp.replace(dest)
                    break
                print("брак", fmt, key, salt, r["frames"], r["bad"][:6], flush=True)
            except Exception as e:  # noqa: BLE001
                print("ошибка", fmt, key, salt, str(e)[-300:], flush=True)
            tmp.unlink(missing_ok=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(keep, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"{g['id']} слив {g['name']} {fmt} {plat}: сборка + проверка ({rate:.1f}/мин)",
             len(list(cl.d.glob("*.done"))), n)

    rows = list(range(n))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=list(GAMES), required=True)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--one", help="fmt:i:plat — один ролик в test/")
    ap.add_argument("--batch", choices=("chat", "wall"))
    ap.add_argument("--plat", choices=("TT", "YT"), default="TT")
    ap.add_argument("--n", type=int, default=167)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test(a.game)
    if a.batch:
        return batch(a.game, a.batch, a.plat, a.n, a.offset, a.out, a.jobs, a.reverse)
    if a.one:
        prep_entry(a.game)
        fmt, i, plat = a.one.split(":")
        v = plan(a.game, fmt, int(i), plat)
        dest = WK[a.game] / "test" / f"{fmt}_{int(i) + 1}_{plat.lower()}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        render(v, dest, WK[a.game] / "keep" / dest.stem)
        print(json.dumps(check(v, dest)))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
