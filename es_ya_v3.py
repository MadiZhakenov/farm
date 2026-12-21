"""Яндекс «ES YA» v3: 20 концепций после разбора — Егор с первого кадра, идея крупно поверх видео, конец ≤ 1,2 с,
один цвет на ролик (плашка «ЕГОР СВИРСКИЙ» перекрашивается), настоящий знак Алисы AI, главная — из исходника.

  python es_ya_v3.py <концепция> <ответ> <out.mp4> [--var N]
  python es_ya_v3.py tests [концепции через запятую] [--par N]
"""
from __future__ import annotations

import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_ya as Y
from es_ya_ya import (C, COL, DEV, FPS, H, SS, W, Block, K, Recipe, Spr, ans_block, anim, back, base_blocks, bank, core, ease,
                      load, lowq, pill, put, same_theme, text_img)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/es_ya/tests3"
COL.update({"alice": (122, 85, 255), "lav": (236, 233, 252)})
SRC_CORAL = (215, 105, 85)


# ---------- настоящий знак Алисы AI (favicon alice.yandex.ru: контур-капля #7A55FF в белом квадрате) ----------
_BLOB = [(8, 2.95947), (7.41855, 2.95947, 6.79185, 3.233, 6.11621, 3.83057), (5.44074, 4.42805, 4.76883, 5.30464, 4.11719, 6.39111),
         (3.47035, 7.46959, 3.038, 8.48027, 2.8623, 9.35107), (2.68631, 10.2235, 2.78087, 10.882, 3.08203, 11.3491),
         (3.40576, 11.8512, 3.99095, 12.2783, 4.84863, 12.5806), (5.70299, 12.8816, 6.77936, 13.0405, 8, 13.0405),
         (9.22074, 13.0405, 10.297, 12.8816, 11.1514, 12.5806), (12.0091, 12.2783, 12.5942, 11.8512, 12.918, 11.3491),
         (13.2191, 10.882, 13.3137, 10.2235, 13.1377, 9.35107), (12.962, 8.48029, 12.5296, 7.46956, 11.8828, 6.39111),
         (11.2312, 5.30467, 10.5592, 4.42806, 9.88379, 3.83057), (9.20816, 3.23295, 8.58145, 2.95949, 8, 2.95947)]


def _blob_pts(scale: float) -> list[tuple[float, float]]:
    pts = [(_BLOB[0][0] * scale, _BLOB[0][1] * scale)]
    x0, y0 = _BLOB[0]
    for seg in _BLOB[1:]:
        x1, y1, x2, y2, x3, y3 = seg
        for i in range(1, 25):
            u = i / 24
            a, b, c, d = (1 - u) ** 3, 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u * u, u ** 3
            pts.append(((a * x0 + b * x1 + c * x2 + d * x3) * scale, (a * y0 + b * y1 + c * y2 + d * y3) * scale))
        x0, y0 = x3, y3
    return pts


def alice_logo(d: int, square=True) -> Image.Image:
    s = d * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    k = s / 16
    if square:
        dr.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(3 * k), fill=(255, 255, 255, 255))
        pts, w = _blob_pts(k), 1.4 * k
    else:
        k2 = s / 12.4
        pts = [((x / k2 - 8) * k2 + s / 2, (y / k2 - 8) * k2 + s / 2) for x, y in _blob_pts(k2)]
        w = 1.3 * k2
    r = w / 2
    for i in range(len(pts)):                      # круглая кисть вдоль контура — ровная линия без зубцов
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (r * 0.25)))
        for j in range(n):
            x, y = x0 + (x1 - x0) * j / n, y0 + (y1 - y0) * j / n
            dr.ellipse([x - r, y - r, x + r, y + r], fill=(122, 85, 255, 255))
    return im.resize((d, d), Image.LANCZOS)


_logo0 = Y.logo


def logo(kind: str, d: int) -> Image.Image:
    if kind == "alice":
        return alice_logo(d)
    if kind == "alice_flat":
        return alice_logo(d, square=False)
    return _logo0(kind, d)


Y.logo = logo
Y.alice_logo = alice_logo


# ---------- плашка «ЕГОР СВИРСКИЙ / КОМИК» в цвет ролика ----------
BOX_JSON = ROOT / "output/_work/es_ya/fix/plate_boxes2.json"
PX0, PY0, PX1, PY1 = 0, 1380, 840, 1640


