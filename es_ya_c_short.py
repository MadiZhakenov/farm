"""ES YA #46 «Короткий удар 15 с»: своя сборка 15 с — Х (сокр.) → быстрый набор → Н → Г → Ф, крупная типографика.

Голос — только фразы Егора из vocals.wav, резка по границам слов (asr_words.json):
  «для тех, кто думает, что ИИ это сложно» (0.86–3.90) · «Погнали!» (9.80–10.58) · «Нажимаем кнопку Найти» (26.12–27.80)
  · «Всё, нейросеть выдаёт готовый ответ…» (28.26–32.20) · «Поздравляю, теперь вы умеете пользоваться ИИ» (32.42–35.55).
Кадры Егора синхронны голосу, наезды ≤ 1.32 (резкие на ударных словах), телефон — наш (es_ya_phone), набор 1.2 с.
Переменные: вопрос (короткий, ≤ 30 знаков), слова-ударения хука, цвет акцента (жёлтый/красный), бит, финальная карточка.
  python es_ya_c_short.py output/_work/es_ya/tests/ans_short.json 0 output/_work/es_ya/tests/46_short.mp4
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

from es_ya_core import ROOT, DEV, H, W, FPS, SR, VOC, Reader, Device, blur, ease, sfx, _wav
from es_ya_c_syllabus import fnt, tt, blend, RED, YEL

MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID/trap_591318.mp3"
FACE = (560, 360)            # якорь наезда — лицо Егора
PH_SC, PH_TOP = 0.86, 362
# (источник a, b) → время в ролике
V_HOOK, V_GO, V_N, V_G, V_F = (0.86, 3.90, 0.0), (9.80, 10.58, 3.04), (26.12, 27.80, 5.62), (28.26, 32.20, 7.40), (32.42, 35.55, 11.36)
T_PH_IN, T_HOME, T_TYPE, TYPE_S = 3.82, 3.82, 4.32, 1.2
T_TAP = 6.62
T_STREAM, T_FULL, T_PH_OUT = 7.58, 9.6, 11.22
T_END = V_F[2] + V_F[1] - V_F[0]          # 14.49
TOTAL = 15.0


def text_tile(s: str, size: int, col, font="display-heavy", maxw=800, shadow=True, pill=None):
    f = fnt(font, size)
    while ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(s, font=f) > maxw - (40 if pill else 0) and size > 30:
        size -= 4
        f = fnt(font, size)
    tw = int(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(s, font=f))
    pad = 30
    im = Image.new("RGBA", (tw + 2 * pad + (40 if pill else 0), int(size * 1.25) + 2 * pad), (0, 0, 0, 0))
    ox = pad + (20 if pill else 0)
    if pill:
        ImageDraw.Draw(im).rounded_rectangle((pad, pad - 4, pad + tw + 40, pad + int(size * 1.18)), int(size * 0.3), fill=pill)
    elif shadow:
        sh = Image.new("L", im.size, 0)
        ImageDraw.Draw(sh).text((ox + 3, pad + 6), s, font=f, fill=170)
        sh = sh.filter(ImageFilter.GaussianBlur(9))
        im.putalpha(sh)
        im = Image.composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), Image.new("RGBA", im.size, (0, 0, 0, 0)), sh)
    ImageDraw.Draw(im).text((ox, pad - int(size * 0.02)), s, font=f, fill=col)
    return tt(im)


def pop(t: float, dur=0.16) -> tuple[float, float]:
    """(альфа, масштаб) появления с перелётом."""
    if t < 0:
        return 0.0, 1.0
    p = min(1.0, t / dur)
    return ease(p * 1.5), 0.6 + 0.4 * p + 0.12 * math.sin(math.pi * p)


def zoom(img: torch.Tensor, z: float, cx=FACE[0], cy=FACE[1]) -> torch.Tensor:
    if z <= 1.001:
        return img.half()
    w, h = W / z, H / z
    x0, y0 = cx - cx / z, cy - cy / z
    x0i, y0i = int(x0), int(y0)
    crop = img[y0i:y0i + int(math.ceil(h)) + 1, x0i:x0i + int(math.ceil(w)) + 1].permute(2, 0, 1)[None].float()
    return F.interpolate(crop, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


class Short:
    def __init__(self, a, st):
        self.a, self.st = a, st
        cap = lambda s, sz, col=(255, 255, 255), **k: text_tile(s, sz, col, **k)
        # низ кадра (Егор): строки с временем появления, карточка — интервал
        self.cards = [
            (0.0, 1.42, [(0.0, cap("ДЛЯ ТЕХ, КТО", 104)), (0.62, cap("ДУМАЕТ,", 104))]),
            (1.42, 3.04, [(0.0, cap("ЧТО ИИ —", 150, YEL)), (0.64, cap("ЭТО СЛОЖНО?", 120))]),
            (3.04, 3.82, [(0.0, cap("ПОГНАЛИ!", 170, YEL))]),
            (V_F[2], 12.34, [(0.0, cap("ПОЗДРАВЛЯЮ!", 132, YEL))]),
            (12.34, T_END, [(0.0, cap("ТЕПЕРЬ ВЫ УМЕЕТЕ", 96)), (0.88, cap("ПОЛЬЗОВАТЬСЯ ИИ", 110, YEL))]),
        ]
        # верхняя полоса над телефоном
        self.top = [
            (T_HOME, T_TYPE, cap("ya.ru", 110)),
            (V_N[2], V_G[2], cap("НАЖИМАЕМ «НАЙТИ»", 84)),
            (V_G[2], T_PH_OUT + 0.1, cap("ГОТОВЫЙ ОТВЕТ", 104, YEL)),
        ]
        q = a["q"]
        self.qt = {}
        self.q = q
        self.end_bg = torch.zeros(H, W, 3, device=DEV, dtype=torch.half) + torch.tensor(RED, device=DEV, dtype=torch.half)
        self.end_t = cap("ya.ru", 230, (255, 255, 255), shadow=False)
        self.end_s = cap("Спросите сами", 70, (255, 255, 255), font="display-bold", shadow=False)

    def qtile(self, n):
        if n not in self.qt:
            self.qt[n] = text_tile(self.q[:n] + "|", 76, (255, 255, 255), font="display-bold")
        return self.qt[n]

    def draw_cards(self, fr, t, y_base=1080):
        for t0, t1, lines in self.cards:
            if not (t0 <= t < t1):
                continue
            y = y_base
            out_a = ease((t1 - t) / 0.08)
            for dt, tile in lines:
                a, sc = pop(t - t0 - dt)
                if a > 0:
                    fr = blend(fr, tile, 540 - tile.shape[1] / 2, y, a=a * out_a, scale=sc)
                y += tile.shape[0] - 52
        return fr

    def frame(self, t, rd, dev, bgc):
        st = self.st
        if t < V_GO[2]:                                   # хук
            src = rd("hook").at(V_HOOK[0] + t)
            z = 1.0 + 0.08 * min(1, t / 2.28) if t < 2.28 else 1.24 + 0.03 * (t - 2.28)
            fr = zoom(src, z)
            return self.draw_cards(fr, t)
        if t < T_PH_IN:                                   # «Погнали!»
            src = rd("go").at(V_GO[0] + t - V_GO[2])
            fr = zoom(src, 1.32)
            return self.draw_cards(fr, t)
        if t < T_PH_OUT + 0.3:                            # телефон
            bt = 20.7 + (t - T_PH_IN) * 0.35
            key = round(bt * 25)
            if key not in bgc:
                bgc.clear()
                bgc[key] = blur(rd("bg").at(bt)) * 0.55
            fr = bgc[key].clone()
            if t < T_TYPE:
                scr = st["home"]
            elif t < T_TAP:
                f = int((t - T_TYPE) * FPS)
                n = st["plan"][min(max(f, 0), len(st["plan"]) - 1)]
                scr = st["input"][min(n, len(st["input"]) - 1)]
            elif t < T_TAP + 0.28:
                scr = st["find"]
            elif t < T_STREAM:
                scr = st["loading"]
            elif t < T_FULL:
                k = int((t - T_STREAM) / (T_FULL - T_STREAM) * len(st["stream"]))
                scr = st["stream"][min(k, len(st["stream"]) - 1)]
            else:
                scr = st["full"]
            top, vy = PH_TOP, 0.0
            if t < T_PH_IN + 0.3:
                k = ease((t - T_PH_IN) / 0.3)
                top = 1920 + (PH_TOP - 1920) * k
                vy = (PH_TOP - 1920) / 0.3 / FPS if k < 1 else 0
            elif t >= T_PH_OUT:
                k = (t - T_PH_OUT) / 0.3
                top = PH_TOP + (-2400 - PH_TOP) * k * k
                vy = (-2400 - PH_TOP) * 2 * k / 0.3 / FPS
            if t >= V_F[2]:
                # под уходящим телефоном уже Егор
                src = rd("f").at(V_F[0] + t - V_F[2])
                fr = zoom(src, 1.12)
            fr = dev.paste(fr, scr, top, vy, scale=PH_SC)
            # верхняя полоса
            if T_TYPE <= t < V_N[2]:
                f = int((t - T_TYPE) * FPS)
                n = st["plan"][min(max(f, 0), len(st["plan"]) - 1)]
                tile = self.qtile(n)
                fr = blend(fr, tile, 540 - tile.shape[1] / 2, 205)
            for t0, t1, tile in self.top:
                if t0 <= t < t1:
                    a, sc = pop(t - t0)
                    a *= ease((t1 - t) / 0.08)
                    fr = blend(fr, tile, 540 - tile.shape[1] / 2, 205 + (130 - tile.shape[0]) / 2 + 10, a=a, scale=sc)
            if t >= V_F[2]:
                fr = self.draw_cards(fr, t)
            return fr
        if t < T_END:                                     # «Поздравляю…»
            src = rd("f").at(V_F[0] + t - V_F[2])
            z = 1.12 if t < 13.22 else 1.3
            fr = zoom(src, z)
            return self.draw_cards(fr, t)
        # финальная карточка
        k = ease((t - T_END) / 0.18)
        fr = self.end_bg.clone()
        a, sc = pop(t - T_END, 0.2)
        fr = blend(fr, self.end_t, 540 - self.end_t.shape[1] / 2, 720, a=a, scale=sc)
        a2, sc2 = pop(t - T_END - 0.12, 0.2)
        fr = blend(fr, self.end_s, 540 - self.end_s.shape[1] / 2, 1010, a=a2, scale=sc2)
        return fr


def build_audio(st, out: Path, seed=0):
    rnd = np.random.default_rng(seed)
    total = int((TOTAL + 0.2) * SR)
    voice = np.zeros((total, 2), np.float32)
    fx = np.zeros_like(voice)

    def put(buf, x, t):
        i = int(t * SR)
        j = min(len(buf), i + len(x))
        if j > i:
            buf[i:j] += x[:j - i]

    for a, b, t in (V_HOOK, V_GO, V_N, V_G, V_F):
        x = _wav(VOC, a, b - a)
        n1, n2 = int(0.02 * SR), int(0.05 * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]
        x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put(voice, x, t)
    ev = [(0.0, "boom"), (1.42, "pop"), (2.06, "pop"), (2.28, "boom"), (3.04, "boom"), (3.0, "whoosh"), (T_PH_IN - 0.05, "whoosh"),
          (T_HOME, "pop"), (V_N[2], "pop"), (T_TAP, "tap"), (V_G[2], "pop"), (T_FULL, "ding"), (T_PH_OUT, "whoosh"),
          (V_F[2], "pop"), (12.34, "pop"), (13.22, "boom"), (T_END - 0.05, "whoosh"), (T_END, "boom")]
    for t, k in ev:
        x = sfx(k, rnd) * (0.8 if k == "whoosh" else (0.7 if k == "boom" else 1.0))
        put(fx, x, t)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put(fx, sfx("click", rnd) * 0.7, T_TYPE + f / FPS)
    mix = voice + fx * 0.6
    m = _wav(MUSIC)
    m = np.tile(m, (int(math.ceil(total / len(m))), 1))[:total]
    env = np.abs(voice).max(1)
    k = int(0.25 * SR)
    c = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
    idx = np.arange(len(env))
    lo, hi = np.clip(idx - k // 2, 0, len(env)), np.clip(idx + k // 2, 0, len(env))
    env = ((c[hi] - c[lo]) / np.maximum(1, hi - lo)).astype(np.float32)
    duck = 1 - 0.5 * np.clip(env / 0.05, 0, 1)
    fade = np.ones(total, np.float32)
    nf = int(0.4 * SR)
    fade[-nf:] = np.linspace(1, 0, nf)
    mix += m * (10 ** (-19 / 20) * duck * fade)[:, None] / max(1e-6, np.abs(m).max())
    mix = np.clip(mix, -1, 1).astype(np.float32)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(out)], input=mix.tobytes(), check=True)


def render(a, st, out: Path):
    sh = Short(a, st)
    dev = Device()
    tmp = out.with_suffix(".wav")
    build_audio(st, tmp)
    rds = {}
    spans = {"hook": (V_HOOK[0], V_HOOK[1] + 0.1), "go": (V_GO[0], V_GO[1] + 0.2), "bg": (20.6, 24.0), "f": (V_F[0], 35.9)}

    def rd(name):
        if name not in rds:
            rds[name] = Reader(*spans[name])
        return rds[name]

    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(tmp), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                            "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    bgc = {}
    for f in range(int(TOTAL * FPS)):
        fr = sh.frame(f / FPS, rd, dev, bgc)
        enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())
    enc.stdin.close(); enc.wait()
    for r in rds.values():
        r.close()
    tmp.unlink(missing_ok=True)
    torch.cuda.empty_cache()
    return out


if __name__ == "__main__":
    import json, time
    from es_ya_phone import Phone
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    t0 = time.time()
    ph = Phone(); st = ph.states(a, typing_s=TYPE_S); ph.close()
    t1 = time.time()
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        render(a, st, Path(sys.argv[3]))
    print(f"screens {t1 - t0:.1f}s, render {time.time() - t1:.1f}s")
