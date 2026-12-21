"""#29 «Один бесконечный кадр» — весь курс без видимых склеек, переходы зумом насквозь.

Егор (зум ≤ 1.35) → наезд на руки, из них вырастает наш телефон → отъезд к Егору → наезд в строку поиска →
нажатие «Найти»: глубокий зум в красную кнопку → из красного «Я» выдачи отъезд к ответу → в кружке аватара — Егор,
зум в аватар → Егор во весь кадр «Поздравляю». Глубокие зумы — только по нашей графике (экран телефона).
Плашка «● ОДИН ДУБЛЬ» + таймер, в конце «Весь курс — одним кадром».
  python es_ya_c_infinite.py output/_work/es_ya/tests/ans_infinite.json 0 output/_work/es_ya/tests/29_infinite.mp4 [--var N]
Переменные: вопрос; VARS[n] — подпись-плашка, финальная фраза, музыка, точка входа зума (руки/грудь).
"""
from __future__ import annotations

import io
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.ndimage import distance_transform_edt

import es_ya_core as C
import es_ya_kit3 as K
from es_ya_kit3 import DEV, FPS, H, W

VARS = [
    dict(badge="ОДИН ДУБЛЬ", end=["Весь курс —", "одним кадром"], music="funk_527077.mp3", hands=(560, 1430)),
    dict(badge="БЕЗ СКЛЕЕК", end=["Ни одной", "склейки"], music="lofi_573883.mp3", hands=(600, 1380)),
]
PX0, TOP0 = (W - C.DW) // 2, C.FULL_TOP   # телефон в полноэкранной части: scale 1, top 110


def scr_png(png) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(np.int16)


def red_anchor(png, ymax=450):
    a = scr_png(png)[:ymax]
    m = (a[..., 0] > 200) & (a[..., 1] < 120) & (a[..., 2] < 90)
    d = distance_transform_edt(m)
    y, x = np.unravel_index(np.argmax(d), d.shape)
    return PX0 + C.BEZ + x, TOP0 + C.BEZ + y


def avatar_center(png):
    a = scr_png(png)[:450]
    m = (abs(a[..., 0] - 125) < 8) & (abs(a[..., 1] - 124) < 8) & (abs(a[..., 2] - 130) < 8)
    m[:, :600] = False
    ys, xs = np.nonzero(m)
    cx, top = (xs.min() + xs.max()) / 2, ys.min() - 22
    return PX0 + C.BEZ + cx, TOP0 + C.BEZ + top + 55


def logi(z0, z1, k):
    return z0 * (z1 / z0) ** k


