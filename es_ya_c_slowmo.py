"""#45 Момент «Найти»: кульминация в замедлении. Свой цикл сборки (другая длительность, камера, звук):
до «Нажимаем кнопку» — основа как есть; дальше наезд камеры на кнопку «Найти», киношные полосы, время тянется:
«Найти» голосом Егора в замедлении (его же запись, растянута), кнопка медленно вдавливается и краснеет, волна от нажатия,
удары сердца, нарастание → тишина → ВСПЫШКА + удар, камера отскакивает назад, ответ «вспыхивает» по словам,
эпичная музыка с кульминации трека. Дальше — основа (уход телефона, «Поздравляю…»).
Переменные: вопрос, подпись момента (CAPTION), длина/степень замедления, цвет вспышки, трек и его точка удара, путь камеры.
  python es_ya_c_slowmo.py <answers.json> <idx> <out.mp4>"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

import es_ya_core as C
from es_ya_core import BEZ, DEV, FPS, H, W, SR, Device, Plan, Reader, blur, frame_spec
from es_ya_kit_17_18_45 import blend, ease_io, ease_out, font, highpass, lowpass, pan, st2, text_img, to_t, vignette

CAPTION = "МОМЕНТ ИСТИНЫ"
MUSIC = C.ROOT / "downloads/yt_music_fix_1119/noCID/trailer_576568.mp3"
MUSIC_HIT = 56.0          # секунда кульминации трека (замер RMS: тихо → громко)
N0, N1 = 27.22, 27.56     # «Найти» в записи голоса (замер огибающей)
A = N0 - 26.0             # «Нажимаем кнопку» обычной скоростью
SLOW = 0.5                # скорость «Найти» в замедлении
S_LEN = 1.75              # длина замедленной части
GAP = 0.2                 # тишина перед вспышкой
FLASH_C = A + S_LEN + GAP  # вспышка от начала «Нажимаем»
BAR = 170                 # киношные полосы


class Cam:
    """Камера над готовым кадром: зум z к точке (cx, cy) через grid_sample."""

    @staticmethod
    def view(fr, z, cx, cy):
        hw, hh = W / 2 / z, H / 2 / z
        cx = min(max(cx, hw), W - hw); cy = min(max(cy, hh), H - hh)
        theta = torch.tensor([[[1 / z, 0, (cx - W / 2) / (W / 2)], [0, 1 / z, (cy - H / 2) / (H / 2)]]], device=DEV)
        g = F.affine_grid(theta, (1, 3, H, W), align_corners=False)
        x = F.grid_sample(fr.permute(2, 0, 1)[None].float(), g, mode="bicubic", padding_mode="border", align_corners=False)
        return x[0].permute(1, 2, 0).half(), cx, cy


def ring(shape_hw, cx, cy, r, width, color, op):
    yy = torch.arange(shape_hw[0], device=DEV).float()[:, None]
    xx = torch.arange(shape_hw[1], device=DEV).float()[None]
    d = torch.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    m = torch.clamp(1 - torch.abs(d - r) / width, 0, 1) ** 1.5 * op
    return m.half()[..., None], torch.tensor(color, device=DEV, dtype=torch.half)


def build_audio(P, st, D, T_f, out: Path, seed=0):
    rnd = np.random.default_rng(seed)
    t_flash = T_f + FLASH_C
    T_G = t_flash + 0.25
    total_s = P.t_end + D + 0.3
    total = int(total_s * SR)
    voice = np.zeros((total, 2), np.float32); fx = np.zeros_like(voice)

    def put(buf, x, t):
        i = int(t * SR); j = min(len(buf), i + len(x))
        if j > i:
            buf[i:j] += x[:j - i]

    def piece(a, b, t, fi=0.01, fo=0.04):
        x = C._wav(C.VOC, a, b - a)
        n1, n2 = int(fi * SR), int(fo * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]; x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put(voice, x, t)
        return x

    piece(0.0, 20.55, 0.0)
    piece(26.0, N0 + 0.005, T_f, fo=0.015)
    # «Найти» в замедлении: та же запись, растянута (ниже и медленнее) + хвост эха
    w = C._wav(C.VOC, N0 - 0.005, N1 - N0 + 0.03)
    src_i = np.arange(len(w)); dst = np.linspace(0, len(w) - 1, int(len(w) / SLOW))
    ws = np.stack([np.interp(dst, src_i, w[:, c]) for c in (0, 1)], 1)
    ws[:int(0.01 * SR)] *= np.linspace(0, 1, int(0.01 * SR))[:, None]
    ws[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))[:, None]
    ws *= 1.25
    tail = np.zeros((len(ws) + int(1.6 * SR), 2))
    tail[:len(ws)] = ws
    for k, (dl, g) in enumerate([(0.13, 0.42), (0.27, 0.3), (0.41, 0.2), (0.6, 0.12), (0.83, 0.07)]):
        i = int(dl * SR); tail[i:i + len(ws)] += lowpass(ws, 3000 - 400 * k) * g * np.array([1 - 0.3 * (k % 2), 0.7 + 0.3 * (k % 2)])
    put(voice, tail.astype(np.float32), T_f + A + 0.05)
    piece(28.2, 31.95, T_G)
    piece(32.4, 35.55, P.t_out + D)
    # звуки
    for tt, k in [(11.75, "whoosh"), (14.88, "whoosh"), (20.6, "whoosh"), (P.t_out + D, "whoosh"), (17.3, "tap"), (P.t_full + D, "ding")]:
        put(fx, C.sfx(k, rnd) * (0.8 if k == "whoosh" else 1.0), tt)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put(fx, C.sfx("click", rnd) * 0.7, P.t_type + f / FPS)
    # нарастание к вспышке: шум с растущей огибающей + восходящий тон
    n = int((FLASH_C - 0.25) * SR); t = np.arange(n) / SR; k = t / t[-1]
    sw = highpass(rnd.standard_normal(n), 2500) * k ** 3 * 0.35 + np.sin(2 * np.pi * np.cumsum(120 * 4 ** k) / SR) * k ** 2 * 0.18
    put(fx, st2(sw), T_f + 0.05)
    # нажатие в замедлении: глухой низкий «тук» + удары сердца
    press = T_f + A + 0.45
    for tt, amp in [(press, 1.0), (press + 0.62, 0.7)]:
        nn = int(0.5 * SR); tt_ = np.arange(nn) / SR
        put(fx, st2(np.sin(2 * np.pi * (48 + 40 * np.exp(-tt_ * 25)) * tt_) * np.exp(-tt_ * 7) * 0.9 * amp), tt)
    # вспышка: удар + шумовой всплеск + звон
    put(fx, C.sfx("boom", rnd) * 1.2, t_flash)
    nn = int(1.2 * SR); tt_ = np.arange(nn) / SR
    put(fx, pan(highpass(rnd.standard_normal(nn), 3000) * np.exp(-tt_ * 4) * 0.35, 0.0), t_flash)
    put(fx, st2(np.sin(2 * np.pi * 2093 * tt_) * np.exp(-tt_ * 2.5) * 0.05), t_flash + 0.02)
    mix = voice + fx * 0.6
    # музыка: вступление трека тихо до «Нажимаем», дальше тишина; с вспышки — кульминация трека
    m_all = C._wav(MUSIC)
    mus = np.zeros_like(voice)
    a_len = int((T_f + 0.6) * SR)
    m1 = m_all[:a_len].copy(); m1 *= np.clip((T_f + 0.6 - np.arange(len(m1)) / SR) / 0.6, 0, 1)[:, None]
    mus[:len(m1)] += m1 * 0.28
    i0 = int(t_flash * SR) - int(0.03 * SR)
    m2 = m_all[int((MUSIC_HIT - 0.03) * SR):int((MUSIC_HIT - 0.03) * SR) + total - i0].copy()
    fade = np.ones(len(m2)); nf = int(1.0 * SR); fade[-nf:] = np.linspace(1, 0, nf)
    mus[i0:i0 + len(m2)] += m2 * fade[:, None] * 0.6
    env = np.abs(voice).max(1)
    kk = int(0.25 * SR)
    c = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
    idx = np.arange(len(env)); lo, hi = np.clip(idx - kk // 2, 0, len(env)), np.clip(idx + kk // 2, 0, len(env))
    env = ((c[hi] - c[lo]) / np.maximum(1, hi - lo)).astype(np.float32)
    duck = 1 - 0.6 * np.clip(env / 0.05, 0, 1)
    mix += mus * duck[:, None] * (10 ** (-17 / 20)) / max(1e-6, np.abs(m_all).max())
    mix = np.clip(mix, -1, 1).astype(np.float32)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(out)], input=mix.tobytes(), check=True)
    return total_s


def render(a, st, out: Path, seed=0):
    P = Plan(typing_s=len(st["plan"]) / FPS)
    T_f = P.t_find
    t_flash = T_f + FLASH_C
    T_G = t_flash + 0.25
    D = T_G - P.t_ans                       # насколько ролик длиннее основы
    dev = Device()
    # кнопка «Найти» в шапке ввода: экран (725..934, 176..276) → кадр
    left = (W - C.DW) // 2
    bx, by = left + BEZ + (725 + 934) / 2, P.top + BEZ + (176 + 276) / 2
    rd_a, rd_b = Reader(0.0, 21.0 + T_f), None
    tmp_a = out.with_suffix(".wav")
    total_s = build_audio(P, st, D, T_f, tmp_a, seed)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(tmp_a), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                            "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    cap = to_t(text_img(CAPTION, font("4_display-bold", 58), fill=(255, 255, 255), track=14, shadow=0.7)[0])
    vig = vignette(0.55, 2.0)
    blur_cache = {}

    def bg_of(s):
        nonlocal rd_b
        if s["bg"] < 32.0:
            src = rd_a.at(s["bg"])
        else:
            rd_b = rd_b or Reader(32.4, 35.6)
            src = rd_b.at(s["bg"])
        fr = src.half()
        if s.get("blur", 0) > 0:
            key = (s["bg"] >= 32.0, round(s["bg"] * C.SRC_FPS))
            if key not in blur_cache:
                blur_cache.clear(); blur_cache[key] = blur(src) * 0.62
            fr = fr * (1 - s["blur"]) + blur_cache[key] * s["blur"]
        return fr

    def compose(s, phone=None):
        fr = bg_of(s)
        ph = phone if phone is not None else s.get("phone")
        if ph is not None:
            fr = dev.paste(fr, ph, s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
        return fr

    n_out = int((P.t_end + D) * FPS)
    for f in range(n_out):
        t = f / FPS
        if t < T_f:
            fr = compose(frame_spec(t, P, st))
        elif t < t_flash + 0.45:
            c = t - T_f
            s = frame_spec(min(t, T_f + 0.9), P, st)        # фон (размытый Егор) почти стоит
            press = A + 0.45
            if c < press:
                fr = compose(s, st["input"][-1])
            elif c < press + 0.7 or t >= t_flash:
                k = ease_io((c - press) / 0.7) if t < t_flash else 1.0
                fa = compose(s, st["input"][-1]); fb = compose(s, st["find"])
                fr = fa * (1 - k) + fb * k
            else:
                fr = compose(s, st["find"])
            if t >= t_flash:  # вспышка: сразу ответ, камера отскакивает
                tb = t - D
                ks = int((t - t_flash) / (P.t_full + D - t_flash) * len(st["stream"]))
                fr = compose(frame_spec(tb, P, st), st["stream"][min(ks, len(st["stream"]) - 1)])
            # камера
            if t < t_flash:
                z = 1 + 0.8 * ease_io(c / A) if c < A else 1.8 + 0.55 * ease_io((c - A) / (S_LEN + GAP))
                kz = ease_io(c / (A + 0.3))
            else:
                kb = ease_out((t - t_flash) / 0.4)
                z = 2.35 + (1 - 2.35) * kb
                kz = 1 - kb
            cx, cy = W / 2 + (bx - W / 2) * kz, H / 2 + (by - H / 2) * kz
            fr, cx2, cy2 = Cam.view(fr, z, cx, cy) if z > 1.001 else (fr, W / 2, H / 2)
            # кнопка в кадре после камеры
            ox, oy = (bx - cx2) * z + W / 2, (by - cy2) * z + H / 2
            # чуть «киношнее»: темнее края, меньше цвета вне кнопки
            if t < t_flash:
                g = fr.mean(2, keepdim=True)
                ksat = 0.35 * ease_io(c / A)
                fr = (fr * (1 - ksat) + g * ksat) * (1 - (1 - vig) * ease_io(c / A))
                # волна от нажатия (медленно расходится)
                press_t = T_f + press
                if t >= press_t:
                    p = (t - press_t) / (t_flash - press_t)
                    m, col = ring((H, W), ox, oy, 60 + 520 * ease_out(p), 10 + 26 * p, (252, 63, 29), 0.85 * (1 - p))
                    fr = fr * (1 - m) + col * m
                    m2, col2 = ring((H, W), ox, oy, 40 + 300 * ease_out(max(0, p - 0.2) / 0.8), 6 + 14 * p, (255, 204, 0), 0.6 * (1 - p) * (p > 0.2))
                    fr = fr * (1 - m2) + col2 * m2
                # подпись момента — проявляется медленно
                ko = ease_io((c - A + 0.2) / 0.8) * (1 - ease_io((c - FLASH_C + 0.35) / 0.3))
                fr = blend(fr, cap, (W - cap.shape[1]) // 2, 1330 - 12 * ko, ko)
            else:
                fl = math.exp(-(t - t_flash) / 0.16)
                fr = fr * (1 - fl) + 255 * fl
            # киношные полосы
            kb_ = ease_io(c / 0.5) if t < t_flash else 1 - ease_io((t - t_flash - 0.1) / 0.35)
            bh = int(BAR * kb_)
            if bh > 0:
                fr[:bh] = 0; fr[H - bh:] = 0
        else:
            tb = t - D
            s = frame_spec(tb, P, st)
            if tb < P.t_full:
                ks = int((t - t_flash) / (P.t_full + D - t_flash) * len(st["stream"]))
                fr = compose(s, st["stream"][min(ks, len(st["stream"]) - 1)])
            else:
                fr = compose(s)
        enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())
    enc.stdin.close(); enc.wait()
    rd_a.close(); rd_b and rd_b.close()
    tmp_a.unlink(missing_ok=True)
    torch.cuda.empty_cache()
    return out


if __name__ == "__main__":
    import json, sys, time
    from es_ya_phone import Phone
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    t0 = time.time()
    ph = Phone(); st = ph.states(a); ph.close()
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        render(a, st, Path(sys.argv[3]))
    print(f"done {time.time() - t0:.1f}s")