def plate_boxes() -> dict:
    """Кадр исходника (25 к/с) → рамка плашки [x0, y0, x1, y1] (кадры 0–3,2 с), один раз из видео."""
    if BOX_JSON.exists():
        return {int(k): v for k, v in json.loads(BOX_JSON.read_text()).items()}
    raw = subprocess.run(["ffmpeg", "-v", "error", "-t", "3.2", "-i", str(core.SRC), "-vf", f"crop={PX1 - PX0}:{PY1 - PY0}:{PX0}:{PY0}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    n = len(raw) // ((PX1 - PX0) * (PY1 - PY0) * 3)
    a = np.frombuffer(raw, np.uint8)[:n * (PX1 - PX0) * (PY1 - PY0) * 3].reshape(n, PY1 - PY0, PX1 - PX0, 3).astype(np.int16)
    out = {}
    for i in range(n):
        f = a[i]
        cor = (np.abs(f - np.array(SRC_CORAL)).max(axis=2) < 45)
        wht = f.min(axis=2) > 215
        m = cor | wht
        cols = np.nonzero(m.sum(axis=0) >= 6)[0]
        rows = np.nonzero(cor.sum(axis=1) >= 20)[0]
        if cor.sum() < 400 or not len(cols) or not len(rows):
            continue
        x0, x1 = int(cols.min()) + PX0 - 4, int(cols.max()) + PX0 + 5
        y0, y1 = int(rows.min()) + PY0 - 4, int(PY0 + rows.max()) + 5
        out[i] = [x0, y0, x1, y1, x0, y1, min(x1, x0 + 250), y1 + 86]   # плашка имени + «КОМИК» (под ней, слева)
    BOX_JSON.write_text(json.dumps(out))
    return out


class Tint(Block):
    """Перекраска коралловой плашки исходника в цвет ролика (смесь «коралл ↔ белый» и «коралл ↔ тёмный»)."""

    def draw(self, fr, t, P):
        if t >= 3.3:
            return
        bx = self.cache.get("bx")
        if bx is None:
            bx = self.cache["bx"] = plate_boxes()
        b = bx.get(int(round(t * 25)))
        if not b:
            return
        # плашка имени — строго y 1396–1533, «КОМИК» — левые 250 px под ней (ниже — руки, их не красим)
        self._tint(fr, [b[0], max(b[1], 1394), b[2], min(b[3], 1534)])
        if b[3] > 1560:
            self._tint(fr, [b[0], 1534, min(b[0] + 250, b[2]), 1610])

    def _tint(self, fr, b):
        x0, y0, x1, y1 = max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3])
        if x1 <= x0 or y1 <= y0:
            return
        reg = fr[y0:y1, x0:x1].float()
        c = torch.tensor(SRC_CORAL, device=DEV, dtype=torch.float32)
        tg = torch.tensor(C(self.d.get("color", "alice"))[:3], device=DEV, dtype=torch.float32)
        wv = c - 255.0
        a1 = ((reg - 255.0) * wv).sum(-1, keepdim=True) / (wv * wv).sum()
        r1 = (reg - (255.0 + a1 * wv)).norm(dim=-1, keepdim=True)
        a2 = (reg * c).sum(-1, keepdim=True) / (c * c).sum()
        r2 = (reg - a2 * c).norm(dim=-1, keepdim=True)
        use1 = r1 <= r2
        al = torch.where(use1, a1, a2).clamp(0, 1)
        res = torch.where(use1, r1, r2)
        w = ((34 - res) / 14).clamp(0, 1) * (al > 0.12).float()
        out = reg + w * al * (tg - c)
        fr[y0:y1, x0:x1] = out.to(fr.dtype)


K.BLOCKS["tint"] = Tint


# ---------- общие части v3 ----------
MUSIC = Y.MUSIC
HOOK_Y = 960          # грудь Егора: лицо выше (≤ 560), руки и плашка ниже (≥ 1400)


def big(text, at, until, y=HOOK_Y, size=128, color="white", acc="coral", w=820, in_="up", sfx=None, out="fade", **kw):
    d = {"type": "big", "text": text, "at": at, "until": until, "y": y, "size": size, "color": color, "acc": acc, "w": w, "in": in_,
         "out": out, "shadow": True, "lh": 0.95}
    if sfx:
        d["sfx"] = sfx
    d.update(kw)
    return d


def small(text, at, until, y, size=48, color="white", font="bold", in_="up", **kw):
    d = {"type": "plate", "text": text, "at": at, "until": until, "y": y, "size": size, "color": color, "font": font, "in": in_,
         "shadow": True}
    d.update(kw)
    return d