def build(a, st, out: Path, v: dict, seed=0):
    P = C.Plan(typing_s=len(st["plan"]) / FPS, hold=1.8)
    dev = C.Device()
    fa = red_anchor(st["find"])
    ya = red_anchor(st["loading"])
    av = avatar_center(st["loading"])
    print("anchors", fa, ya, av)
    hands = v["hands"]
    face = (640, 330)
    # плашка и финал
    bfont = K.font("4_text-bold", 30)
    end_t = K.to_t(K.text_img(v["end"], K.font("4_display-bold", 76), align="center", spacing=0))
    badge_cache = {}

    def badge(sec):
        if sec not in badge_cache:
            from PIL import ImageDraw
            txt = f"{v['badge']}  00:{sec:02d}"
            w = int(bfont.getlength(txt)) + 92
            im = Image.new("RGBA", (w, 58), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, w - 1, 57), 29, fill=(0, 0, 0, 150))
            d.ellipse((24, 19, 44, 39), fill=K.RED + (255,))
            d.text((60, 10), txt, font=bfont, fill=(255, 255, 255))
            badge_cache[sec] = K.to_t(im)
        return badge_cache[sec]

    extra = [(10.75, "whoosh"), (P.t_find - 0.05, C.sfx("riser", np.random.default_rng(3)) * 0.8), (P.t_find + 1.45, "boom"),
             (P.t_out - 0.3, C.sfx("riser", np.random.default_rng(4))[int(0.9 * C.SR):] * 0.7), (P.t_out + 0.7, "pop")]
    wav = out.with_suffix(".wav")
    C.build_audio(P, st, K.music(v["music"]), wav, extra=extra, music_db=-21, seed=seed)
    enc = K.Enc(out, wav)
    rd, rd_b = C.Reader(0.0, 21.0 + P.t_find), C.Reader(32.4, 35.6)
    blur_cache = {}
    tex = {}

    def ptex(png):
        k = hash(png)
        if k not in tex:
            if len(tex) > 4:
                tex.clear()
            tex[k] = torch.cat([dev.img(png), dev.alpha[..., None]], -1)
        return tex[k]

    def egor_cam(t):
        """зум Егора (≤ 1.35) и центр"""
        if t < 3.1:
            return 1.0, face
        if t < 10.6:
            return 1 + 0.12 * K.ease_io((t - 3.1) / 7.5), face
        if t < 11.75:
            k = (t - 10.6) / 1.15
            return 1.12 + 0.23 * k * k, tuple(f + (h - f) * C.ease(k) for f, h in zip(face, hands))
        if t < 14.88:
            return 1.35, hands
        if t < 20.6:
            k = K.ease_out((t - 14.88) / 0.4)
            return 1.35 - 0.35 * k, (540, 1000)
        if t < P.t_out:
            k = min(1.0, (t - 20.6) / 0.35)
            return 1 + 0.35 * k * k, (540, 1000)
        return 1.0 + 0.06 * (t - P.t_out) / (P.t_end - P.t_out), face

    def bg_frame(t, s):
        bt = s["bg"]
        src = rd_b.at(bt) if bt >= 32.0 else rd.at(bt)
        z, c = egor_cam(t)
        fr = src.half() if z == 1.0 else K.sample(src.half(), c[0], c[1], z, c[0], c[1])
        if s.get("blur", 0) > 0:
            key = (bt >= 32.0, round(bt * C.SRC_FPS), round(z, 2))
            if key not in blur_cache:
                blur_cache.clear()
                blur_cache[key] = C.blur(fr) * 0.62
            fr = fr * (1 - s["blur"]) + blur_cache[key] * s["blur"]
        return fr

    def put_phone(fr, png, cx, top, s, op=1.0):
        layer = K.sample(ptex(png), C.DW / 2, 0, s, cx, top)
        al = layer[..., 3:4] * op
        return fr * (1 - al) + layer[..., :3] * al

    def avatar_egor(fr, t, A, R, k):
        """кружок аватара с Егором: k=0 — лицо в аватаре, k=1 — Егор во весь кадр"""
        src = rd_b.at(32.4 + max(0.0, t - P.t_out)).half()
        q = logi(0.36, 1.0, k)
        cx, cy = A[0] + (face[0] - A[0]) * k, A[1] + (face[1] - A[1]) * k
        lay = K.sample(src, face[0], face[1], q, cx, cy)
        g = K.base_grid()
        d = torch.sqrt((g[..., 0] - A[0]) ** 2 + (g[..., 1] - A[1]) ** 2)
        m = (R - d).clamp(0, 1.5).half()[..., None] / 1.5
        return fr * (1 - m) + lay * m

    n = int(P.t_end * FPS)
    for f in range(n):
        t = f / FPS
        s = C.frame_spec(t, P, st)
        za = 0.0  # зум-размытие
        zc = (540, 960)
        # --- T4: «Найти» → красное → «Я» выдачи
        if P.t_find + 1.0 <= t < P.t_find + 2.1:
            s = dict(s, bg=s["bg"], blur=1.0)
            fr = bg_frame(t, s)
            if t < P.t_find + 1.45:
                k = (t - P.t_find - 1.0) / 0.45
                Z, A, png = logi(1, 45, k ** 1.6), fa, st["find"]
                za = 0.35 * k
            else:
                k = (t - P.t_find - 1.45) / 0.65
                Z, A, png = logi(45, 1, 1 - (1 - k) ** 2.2), ya, st["loading"]
                za = 0.35 * (1 - k) ** 2
            fr = put_phone(fr, png, W / 2, TOP0, 1.0)
            fr = K.sample(fr, A[0], A[1], Z, A[0], A[1]) if Z > 1.001 else fr
            zc = A
        # --- T5: зум в аватар → Егор
        elif P.t_out <= t < P.t_out + 0.75:
            k = min(1.0, (t - P.t_out) / 0.7)
            kk = k ** 1.7
            Z = logi(1, 40, kk)
            fr = bg_frame(t, dict(bg=32.4, blur=1.0))
            fr = put_phone(fr, st["full"], W / 2, TOP0, 1.0)
            fr = K.sample(fr, av[0], av[1], Z, av[0], av[1]) if Z > 1.001 else fr
            fr = avatar_egor(fr, t, av, 55 * Z, kk)
            za, zc = 0.3 * math.sin(math.pi * k), av
        else:
            fr = bg_frame(t, s)
            # T1: телефон вырастает из рук
            if 11.15 <= t < 11.75:
                k = (t - 11.15) / 0.6
                sc = logi(0.13, 1.0, k ** 1.5)
                cx = hands[0] + (W / 2 - hands[0]) * k
                top = hands[1] - C.DH * sc / 2 + ((TOP0 + C.DH / 2) - hands[1]) * k
                fr = put_phone(fr, st["safari_load"], cx, top, sc, op=min(1.0, k / 0.25))
                za, zc = 0.25 * k, hands
            elif 10.6 <= t < 11.15:
                za, zc = 0.12 * (t - 10.6) / 0.55, hands
            elif s.get("phone") is not None:
                fr = C.Device.paste(dev, fr, s["phone"], s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
                if 11.75 <= t < 11.95:
                    za, zc = 0.25 * (1 - (t - 11.75) / 0.2), (540, 1000)
                if 14.88 <= t < 15.3:
                    za, zc = 0.18 * math.sin(math.pi * (t - 14.88) / 0.42), (540, 1000)
                if 20.6 <= t < 20.95:
                    za, zc = 0.2 * math.sin(math.pi * (t - 20.6) / 0.35), (540, 700)
            # Егор в аватаре на выдаче (кадр «Поздравляю», ещё стоит)
            if P.t_ans <= t < P.t_out and s.get("phone") is not None:
                fr = avatar_egor(fr, t, av, 55, 0.0)
        if za > 0:
            fr = K.zoom_blur(fr, zc[0], zc[1], za)
        # плашка-таймер
        b = badge(int(t))
        fr = K.over(fr, b, (W - b.shape[1]) / 2, 202, 0.95 * min(1.0, t / 0.3))
        if t > P.t_end - 1.9:
            kin = K.ease_out((t - P.t_end + 1.9) / 0.4)
            fr = K.over(fr, end_t, (W - end_t.shape[1]) / 2, 1130 + 30 * (1 - kin), kin)
        enc.put(fr)
    enc.close()
    rd.close(); rd_b.close()
    wav.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    a = K.load_answer(sys.argv[1], int(sys.argv[2]))
    vi = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    t0 = time.time()
    st = K.states(a, "infinite")
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        build(a, st, Path(sys.argv[3]), VARS[vi % len(VARS)])
    print(f"done {time.time() - t0:.1f}s")
