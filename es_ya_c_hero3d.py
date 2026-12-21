"""#25 «Экран-герой в 3D» — подача как у презентации техники.

Тёмная сцена с мягким свечением; Егор во врезке со скруглёнными углами; наш телефон прилетает и вращается в 3D
(перспектива: гомография + grid_sample на видеокарте, толщина корпуса — слои силуэта, блик по стеклу, мягкая тень).
На наборе и ответе телефон разворачивается фронтально и крупно — ответ читается. Титры «ШАГ 1…4» в стиле кейноута.
  python es_ya_c_hero3d.py output/_work/es_ya/tests/ans_hero3d.json 0 output/_work/es_ya/tests/25_hero3d.mp4 [--var N]
Переменные ролика: вопрос; VARS[n] — заголовок, траектория прилёта/облёта (сторона, углы), цвет свечения, музыка.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

import es_ya_core as C
import es_ya_kit3 as K
from es_ya_kit3 import DEV, FPS, H, W

DW, DH = C.DW, C.DH
FOC = 2300.0
VARS = [
    dict(title="Сложно? Сейчас проверим", side=1, yaw0=-75, glow=K.RED, music="house_614889.mp3"),
    dict(title="Курс в одном телефоне", side=-1, yaw0=70, glow=K.YEL, music="house_538759.mp3"),
    dict(title="Покажем на живом примере", side=1, yaw0=-60, glow=(90, 120, 255), music="house_618587.mp3"),
]


def rot(yaw, pitch, roll):
    y, p, r = map(math.radians, (yaw, pitch, roll))
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return ry @ rx @ rz


def homog(px, py, s, R, depth=0.0):
    T = np.array([px - W / 2, py - H / 2, FOC]) + R[:, 2] * depth * s
    Km = np.array([[FOC, 0, W / 2], [0, FOC, H / 2], [0, 0, 1.0]])
    return Km @ np.stack([R[:, 0] * s, R[:, 1] * s, T], 1)


def warp_grid(Hm):
    cs = np.array([[-DW / 2, -DH / 2, 1], [DW / 2, -DH / 2, 1], [DW / 2, DH / 2, 1], [-DW / 2, DH / 2, 1]]).T
    p = Hm @ cs
    if (p[2] <= 1).any():
        return None
    u, v = p[0] / p[2], p[1] / p[2]
    x0, x1 = max(0, int(u.min()) - 2), min(W, int(u.max()) + 3)
    y0, y1 = max(0, int(v.min()) - 2), min(H, int(v.max()) + 3)
    if x0 >= x1 or y0 >= y1:
        return None
    Hi = torch.tensor(np.linalg.inv(Hm), device=DEV, dtype=torch.float32)
    g = K.base_grid()[y0:y1, x0:x1]
    q = g[..., 0:1] * Hi[:, 0] + g[..., 1:2] * Hi[:, 1] + Hi[:, 2]
    a, b = q[..., 0] / q[..., 2], q[..., 1] / q[..., 2]
    return y0, y1, x0, x1, a / (DW / 2), b / (DH / 2)


class Phone3D:
    def __init__(self, dev: C.Device):
        self.dev = dev
        self.mip = {}
        al = dev.alpha[None, None].float()
        self.al_lo = F.interpolate(al, scale_factor=0.5, mode="area").half()

    def tex(self, png, s):
        img = self.dev.img(png)
        full = torch.cat([img, self.dev.alpha[..., None]], -1)
        if s >= 0.66:
            return full
        k = hash(png)
        if k not in self.mip:
            if len(self.mip) > 6:
                self.mip.clear()
            self.mip[k] = F.interpolate(full.permute(2, 0, 1)[None].float(), scale_factor=0.6, mode="area")[0].permute(1, 2, 0).half()
        return self.mip[k]

    def draw(self, fr, png, px, py, s, yaw, pitch, roll, sheen_c, n_edge=9, thick=95.0):
        R = rot(yaw, pitch, roll)
        # тень: силуэт фронта, размыт, сдвинут вниз
        Hm = homog(px, py, s, R)
        wg = warp_grid(Hm)
        if wg is None:
            return fr
        y0, y1, x0, x1, an, bn = wg
        grid = torch.stack([an, bn], -1)[None].half()
        af = F.grid_sample(self.al_lo, grid, align_corners=False)[0, 0]
        sh = torch.zeros(H, W, device=DEV, dtype=torch.half)
        sh[y0:y1, x0:x1] = af
        s8 = F.avg_pool2d(sh[None, None].float(), 8)
        for _ in range(2):
            s8 = F.avg_pool2d(F.pad(s8, (6, 6, 6, 6), mode="replicate"), 13, stride=1)
        s8 = F.interpolate(s8, size=(H, W), mode="bilinear", align_corners=False)[0, 0]
        s8 = torch.roll(s8, shifts=(int(60 * s), int(-30 * math.sin(math.radians(yaw)) * s)), dims=(0, 1))
        fr = fr * (1 - 0.6 * s8.half()[..., None])
        # толщина корпуса: слои силуэта сзади вперёд
        for k in range(n_edge):
            d = thick * (1 - k / n_edge)
            wgk = warp_grid(homog(px, py, s, R, depth=d))
            if wgk is None:
                continue
            ky0, ky1, kx0, kx1, ka, kb = wgk
            ak = F.grid_sample(self.al_lo, torch.stack([ka, kb], -1)[None].half(), align_corners=False)[0, 0][..., None]
            lit = 0.45 + 0.55 * (k / n_edge) + 0.25 * max(0.0, math.sin(math.radians(-yaw)))
            col = torch.tensor([62.0, 62, 70], device=DEV, dtype=torch.half) * lit
            # блик кромки
            band = torch.exp(-((kb.half() + 0.35) / 0.25) ** 2)[..., None] * 60
            fr[ky0:ky1, kx0:kx1] = fr[ky0:ky1, kx0:kx1] * (1 - ak) + (col + band) * ak
        # фронт
        tx = self.tex(png, s)
        smp = F.grid_sample(tx.permute(2, 0, 1)[None], grid, align_corners=False)[0].permute(1, 2, 0)
        rgb, a = smp[..., :3], smp[..., 3:4]
        light = 0.9 + 0.1 * math.cos(math.radians(yaw)) * math.cos(math.radians(pitch))
        d = (an * 0.5 + bn * 0.85).half()
        glare = torch.exp(-((d - sheen_c) / 0.16) ** 2) * 0.16 + torch.exp(-((d - sheen_c - 0.32) / 0.05) ** 2) * 0.07
        glare = glare + (-bn.half() * 0.03).clamp(min=0)
        rgb = rgb * light + 255 * glare[..., None]
        fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + rgb * a
        return fr


def stage(glow) -> torch.Tensor:
    y = torch.linspace(0, 1, H, device=DEV)[:, None, None]
    top = torch.tensor([16.0, 16, 22], device=DEV)
    bot = torch.tensor([3.0, 3, 5], device=DEV)
    bg = top * (1 - y) + bot * y
    g = K.base_grid()
    r = torch.sqrt(((g[..., 0] - 540) / 620) ** 2 + ((g[..., 1] - 1100) / 820) ** 2)
    bg = bg + torch.exp(-r ** 2 * 1.6)[..., None] * torch.tensor(glow, device=DEV).float() * 0.16
    r2 = torch.sqrt(((g[..., 0] - 540) / 900) ** 2 + ((g[..., 1] - 300) / 500) ** 2)
    bg = bg + torch.exp(-r2 ** 2 * 2)[..., None] * 10
    return bg.expand(H, W, 3).contiguous().half()


def card(fr, src, x, y, w, h, crop, r=44, op=1.0):
    w, h = int(round(w)), int(round(h))
    if w < 8 or h < 8 or op <= 0:
        return fr
    cx, cy, cw, ch = crop
    reg = src[int(cy):int(cy + ch), int(cx):int(cx + cw)].permute(2, 0, 1)[None].float()
    img = F.interpolate(reg, size=(h, w), mode="area" if w < cw else "bilinear")[0].permute(1, 2, 0).half()
    m = K.rrect_mask(h, w, r)
    # тень
    pad = 40
    shm = F.pad(m[None, None].float(), (pad, pad, pad, pad))
    shm = F.avg_pool2d(shm, 31, stride=1, padding=15)[0, 0].half() * 0.55 * op
    fr = K.over(fr, torch.cat([torch.zeros(*shm.shape, 3, device=DEV, dtype=torch.half), shm[..., None]], -1), x - pad, y - pad + 18)
    ring = (m - F.pad(K.rrect_mask(h - 4, w - 4, r - 2), (2, 2, 2, 2))).clamp(0, 1)
    rgba = torch.cat([img * (1 - ring[..., None]) + 200 * ring[..., None], m[..., None]], -1)
    return K.over(fr, rgba, x, y, op)


def lerp(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def build(a, st, out: Path, v: dict, seed=0):
    P = C.Plan(typing_s=len(st["plan"]) / FPS, hold=1.9)
    dev = C.Device()
    ph = Phone3D(dev)
    bg = stage(v["glow"])
    sd = v["side"]
    # титры
    kfont, hfont = K.font("4_text-bold", 34), K.font("4_display-bold", 64)
    def kick(s):
        return K.to_t(K.text_img([s], kfont, fill=K.RED, shadow=0.0, track=5))
    def head(lines, align="center"):
        return K.to_t(K.text_img(lines, hfont, align=align, spacing=2))
    T = [  # (t0, t1, kicker, headline, x-mode)
        (0.25, 10.45, kick("КУРС ПО ИИ"), head([v["title"]]), "c"),
        (11.95, 14.75, kick("ШАГ 1"), head(["Открываем ya.ru"]), "c"),
        (15.25, 20.45, kick("ШАГ 2"), head(["Пишем", "вопрос"], "left"), "r"),
        (20.95, P.t_find - 0.05, kick("ШАГ 2 · ВОПРОС"), None, "c"),
        (P.t_find, P.t_ans - 0.05, kick("ШАГ 3 · «НАЙТИ»"), None, "c"),
        (P.t_ans, P.t_ans + 1.4, kick("ШАГ 4 · ОТВЕТ"), None, "c"),
        (P.t_out + 0.35, P.t_end + 1, kick("КУРС ПО ИИ"), head(["Пройден."]), "c"),
    ]
    # позы телефона: (t, px, py, s, yaw, pitch, roll)
    fy = P.t_type
    keys = [
        (10.85, 540 + 620 * sd, 2550, 0.40, v["yaw0"], 32, -22 * sd),
        (11.85, 560, 1150, 0.60, -24 * sd, 8, 3 * sd),
        (14.75, 535, 1140, 0.62, -10 * sd, 5, 1 * sd),
        (15.35, 600, 1190, 0.56, 16 * sd, 6, -2 * sd),
        (20.45, 585, 1200, 0.56, 9 * sd, 4, -1 * sd),
        (fy, 540, 300 + DH * 0.78 / 2, 0.78, 0, 0, 0),
        (P.t_find + 0.8, 540, 300 + DH * 0.78 / 2, 0.78, -2 * sd, 1, 0),
        (P.t_ans, 540, 300 + DH * 0.78 / 2, 0.78, 0, 0, 0),
        (P.t_full, 540, 228 + DH * 0.82 / 2, 0.82, 0, 0, 0),
        (P.t_out, 540, 228 + DH * 0.82 / 2, 0.82, 2 * sd, 0, 0),
        (P.t_out + 0.5, 540 - 900 * sd, 600, 0.5, -85 * sd, -12, 18 * sd),
    ]
    def pose(t):
        if t < keys[0][0] or t > keys[-1][0]:
            return None
        for (ta, *pa), (tb, *pb) in zip(keys, keys[1:]):
            if ta <= t <= tb:
                k = (t - ta) / (tb - ta)
                k = K.ease_out(k) if ta == keys[0][0] else (k * k * k if tb == keys[-1][0] else K.ease_io(k))
                return lerp(pa, pb, k)
    INS = (150, 210, 300, 300)
    SQ = (240, 40, 800, 800)
    FULLC = (0, 0, 1080, 1920)
    BIG = lambda sc: ((W - 1080 * sc) / 2, 360, 1080 * sc, 1920 * sc)

    extra = [(9.85, C.sfx("riser", np.random.default_rng(1)) * 0.5), (10.85, "whoosh"), (15.0, "pop"), (P.t_out + 0.35, "pop")]
    extra += [(t0, "tick") for t0, *_ in T]
    wav = out.with_suffix(".wav")
    C.build_audio(P, st, K.music(v["music"]), wav, extra=extra, music_db=-21, seed=seed)
    enc = K.Enc(out, wav)
    rd, rd_b = C.Reader(0.0, 21.0), None
    n = int(P.t_end * FPS)
    for f in range(n):
        t = f / FPS
        fr = bg.clone()
        # Егор
        if t < 11.75:
            src = rd.at(min(t, 11.72)).half()
            if t < 10.6:
                sc = 0.775 + 0.02 * t / 10.6
                fr = card(fr, src, *BIG(sc), FULLC, r=52)
            else:
                k = K.ease_io((t - 10.6) / 0.95)
                x, y, w, h = lerp(BIG(0.795), INS, k)
                crop = lerp(FULLC, SQ, k)
                op = 1 - K.ease_io((t - 11.5) / 0.22)
                fr = card(fr, src, x, y, w, h, crop, r=52 - 8 * k, op=op)
        elif 14.95 <= t < 20.8:
            src = rd.at(min(t, 20.55)).half()
            kin = K.ease_out((t - 14.95) / 0.35)
            kout = K.ease_io((t - 20.5) / 0.3)
            sc = (0.6 + 0.4 * kin) * (1 - 0.4 * kout)
            x, y, w, h = INS
            fr = card(fr, src, x + w * (1 - sc) / 2, y + h * (1 - sc) / 2, w * sc, h * sc, SQ, r=44, op=kin * (1 - kout))
        elif t >= P.t_out:
            rd_b = rd_b or C.Reader(32.4, 35.6)
            src = rd_b.at(32.4 + (t - P.t_out)).half()
            k = K.ease_io((t - P.t_out - 0.1) / 0.55)
            x, y, w, h = lerp(INS, BIG(0.79), k)
            crop = lerp(SQ, FULLC, k)
            fr = card(fr, src, x, y, w, h, crop, r=44 + 8 * k, op=min(1.0, (t - P.t_out) / 0.15))
        # телефон
        ps = pose(t)
        if ps is not None:
            s_ = C.frame_spec(t, P, st)
            png = s_.get("phone") or (st["safari_load"] if t < 11.75 else st["full"])
            if t < 11.75:
                png = st["safari_load"] if t < 11.4 else st["safari_home"]
            px, py, s, yaw, pitch, roll = ps
            sheen = -1.4 + 2.8 * ((t * 0.09 + yaw / 120.0) % 1.0)
            fr = ph.draw(fr, png, px, py, s, yaw, pitch, roll, sheen)
        # титры
        for t0, t1, kk, hh, mode in T:
            if not (t0 <= t < t1 + 0.25):
                continue
            kin = K.ease_out((t - t0) / 0.4)
            op = kin * (1 - K.ease_io((t - t1) / 0.25))
            dy = 26 * (1 - kin)
            if mode == "c":
                fr = K.over(fr, kk, (W - kk.shape[1]) / 2, 190 + dy, op)
                if hh is not None:
                    fr = K.over(fr, hh, (W - hh.shape[1]) / 2, 228 + dy, op)
            else:
                fr = K.over(fr, kk, 470, 205 + dy, op)
                fr = K.over(fr, hh, 466, 245 + dy, op)
        enc.put(fr)
    enc.close()
    rd.close(); rd_b and rd_b.close()
    wav.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    a = K.load_answer(sys.argv[1], int(sys.argv[2]))
    vi = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    t0 = time.time()
    st = K.states(a, "hero3d")
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        build(a, st, Path(sys.argv[3]), VARS[vi % len(VARS)])
    print(f"done {time.time() - t0:.1f}s")