def end_pack(world="ya", dur=2.5, slogan=None):
    """Финальный пэкшот 2,5 с (юзер 16.12: 1,2 с — «не успеваешь увидеть»)."""
    if world == "alice":
        return {"dur": dur, "bg": "lav", "in": "up", "blocks": [
            {"type": "logo", "kind": "alice", "d": 170, "x": 540, "y": 800, "at": 0.05, "in": "pop", "sfx": "pop"},
            {"type": "big", "text": "Алиса AI\nв Поиске", "upper": False, "font": "bold", "color": "ink", "size": 104, "lh": 1.0,
             "y": 1020, "at": 0.12, "in": "up"},
            {"type": "plate", "text": slogan or "ya.ru", "font": "medium", "size": 44, "color": "gray", "y": 1220, "at": 0.25,
             "in": "fade", "shadow": False},
            {"type": "zp", "color": "gray", "shadow": False}]}
    return {"dur": dur, "bg": "coral", "in": "up", "blocks": [
        {"type": "logo", "kind": "ya_inv", "d": 170, "x": 540, "y": 800, "at": 0.05, "in": "pop", "sfx": "pop"},
        {"type": "big", "text": "Поиск\nс Алисой AI", "upper": False, "font": "bold", "size": 100, "lh": 1.0, "y": 1020, "at": 0.12},
        {"type": "plate", "text": slogan or "ya.ru", "font": "medium", "size": 46, "y": 1220, "at": 0.25, "in": "fade", "shadow": False},
        {"type": "zp"}]}


def R(world, blocks, subs_hide=None, post=None, subs=None, **kw):
    """Рецепт: перекраска плашки + блоки + подписи Егора (скрыты, пока на груди крупный текст) + «0+» + пэкшот."""
    sb = dict(subs or {})
    if subs_hide:
        sb["hide"] = subs_hide
    tint = [{"type": "tint", "color": "alice" if world == "alice" else "coral", "at": 0, "until": 3.3}]
    r = {"music": MUSIC, "music_db": -21, "blocks": tint + base_blocks(blocks, subs=sb), "post": post or end_pack(world)}
    r.update(kw)
    return r


def core_q(a):
    return K.q_core(a["q"])


ROLE = {"Растения и дача": "ДАЧНИКОВ", "Машина": "ВОДИТЕЛЕЙ", "Питомцы": "ХОЗЯЕВ\nПИТОМЦЕВ", "Дети и учёба": "РОДИТЕЛЕЙ",
        "Работа и письма": "ТЕХ, КТО\nВ ОФИСЕ", "Ужин из того, что есть": "ТЕХ, КТО\nГОТОВИТ", "Путешествия и поездки": "ПУТЕШЕСТВЕННИКОВ",
        "Спорт и форма": "ТЕХ, КТО\nЗА СПОРТ", "Хобби и творчество": "ТЕХ, КТО\nТВОРИТ", "Дом и уборка": "ТЕХ, КТО\nЗА ЧИСТОТУ",
        "Стиль и уход": "ТЕХ, КТО\nЗА СТИЛЬ", "Новый год": "ТЕХ, КТО\nЖДЁТ НОВЫЙ ГОД"}


# ---------- 20 концепций ----------
def c_hard(a, rnd):
    return R("ya", [big("ИИ —\nэто *сложно?*", 0.05, 3.05, sfx="thud", in_="pop"),
                    big("*Проще*,\nчем кажется", 3.1, 5.25, in_="pop", sfx="thud"),
                    big("*Проще*,\nчем кажется", "egor+0.9", "end", in_="pop", sfx="thud")],
             subs_hide=[[0, 5.25], ["egor+0.9", "end"]])


def c_real(a, rnd):
    return R("ya", [pill(lowq(a["q"]), y=HOOK_Y, at=0.05, until=3.05, typ=(0.15, 1.5), size=42, w=880, press=2.2),
                    big(Y.pun(a), "egor+0.9", "end", size=136, in_="pop", sfx="thud")],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("ya", slogan="Реально помогает."))


