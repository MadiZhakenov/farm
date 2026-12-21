"""#30 «Бумажная аппликация» — курс как коллаж на крафтовой бумаге.

Егор — фотокарточка с белой рамкой и скотчем; заголовок и НОВЫЙ вопрос собираются из вырезанных букв (разные шрифты,
цвета, неровный срез, тень), буква за буквой в такт набору; графика дёргается как стоп-моушен (12 к/с).
Ответ (настоящий экран) «наклеивается» на белый лист со скотчем. Звук: ножницы, шорох, шлепки бумаги, скотч — синтез.
  python es_ya_c_cutout.py output/_work/es_ya/tests/ans_cutout.json 0 output/_work/es_ya/tests/30_cutout.mp4 [--var N]
Переменные: вопрос; VARS[n] — заголовок, финальное слово, палитра бумаги, музыка, зерно раскладки букв.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

import es_ya_core as C
import es_ya_kit3 as K
from es_ya_kit3 import DEV, FPS, H, SR, W

VARS = [
    dict(title="КУРС ПО ИИ", end="ГОТОВО!", paper=(196, 160, 114), music="funk_614901.mp3", seed=7),
    dict(title="ИИ — ЭТО ПРОСТО", end="УМЕЕТЕ!", paper=(214, 200, 176), music="funk_503900.mp3", seed=11),
]
FONTS = ["4_display-heavy", "4_display-bold", "4_text-bold", "4_display-medium", "4_text-regular"]
PAL = [((255, 255, 255), (20, 20, 20)), ((255, 204, 0), (20, 20, 20)), ((252, 63, 29), (255, 255, 255)),
       ((24, 24, 24), (255, 255, 255)), ((236, 226, 205), (40, 30, 20)), ((255, 255, 255), (252, 63, 29))]
STEP = 1 / 12  # стоп-моушен


def paper_tex(h, w, base, rng, fine=1.0):
    n = rng.standard_normal((h // 16 + 2, w // 16 + 2)).astype(np.float32)
    low = np.asarray(Image.fromarray(((n + 3) * 40).clip(0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 40 - 3
    grain = rng.standard_normal((h, w)).astype(np.float32)
    fib = np.zeros((h, w), np.float32)
    im = Image.new("L", (w, h), 0); d = ImageDraw.Draw(im)
    for _ in range(int(h * w / 9000)):
        x, y = rng.uniform(0, w), rng.uniform(0, h); a = rng.uniform(0, math.pi); L = rng.uniform(6, 26)
        d.line((x, y, x + L * math.cos(a), y + L * math.sin(a)), fill=int(rng.uniform(20, 60)), width=1)
    fib = np.asarray(im, np.float32) / 255
    t = np.array(base, np.float32)[None, None] * (1 + 0.035 * low[..., None] + 0.03 * fine * grain[..., None]) - fib[..., None] * 40
    return t.clip(0, 255)


def letter(ch, rng):
    """Одна вырезанная буква: RGBA PIL (неровный срез, лёгкий поворот, тень)."""
    f = K.font(FONTS[rng.integers(len(FONTS))], int(rng.uniform(70, 96)))
    ch = ch.upper() if rng.random() < 0.45 else ch
    bgc, fg = PAL[rng.integers(len(PAL))]
    bb = f.getbbox(ch)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + int(rng.uniform(16, 30)), th + int(rng.uniform(18, 30))
    S = pw + 60, ph + 60
    im = Image.new("RGBA", S, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0, y0 = 30, 30
    j = lambda: rng.uniform(-5, 5)
    poly = [(x0 + j(), y0 + j()), (x0 + pw / 2 + j(), y0 + j() - 2), (x0 + pw + j(), y0 + j()), (x0 + pw + j() + 2, y0 + ph / 2 + j()),
            (x0 + pw + j(), y0 + ph + j()), (x0 + pw / 2 + j(), y0 + ph + j() + 2), (x0 + j(), y0 + ph + j()), (x0 + j() - 2, y0 + ph / 2 + j())]
    d.polygon(poly, fill=bgc + (255,))
    # фактура бумаги буквы
    tex = paper_tex(S[1], S[0], bgc, rng, fine=0.7).astype(np.uint8)
    body = Image.fromarray(tex).convert("RGBA"); body.putalpha(im.split()[3])
    d2 = ImageDraw.Draw(body)
    d2.text((x0 + (pw - tw) / 2 - bb[0], y0 + (ph - th) / 2 - bb[1]), ch, font=f, fill=fg)
    body = body.rotate(rng.uniform(-9, 9), resample=Image.BICUBIC, expand=False)
    sh = Image.new("RGBA", S, (0, 0, 0, 0))
    sh.putalpha(body.split()[3].filter(ImageFilter.GaussianBlur(4)).point(lambda v: int(v * 0.45)))
    out = Image.new("RGBA", S, (0, 0, 0, 0))
    out.alpha_composite(sh, (3, 6)); out.alpha_composite(body)
    return out, pw


def word_layout(text, rng, max_w=760, x_c=540, y0=215, gap=-4, line_h=112, max_chars=16):
    """Раскладка вырезанных букв строками (переносы по смыслу: после запятой, до 16 знаков). → [(индекс символа, тензор, x, y)]"""
    words, lines, cur = text.split(" "), [], ""
    for w_ in words:
        if cur and (len(cur) + 1 + len(w_) > max_chars or cur.endswith(",")):
            lines.append(cur); cur = w_
        else:
            cur = (cur + " " + w_).strip()
    lines.append(cur)
    items, idx = [], 0
    for li, ln in enumerate(lines):
        imgs = []
        for ch in ln:
            if ch == " ":
                imgs.append((idx, None, 26)); idx += 1; continue
            im, pw = letter(ch, rng)
            imgs.append((idx, im, pw + gap)); idx += 1
        idx += 1  # пробел-перенос
        tot = sum(w_ for _, _, w_ in imgs)
        sc = min(1.0, max_w / tot)
        x = x_c - tot * sc / 2
        for i, im, w_ in imgs:
            if im is not None:
                if sc < 1:
                    im = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
                items.append((i, K.to_t(im), x - 30 * sc, y0 + li * line_h - 30 * sc + rng.uniform(-6, 6)))
            x += w_ * sc
    return items, len(lines)


def tape(rng, w=170, h=54):
    im = Image.new("RGBA", (w + 40, w + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = (w + 40) / 2
    pts = []
    for k in range(8):
        pts.append((c - w / 2 + rng.uniform(-3, 3) if k < 4 else 0, 0))
    poly = [(c - w / 2, c - h / 2), (c + w / 2, c - h / 2)] + [(c + w / 2 + rng.uniform(-6, 6), c - h / 2 + h * k / 5) for k in range(1, 5)] + \
           [(c + w / 2, c + h / 2), (c - w / 2, c + h / 2)] + [(c - w / 2 + rng.uniform(-6, 6), c + h / 2 - h * k / 5) for k in range(1, 5)]
    d.polygon(poly, fill=(246, 240, 214, 165))
    return im.rotate(rng.uniform(-38, 38) if rng.random() < 0.5 else rng.choice([-32, 32]) + rng.uniform(-6, 6), resample=Image.BICUBIC)


def print_card(fr, src, x, y, w, h, crop, border=16, op=1.0):
    cx, cy, cw, ch = crop
    reg = src[int(cy):int(cy + ch), int(cx):int(cx + cw)].permute(2, 0, 1)[None].float()
    img = F.interpolate(reg, size=(int(h), int(w)), mode="area")[0].permute(1, 2, 0).half()
    Wt, Ht = int(w) + 2 * border, int(h) + 2 * border
    card = torch.full((Ht, Wt, 4), 1.0, device=DEV, dtype=torch.half)
    card[..., :3] = 247
    card[border:border + int(h), border:border + int(w), :3] = img
    sh = torch.zeros(Ht + 40, Wt + 40, 4, device=DEV, dtype=torch.half)
    sh[20:-20, 20:-20, 3] = 0.5
    sh[..., 3] = F.avg_pool2d(sh[..., 3][None, None].float(), 21, stride=1, padding=10)[0, 0].half()
    fr = K.over(fr, sh, x - border - 20 + 5, y - border - 20 + 10, op)
    return K.over(fr, card, x - border, y - border, op)


def sfx_paper(kind, rng):
    def bp(x, a=0.6):
        y = np.copy(x)
        for i in range(1, len(y)):
            y[i] = a * y[i - 1] + (1 - a) * x[i]
        return x - y
    if kind == "tap":
        n = int(0.05 * SR); t = np.arange(n) / SR
        x = rng.standard_normal(n) * np.exp(-t * 120) * 0.35 + np.sin(2 * np.pi * 180 * t) * np.exp(-t * 80) * 0.3
    elif kind == "snip":
        n = int(0.2 * SR); t = np.arange(n) / SR
        x = np.zeros(n)
        for t0 in (0.0, 0.07):
            m = t >= t0; tt = t[m] - t0
            x[m] += np.sin(2 * np.pi * 3700 * tt) * np.exp(-tt * 160) * 0.3 + rng.standard_normal(m.sum()) * np.exp(-tt * 90) * 0.25
        x = bp(x, 0.3)
    elif kind == "rustle":
        n = int(0.4 * SR); t = np.arange(n) / SR
        env = np.abs(np.convolve(rng.standard_normal(n), np.ones(600) / 600, "same")) * 8
        x = bp(rng.standard_normal(n), 0.5) * env * np.sin(np.pi * t / t[-1]) * 0.5
    elif kind == "slap":
        n = int(0.25 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 110 * t) * np.exp(-t * 30) * 0.6 + bp(rng.standard_normal(n), 0.4) * np.exp(-t * 40) * 0.4
    elif kind == "tape":
        n = int(0.32 * SR); t = np.arange(n) / SR
        x = bp(rng.standard_normal(n), 0.2) * 0.12 * np.sin(np.pi * t / t[-1])
        for _ in range(40):
            i = rng.integers(n - 200); x[i:i + 60] += rng.standard_normal(60) * 0.35 * np.exp(-np.arange(60) / 12)
    else:
        raise ValueError(kind)
    x = np.clip(x, -1, 1)
    return np.stack([x, x], 1).astype(np.float32)


def sm(t):
    """время стоп-моушена (шаги 12 к/с)"""
    return math.floor(t / STEP) * STEP


def build(a, st, out: Path, v: dict, seed=0):
    P = C.Plan(typing_s=len(st["plan"]) / FPS, hold=2.6)
    rng = np.random.default_rng(v["seed"])
    dev = C.Device()
    paper = torch.from_numpy(paper_tex(H, W, v["paper"], rng)).to(DEV).half()
    sheet_np = paper_tex(1180, 840, (246, 243, 236), rng)
    sheet = torch.cat([torch.from_numpy(sheet_np).to(DEV).half(), torch.ones(1180, 840, 1, device=DEV, dtype=torch.half)], -1)
    sheet[..., 3] = C._rrect(1180, 840, 6).half()
    sheet_sh = torch.zeros(1180 + 60, 840 + 60, 4, device=DEV, dtype=torch.half)
    sheet_sh[30:-30, 30:-30, 3] = 0.45
    sheet_sh[..., 3] = F.avg_pool2d(sheet_sh[..., 3][None, None].float(), 31, stride=1, padding=15)[0, 0].half()
    title, _ = word_layout(v["title"], rng, y0=225, max_chars=20)
    q = a["q"]
    qitems, nl = word_layout(q, rng, y0=215, line_h=min(112, 560 // 5 + 4))
    ans_t, _ = word_layout("ОТВЕТ", rng, y0=262, max_chars=10)
    endw, _ = word_layout(v["end"], rng, y0=228, max_chars=12)
    tapes = [K.to_t(tape(rng)) for _ in range(6)]
    # ответ: карточка с экрана (настоящий ответ)
    full = dev.img(st["full"])  # DH×DW×3 с корпусом
    crop = full[C.BEZ + 430:C.BEZ + 1690, C.BEZ:C.BEZ + C.SW]
    aw, ah = 744, int(744 * crop.shape[0] / crop.shape[1])
    ans_img = F.interpolate(crop.permute(2, 0, 1)[None].float(), size=(ah, aw), mode="area")[0].permute(1, 2, 0).half()
    ans_rgba = torch.cat([ans_img, C._rrect(ah, aw, 30).half()[..., None]], -1)

    # время появления букв вопроса = кадр набора символа
    plan = st["plan"]
    def typed_at(i):
        for fi, nch in enumerate(plan):
            if nch > i:
                return P.t_type + fi / FPS
        return P.t_find
    qtimes = {i: typed_at(i) for i, *_ in qitems}
    ttimes = {i: 0.25 + k * 2 * STEP for k, (i, *_) in enumerate(title)}
    atimes = {i: P.t_full + 0.5 + k * STEP * 2 for k, (i, *_) in enumerate(ans_t)}
    etimes = {i: P.t_out + 0.45 + k * STEP * 2 for k, (i, *_) in enumerate(endw)}

    extra = [(0.05, sfx_paper("snip", rng))]
    extra += [(tt, sfx_paper("tap", rng) * 0.9) for tt in ttimes.values()]
    extra += [(tt + 0.02, sfx_paper("tap", rng) * 0.8) for tt in qtimes.values()]
    extra += [(tt, sfx_paper("tap", rng)) for tt in list(atimes.values()) + list(etimes.values())]
    extra += [(11.55, sfx_paper("rustle", rng)), (14.85, sfx_paper("rustle", rng)), (20.55, sfx_paper("rustle", rng)),
              (P.t_find + 0.9, sfx_paper("snip", rng)), (P.t_ans + 0.1, sfx_paper("rustle", rng)),
              (P.t_full, sfx_paper("rustle", rng)), (P.t_full + 0.25, sfx_paper("slap", rng)),
              (P.t_full + 0.42, sfx_paper("tape", rng)), (P.t_full + 0.6, sfx_paper("tape", rng)), (P.t_out, sfx_paper("rustle", rng))]
    wav = out.with_suffix(".wav")
    C.build_audio(P, st, K.music(v["music"]), wav, extra=extra, music_db=-21, seed=seed)
    enc = K.Enc(out, wav)
    rd, rd_b = C.Reader(0.0, 21.0), None
    FULLC, SQ = (0, 0, 1080, 1920), (240, 40, 800, 800)

    def jit(i, t, amp=2.5):
        r = np.random.default_rng(hash((i, int(t / STEP))) & 0xffffffff)
        return r.uniform(-amp, amp), r.uniform(-amp, amp)

    def letters(fr, items, times, t, t_off=None, fly=0.0):
        for i, rgba, x, y in items:
            ta = times[i]
            if t < ta:
                continue
            dx, dy = jit(i, t)
            pop = 1.0 if t - ta >= STEP else 0.0
            if t_off is not None and t >= t_off:
                k = (sm(t) - t_off) / 0.35
                dy -= 900 * k * k
            if pop == 0.0:
                h_, w_ = rgba.shape[:2]
                big = F.interpolate(rgba.permute(2, 0, 1)[None].float(), scale_factor=1.25, mode="bilinear")[0].permute(1, 2, 0).half()
                fr = K.over(fr, big, x + dx - w_ * 0.125, y + dy - h_ * 0.125)
            else:
                fr = K.over(fr, rgba, x + dx, y + dy)
        return fr

    def phone(fr, png, top, s):
        if len(dev.cache) > 40:
            dev.cache.clear()
        return dev.paste(fr, png, top, 0, scale=s)

    n = int(P.t_end * FPS)
    for f in range(n):
        t = f / FPS
        ts = sm(t)
        fr = paper.clone()
        s = C.frame_spec(t, P, st)
        if t < 11.75:
            src = rd.at(min(t, 11.72)).half()
            k = max(0.0, (ts - 11.5) / 0.25)
            fr = print_card(fr, src, 140 - 1100 * k * k, 430 + jit(-1, t, 1.2)[1], 799, 1421, FULLC)
            if t >= 11.5:
                kk = min(1.0, (ts - 11.5) / 0.42)
                fr = phone(fr, s.get("phone") or st["safari_load"], 430 + 1500 * (1 - kk) ** 2, 0.8)
            fr = letters(fr, title, ttimes, t)
        elif t < 14.88:
            fr = phone(fr, s["phone"], 430, 0.8)
            fr = letters(fr, title, ttimes, t, t_off=14.6)
        elif t < 20.6:
            src = rd.at(t).half()
            kin = min(1.0, (ts - 14.88) / 0.25)
            fr = phone(fr, s["phone"], 900 + 1100 * (1 - kin) ** 2, 0.62)
            fr = print_card(fr, src, 240 - 900 * (1 - kin) ** 2, 232, 600, 600, SQ)
            fr = K.over(fr, tapes[0], 240 - 900 * (1 - kin) ** 2 - 100, 140)
            fr = K.over(fr, tapes[1], 840 - 900 * (1 - kin) ** 2 - 105, 140)
        elif t < P.t_full:
            kin = min(1.0, (ts - 20.6) / 0.3)
            if t < P.t_ans:
                top, sc = 900 - 90 * kin, 0.62
                if t < 20.95:
                    src = rd.at(t).half()
                    fr = print_card(fr, src, 240 - 1100 * kin ** 2, 232, 600, 600, SQ)
            else:
                k = min(1.0, (ts - P.t_ans) / 0.4)
                top, sc = 810 + (330 - 810) * k, 0.62 + 0.18 * k
            fr = phone(fr, s["phone"], top, sc)
            fr = letters(fr, qitems, qtimes, t, t_off=P.t_ans)
        elif t < P.t_out + 0.1:
            fr = phone(fr, st["full"], 330, 0.8)
            k = min(1.0, (ts - P.t_full) / 0.25)
            sx, sy = 120 + 30 * jit(-2, t, 1)[0], 270 - (1 - k) * 1600
            fr = K.over(fr, sheet_sh, sx - 30 + 6, sy - 30 + 14)
            fr = K.over(fr, sheet, sx, sy)
            if t >= P.t_full + 0.25:
                g = 1.06 if t < P.t_full + 0.25 + STEP else 1.0
                ax, ay = 168, 400
                img = ans_rgba if g == 1.0 else F.interpolate(ans_rgba.permute(2, 0, 1)[None].float(), scale_factor=g, mode="bilinear")[0].permute(1, 2, 0).half()
                fr = K.over(fr, img, ax - (img.shape[1] - aw) / 2, ay - (img.shape[0] - ah) / 2)
                if t >= P.t_full + 0.42:
                    fr = K.over(fr, tapes[2], ax - 100 + jit(-3, t, 1)[0], ay - 105)
                if t >= P.t_full + 0.6:
                    fr = K.over(fr, tapes[3], ax + aw - 110 + jit(-4, t, 1)[0], ay - 105)
            fr = letters(fr, ans_t, atimes, t)
        else:
            rd_b = rd_b or C.Reader(32.4, 35.6)
            src = rd_b.at(32.4 + (t - P.t_out)).half()
            k = min(1.0, (ts - P.t_out - 0.1) / 0.3)
            fr = print_card(fr, src, 140, 430 + 1600 * (1 - k) ** 2, 799, 1421, FULLC)
            fr = K.over(fr, tapes[4], 140 - 110, 430 - 110 + 1600 * (1 - k) ** 2)
            fr = K.over(fr, tapes[5], 939 - 100, 430 - 110 + 1600 * (1 - k) ** 2)
            fr = letters(fr, endw, etimes, t)
        enc.put(fr)
    enc.close()
    rd.close(); rd_b and rd_b.close()
    wav.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    a = K.load_answer(sys.argv[1], int(sys.argv[2]))
    vi = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    t0 = time.time()
    st = K.states(a, "cutout")
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        build(a, st, Path(sys.argv[3]), VARS[vi % len(VARS)])
    print(f"done {time.time() - t0:.1f}s")