def c_lesson(a, rnd):
    bar = []
    for a_, b_ in ((3.1, 11.75), ("egor", "end")):        # внизу над руками, когда на экране Егор (не на лице и не на телефоне)
        bar += [{"type": "plate", "text": "Урок 1 из 1", "font": "bold", "size": 40, "y": 1440, "at": a_, "until": b_,
                 "in": "fade", "shadow": True},
                {"type": "progress", "y": 1495, "at": a_, "until": b_, "t0": 0.0, "t1": "t_out"}]
    return R("ya", bar + [small("Курс по работе с ИИ", 0.05, 3.05, HOOK_Y - 150, 52),
                          big("Длительность —\n*20 секунд*", 0.2, 3.05, size=104, sfx="thud"),
                          {"type": "logo", "kind": "check", "d": 150, "y": 820, "at": "egor+0.9", "in": "pop", "sfx": "thud"},
                          big("Курс *пройден*", "egor+1.0", "end", y=1010, size=112)],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("ya", slogan="Урок 1 из 1 · ya.ru"))


def c_typed(a, rnd):
    return R("ya", [pill(lowq(a["q"]), y=HOOK_Y - 60, at=0.05, until=5.25, typ=(0.1, 1.4), size=44, w=900),
                    small("Ответ — через 20 секунд", 1.7, 5.25, HOOK_Y + 110, 46, color="white")],
             subs_hide=[[0, 5.25]])


class Progress(Block):
    """Полоса прогресса урока: заполняется от at до until (белая на полупрозрачной)."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.3, 0.2)
        if not st:
            return
        al = st[0]
        t0 = K.T(self.d.get("t0", self.span[0]), self.R.names)
        t1 = K.T(self.d.get("t1", self.span[1]), self.R.names)
        k = min(1.0, max(0.0, (t - t0) / max(0.1, t1 - t0)))
        y, x0, x1 = int(self.d.get("y", 312)), 240, 840
        fr[y - 5:y + 5, x0:x1] = fr[y - 5:y + 5, x0:x1] * (1 - 0.35 * al) + 255 * 0.35 * al
        xe = x0 + int((x1 - x0) * k)
        if xe > x0:
            c = torch.tensor(C("coral")[:3], device=DEV, dtype=fr.dtype)
            fr[y - 5:y + 5, x0:xe] = fr[y - 5:y + 5, x0:xe] * (1 - al) + c * al


K.BLOCKS["progress"] = Progress


class RingV3(Recipe):
    """«С конца»: «Поздравляю! Теперь вы умеете пользоваться ИИ» (исходник 32,4–35,55) с надписью → курс с начала."""
    SRC0, SRC1 = 32.4, 35.55

    def pre_s(self, P):
        return self.SRC1 - self.SRC0

    def pre_frames(self, P):
        self._ready(P)
        rd = core.Reader(self.SRC0, self.SRC1 + 0.1)
        top = Spr(text_img("Через 30 секунд", "bold", 58, "white", max_w=820, shadow=True))
        bigs = Spr(text_img("это *вы*", "heavy", 150, "white", "coral", max_w=820, shadow=True, upper=True))
        zp = Spr(text_img("0+", "medium", 30, "white", max_w=200))
        n = int(round((self.SRC1 - self.SRC0) * FPS))
        for f in range(n):
            t = f / FPS
            fr = rd.at(self.SRC0 + t).half().clone()
            k = min(1.0, t / 0.25)
            put(fr, top, 540, HOOK_Y - 120, 1, k)
            if t > 0.45:
                k2 = min(1.0, (t - 0.45) / 0.2)
                put(fr, bigs, 540, HOOK_Y + 40, 0.6 + 0.4 * back(k2), min(1, k2 * 2))
            put(fr, zp, 905, 228, 1, 0.85)
            yield fr
        rd.close()

    def extra_sfx(self, P):
        out = super().extra_sfx(P)
        v = core._wav(core.VOC, self.SRC0, self.SRC1 - self.SRC0)
        n = int(0.04 * K.SR)
        v[-n:] *= np.linspace(1, 0, n)[:, None]
        out.append((0.0, v * 1.0))
        out.append((0.45, K.sfx2("thud", np.random.default_rng(1))))
        out.append((self.SRC1 - self.SRC0, K.sfx2("whoosh", np.random.default_rng(2))))
        return out


def c_ring(a, rnd):
    r = R("ya", [], post=end_pack("ya"))
    r["_cls"] = "ring3"
    return r


def c_newyear(a, rnd):
    return R("ya", [{"type": "snow", "at": 0, "until": 11.75},
                    small("Что спросить", 0.05, 3.05, HOOK_Y - 130, 56),
                    big("перед\n*Новым годом?*", 0.2, 3.05, y=HOOK_Y + 30, size=116, sfx="thud"),
                    {"type": "snow", "at": "t_out", "until": "end"},
                    big("С\u00a0*наступающим!*", "egor+0.9", "end", size=112, in_="pop", sfx="thud")],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("ya", slogan="С наступающим! · ya.ru"))


def c_role(a, rnd):
    role = ROLE.get(a.get("theme"), "ТЕХ, КТО\nЛЮБИТ СПРАШИВАТЬ")
    return R("ya", [small("Для", 0.75, 3.05, HOOK_Y - 170, 60),
                    big(f"*{role}*" if "\n" not in role else "*" + role.replace("\n", "*\n*") + "*", 0.85, 3.05, size=120, sfx="thud"),
                    pill(lowq(a["q"]), y=HOOK_Y, at=3.1, until=5.25, typ=(0.05, 1.1), size=40, w=880)],
             subs_hide=[[0.75, 5.25]])


def c_naive(a, rnd):
    return R("ya", [big("Неловко\nспросить?", 0.05, 3.05, size=124, in_="pop", sfx="thud"),
                    big("У Поиска —\n*можно*", 3.1, 5.25, size=124, in_="pop", sfx="thud"),
                    pill(lowq(a["q"]), y=HOOK_Y + 230, at=3.3, until=5.25, typ=(0.05, 1.0), size=38, w=860)],
             subs_hide=[[0, 5.25]], post=end_pack("ya", slogan="Спросите — найдётся."))


def c_parents(a, rnd):
    return R("ya", [big("Покажите\nэто *родителям*", 0.05, 3.05, size=116, in_="pop", sfx="thud"),
                    {"type": "bubble", "text": "Мам, смотри — это проще, чем кажется", "side": "right", "bg": "coral", "fg": "white",
                     "y": 820, "at": "egor+0.9", "until": "end", "size": 46, "w": 760, "sfx": "pop"},
                    {"type": "bubble", "text": "Получилось! Спасибо", "side": "left", "name": "Мама", "y": 1030,
                     "at": "egor+1.6", "until": "end", "size": 46, "w": 760, "sfx": "pop"}],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("ya", slogan="Перешлите тем, кто думает, что это сложно"))


def c_curious(a, rnd):
    q = a["q"].rstrip("?") + "?"
    return R("ya", [small("А вы знаете,", 0.05, 3.05, HOOK_Y - 180, 60),
                    big(q, 0.2, 3.05, size=96 if len(q) < 30 else 80, w=860, upper=False, font="bold", sfx="thud"),
                    big("Когда\n*интересно*", "egor+0.9", "end", size=124, in_="pop", sfx="thud")],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("ya", slogan="Когда интересно — ya.ru"))


def c_alice(a, rnd):
    return R("alice", [{"type": "logo", "kind": "alice", "d": 150, "y": HOOK_Y - 190, "at": 0.05, "until": 3.05, "in": "pop",
                        "sfx": "pop"},
                       big("Новая\n*Алиса AI*", 0.15, 3.05, y=HOOK_Y + 50, size=132, acc="lilac"),
                       big("Ответит\n*на любой вопрос*", 3.1, 5.25, size=112, acc="lilac", in_="pop", sfx="thud"),
                       big("Спросите\n*Алису AI*", "egor+0.9", "end", size=118, acc="lilac", in_="pop", sfx="thud")],
             subs_hide=[[0, 5.25], ["egor+0.9", "end"]], post=end_pack("alice"))


def c_when(a, rnd):
    return R("alice", [small("Когда нужно", 0.05, 3.05, HOOK_Y - 170, 60, color="lilac"),
                       big(core_q(a), 0.2, 3.05, size=96, w=860, upper=False, font="bold", sfx="thud"),
                       big("Алиса AI\n*подскажет*", "egor+0.9", "end", size=116, acc="lilac", in_="pop", sfx="thud")],
             subs_hide=[[0, 3.05], ["egor+0.9", "end"]], post=end_pack("alice"))


def c_split(a, rnd):
    q = a["q"]
    b = [{"type": "panel", "box": [0, 1060, W, H], "color": "lav", "radius": 56, "at": 0.15, "until": 11.7, "in": "up", "out": "fade"},
         {"type": "logo", "kind": "alice", "d": 74, "x": 200, "y": 1140, "at": 0.3, "until": 11.7, "in": "pop"},
         {"type": "plate", "text": "Алиса AI", "font": "bold", "size": 40, "color": "ink", "x": 330, "y": 1140, "at": 0.3, "until": 11.7,
          "shadow": False},
         {"type": "bubble", "text": q, "side": "right", "bg": "alice", "fg": "white", "y": 1290, "at": 0.8, "until": 11.7, "size": 46,
          "w": 760, "sfx": "pop"},
         {"type": "dots", "y": 1460, "at": 1.5, "until": 2.4},
         ans_block(a, y=1410, at=2.4, until=11.7, n=2, size=40, w=940, kind="alice", stream=1.6, anchor="top")]
    return R("alice", b, subs={"y": 960}, post=end_pack("alice"))


def c_screen(a, rnd):
    r = Y.r_screen(a, rnd)
    r["blocks"] = [{"type": "tint", "color": "coral", "at": 0, "until": 3.3},
                   big("Как пользоваться ИИ —\nза *20 секунд*", 0.05, 3.05, size=100, sfx="thud")] + r["blocks"]
    for b in r["blocks"]:
        if b["type"] == "subs":
            b["hide"] = [[0, 3.05]]
    r["post"] = end_pack("ya")
    return r


def c_myth(a, rnd):
    return R("ya", [small("Миф:", 0.05, 3.05, HOOK_Y - 190, 60, color="white"),
                    big("для ИИ нужно\nразбираться\nв технике", 0.15, 3.05, size=104, strike=2.6, sfx="thud"),
                    small("Факт:", 3.1, 5.25, HOOK_Y - 190, 60, color="coral"),
                    big("достаточно\n*задать вопрос*", 3.15, 5.25, size=110, in_="pop", sfx="thud")],
             subs_hide=[[0, 5.25]])


def c_before(a, rnd):
    return R("ya", [small("Раньше:", 0.05, 3.05, HOOK_Y - 190, 60),
                    big("10 вкладок\nи форумы", 0.15, 3.05, size=120, sfx="thud"),
                    small("Теперь:", 3.1, 5.25, HOOK_Y - 190, 60, color="coral"),
                    big("*один вопрос*", 3.15, 5.25, size=124, in_="pop", sfx="thud"),
                    big("Готовый ответ —\n*за секунды*", "egor+0.9", "end", size=104, in_="pop", sfx="thud")],
             subs_hide=[[0, 5.25], ["egor+0.9", "end"]])


NICKS = ["marina_k", "olga.petrova", "sergey_m", "anna_lis", "dima_v", "katya_s", "igor_77", "lena.zh"]


def c_comment(a, rnd):
    nick = rnd.choice(NICKS)
    return R("ya", [{"type": "comment", "nick": nick, "text": f"Егор, а как спросить у ИИ: {lowq(a['q'])}", "y": HOOK_Y - 20,
                     "at": 0.05, "until": 3.6, "in": "pop", "sfx": "pop"}],
             subs_hide=[[0, 3.6]])


class Comment(Block):
    """Карточка «Ответ пользователю» (белая, как ответ на комментарий в коротких видео)."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.3, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d

        def make():
            w = 860 * SS
            f1 = K.font("medium", 34 * SS)
            body = text_img(d["text"], "bold", 46, "ink", max_w=770, shadow=False, align="left", lh=1.12)
            bb = body.getbbox() or (0, 0, body.width, body.height)
            body = body.crop((bb[0], bb[1], bb[2], bb[3]))
            h = int((100 + body.height + 34) * SS)
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=34 * SS, fill=(255, 255, 255, 255))
            dr.ellipse([36 * SS, 30 * SS, 86 * SS, 80 * SS], fill=C("coral"))
            dr.text((61 * SS, 55 * SS), d["nick"][0].upper(), font=K.font("bold", 30 * SS), fill=(255, 255, 255), anchor="mm")
            dr.text((104 * SS, 55 * SS), f"Ответ пользователю {d['nick']}", font=f1, fill=(120, 120, 128), anchor="lm")
            big_ = body.resize((body.width * SS, body.height * SS), Image.LANCZOS)
            im.alpha_composite(big_, (int(38 * SS), int(100 * SS)))
            im = im.resize((w // SS, h // SS), Image.LANCZOS)
            return K._shadow(im, 18, 0.35, (0, 8))
        s = self.spr("c", make)
        put(fr, s, 540 + dx, d.get("y", 960) + dy, sc, al)


K.BLOCKS["comment"] = Comment


class BigSubs(Block):
    """Речь Егора крупным капсом по 1–3 слова (YS Display Heavy), ключевые слова — кораллом."""
    KEY = ("ИИ", "СЛОЖНО", "ЯНДЕКС", "КУРС", "ИНТЕЛЛЕКТОМ", "ПОГНАЛИ", "YA.RU", "ВОПРОС", "НАЙТИ", "ОТВЕТ", "ПОЗДРАВЛЯЮ",
           "НЕЙРОСЕТЬ", "ГОТОВЫЙ")

    def draw(self, fr, t, P):
        if P is None:
            return
        if "ch" not in self.cache:
            self.cache["ch"] = Y.speech_chunks(P)
        cur = next((c for c in self.cache["ch"] if c[0] <= t < c[1]), None)
        if not cur:
            return
        t0, _, txt = cur
        k = min(1.0, (t - t0) / 0.14)
        if 15.0 <= t < 20.6:                           # Егор держит телефон: между лицом и экраном мало места — обычные титры
            s = self.spr(("s", txt), lambda: text_img(txt, "tbold", 52, "white", max_w=780, lh=1.05, shadow=True))
            put(fr, s, 540, 790, 0.9 + 0.1 * back(k), min(1.0, k * 2))
            return
        if not (t < 11.75 or t >= P.t_out + 0.25):
            return
        words = [("*" + w + "*") if any(k_ in w.upper() for k_ in self.KEY) else w for w in txt.split()]
        # короткий предлог/союз не остаётся один на строке: склеиваем со следующим словом неразрывным пробелом
        i = 0
        while i < len(words) - 1:
            if len(words[i].strip("*,.")) <= 2 and not words[i].startswith("*") and not words[i + 1].startswith("*"):
                words[i:i + 2] = [words[i] + "\u00a0" + words[i + 1]]
            elif len(words[i].strip("*,.")) <= 2 and not words[i].startswith("*") and words[i + 1].startswith("*"):
                words[i:i + 2] = ["*" + words[i] + "\u00a0" + words[i + 1][1:]]
            i += 1
        def fit():                                     # длинное слово не переносится — уменьшаем кегль, пока влезает в 800
            for sz in range(96, 47, -4):
                im = text_img(" ".join(words), "heavy", sz, "white", "coral", max_w=800, lh=0.95, shadow=True, upper=True)
                if im.width <= 880:
                    return im
            return im
        s = self.spr(txt, fit)
        put(fr, s, 540, HOOK_Y + 60, 0.85 + 0.15 * back(k), min(1.0, k * 2))


K.BLOCKS["bigsubs"] = BigSubs


def c_bigsubs(a, rnd):
    r = R("ya", [{"type": "bigsubs"}], subs_hide=[[0, 999]])
    return r


def c_any(a, rnd):
    ex = same_theme(a, 1, rnd) + [x for x in rnd.sample(bank(), 6) if x.get("theme") != a.get("theme")][:1]
    b = [big("Один Поиск —\n*любая ситуация*", 0.05, 3.05, size=112, in_="pop", sfx="thud")]
    for i, e in enumerate(ex[:2]):
        b.append(pill(lowq(e["q"]), y=850 + 150 * i, at=f"egor+{0.7 + 0.45 * i:.2f}", until="end", typ=None, size=36, w=860,
                      cursor=False, in_="pop", sfx="pop"))
    b.append(big("В любой\n*ситуации*", "egor+1.7", "end", y=1230, size=104, in_="pop", sfx="thud"))
    return R("ya", b, subs_hide=[[0, 3.05], ["egor+0.7", "end"]], post=end_pack("ya", slogan="Реально помогает."))


def c_askyou(a, rnd):
    post = {"dur": 2.5, "bg": "coral", "in": "up", "blocks": [
        {"type": "big", "text": "А что спросите\nвы?", "upper": False, "font": "bold", "size": 96, "lh": 1.0, "y": 820, "at": 0.05},
        pill("", y=1050, at=0.15, typ=None, size=44, w=860, cursor=True, ph=""),
        {"type": "plate", "text": "ya.ru", "font": "medium", "size": 46, "y": 1230, "at": 0.25, "in": "fade", "shadow": False},
        {"type": "zp"}]}
    return R("ya", [big("Задайте ИИ\n*свой вопрос*", 0.05, 3.05, size=116, in_="pop", sfx="thud"),
                    small("покажем как — за 30 секунд", 0.4, 3.05, HOOK_Y + 160, 46)],
             subs_hide=[[0, 3.05]], post=post)


CONCEPTS = {  # имя: (функция, тестовый вопрос, название)
    "hard": (c_hard, "107", "Думаете, ИИ — это сложно?"),
    "real": (c_real, "32", "Реально помогает"),
    "lesson": (c_lesson, "304", "Курс: 1 урок, 20 секунд"),
    "typed": (c_typed, "233", "Вопрос с первого кадра"),
    "ring": (c_ring, "312", "С конца: «Поздравляю!»"),
    "newyear": (c_newyear, "410", "Новогодний"),
    "role": (c_role, "грядки", "Для дачников / водителей / родителей…"),
    "naive": (c_naive, "296", "Неловко спросить?"),
    "parents": (c_parents, "26", "Покажите это родителям"),
    "curious": (c_curious, "405", "Когда интересно"),
    "alice": (c_alice, "416", "Новая Алиса AI"),
    "when": (c_when, "194", "Когда нужно… (Алиса AI)"),
    "screen": (c_screen, "318", "Экран крупно"),
    "myth": (c_myth, "362", "Миф / факт"),
    "before": (c_before, "103", "Раньше / теперь"),
    "comment": (c_comment, "186", "Вопрос из комментариев"),
    "bigsubs": (c_bigsubs, "311", "Крупные титры по словам"),
    "any": (c_any, "431", "В любой ситуации"),
    "askyou": (c_askyou, "26", "А что спросите вы?"),
}


def make_recipe(name, a, var=0):
    import hashlib
    rnd = random.Random(int(hashlib.sha1(f"{name}|{a['q']}|{var}".encode()).hexdigest()[:8], 16))
    r = CONCEPTS[name][0](a, rnd)
    cls = RingV3 if r.pop("_cls", None) == "ring3" else Recipe
    return cls(r, a, var)


def render_one(name, sel, out: Path, var=0):
    import es_ya_cache
    a = load(sel)
    st = es_ya_cache.states(a)
    Rc = make_recipe(name, a, var)
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    core.render(a, st, out, hooks=Rc, seed=var)
    print(f"{name}: «{a['q']}» {time.time() - t0:.0f} с → {out}", flush=True)


def progress(done, total, stage):
    p = ROOT / "output/_work/_qa_progress"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{os.getpid()}.json").write_text(json.dumps({"name": "ES YA v3 — 20 тестов", "stage": stage, "done": done, "total": total,
                                                       "ts": time.time()}, ensure_ascii=False), encoding="utf-8")


def live_renders() -> int:
    """Сколько сборок es_ya_v3 идёт сейчас (в том числе запущенных не этим процессом) — по выходным файлам."""
    import psutil
    outs = set()
    for pr in psutil.process_iter(["name", "cmdline"]):
        try:
            cl = pr.info["cmdline"] or []
        except Exception:
            continue
        if any(c.endswith("es_ya_v3.py") for c in cl) and "tests" not in cl and cl and cl[-1].endswith(".mp4"):
            outs.add(cl[-1])
    return len(outs)


def tests(names=None, par=4):
    names = names or list(CONCEPTS)
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = [(n, CONCEPTS[n][1], OUT / f"{list(CONCEPTS).index(n) + 1:02d}_{n}.mp4") for n in names]
    jobs = [j for j in jobs if not j[2].exists()]
    total, running, done, fails = len(jobs), [], 0, []
    progress(0, total, "сборка")
    while jobs or running:
        while jobs and live_renders() < par:
            n, sel, out = jobs.pop(0)
            log = open(OUT / f"{out.stem}.log", "w", encoding="utf-8")
            p = subprocess.Popen([sys.executable, "-X", "utf8", __file__, n, sel, str(out)], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
            running.append((p, n, out, log))
            time.sleep(2)
        for it in list(running):
            p, n, out, log = it
            if p.poll() is not None:
                running.remove(it)
                log.close()
                done += 1
                if p.returncode != 0 or not out.exists():
                    fails.append(n)
                print(f"[{done}/{total}] {n} {'ok' if p.returncode == 0 else 'ОШИБКА'}", flush=True)
                progress(done, total, "сборка")
        time.sleep(0.5)
    progress(total, total, "готово")
    print("ошибки:", fails or "нет", flush=True)


def main():
    av = sys.argv[1:]
    args = [x for i, x in enumerate(av) if not x.startswith("--") and not (i and av[i - 1] in ("--var", "--par"))]
    var = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    par = int(sys.argv[sys.argv.index("--par") + 1]) if "--par" in sys.argv else 6
    if args and args[0] == "tests":
        tests(args[1].split(",") if len(args) > 1 else None, par)
        return
    render_one(args[0], args[1], Path(args[2]), var)


if __name__ == "__main__":
    main()
