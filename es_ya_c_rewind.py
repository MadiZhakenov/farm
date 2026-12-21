"""Яндекс «ES YA», концепция 41 «Перемотка» — свой цикл сборки (кольцо).

  A  холодный старт: Егор «Поздравляю, теперь вы умеете пользоваться ИИ» (основа с момента ухода телефона)
  B  стоп-кадр как пауза видеокассеты: «❚❚ ПАУЗА», крупно «стоп,» / «а как?» (щелчок механизма, гул паузы)
  C  перемотка назад как на VHS: основа в обратную сторону ×10…30, полосы трекинга, сдвиг цвета, шум, «◀◀ ПЕРЕМОТКА»
     и счётчик ленты; звук — сама дорожка основы задом наперёд с ускорением (визг перемотки) + шипение ленты
  D  «▶ С НАЧАЛА» → курс целиком; ролик кончается на уходе телефона — платформа зацикливает в A, фраза продолжается.
  python es_ya_c_rewind.py <answers.json> <idx> <out.mp4> [--var v]

Переменные ролика (v): фраза-стоп (5), цвет экранных надписей (3), длина/кривая перемотки (3), сила VHS (2),
музыка (3), наезд на стоп-кадре (≤1.12); вопрос — из файла ответов.
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw

import es_ya_core as core
from es_ya_c_notes import MUSIC_DIR, RED, YEL, WHT, Spr, put, font, ease, ease_back, pick_var, text_spr, _band

W, H, FPS, SR, DEV = core.W, core.H, core.FPS, core.SR, core.DEV
STOPS = [("стоп,", "а как?"), ("так, стоп.", "а как?"), ("подождите…", "а как?"), ("стоп.", "я что-то пропустил?"), ("а можно", "ещё раз?")]
OSD_COL = [WHT, (120, 255, 140), YEL]
MUSIC = ["lofi_568156", "lofi_573883", "hiphop90s_617537"]
REW_S = [2.3, 2.0, 2.6]


# ---------- основа по кадрам ----------
class Base:
    def __init__(self, P, st, dev):
        self.P, self.st, self.dev, self.ra, self.rb, self.bc = P, st, dev, None, None, {}

    def frame(self, t):
        s = core.frame_spec(t, self.P, self.st)
        if s["bg"] < 32.0:
            self.ra = self.ra or core.Reader(0.0, 21.0 + self.P.t_find)
            src = self.ra.at(s["bg"])
        else:
            self.rb = self.rb or core.Reader(32.4, 35.6)
            src = self.rb.at(s["bg"])
        fr = src.half()
        if s.get("blur", 0) > 0:
            key = (s["bg"] >= 32.0, round(s["bg"] * core.SRC_FPS))
            if key not in self.bc:
                self.bc.clear()
                self.bc[key] = core.blur(src) * 0.62
            fr = fr * (1 - s["blur"]) + self.bc[key] * s["blur"]
        if s.get("phone") is not None:
            fr = self.dev.paste(fr, s["phone"], s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
        return fr

    def close(self):
        self.ra and self.ra.close()
        self.rb and self.rb.close()


# ---------- VHS ----------
_YS = torch.linspace(-1, 1, H, device=DEV)
_XS = torch.linspace(-1, 1, W, device=DEV)


def vhs(fr, t, s, g: torch.Generator):
    """fr float16 H×W×3; s — сила 0..1."""
    if s <= 0.01:
        return fr
    x = fr.permute(2, 0, 1)[None].float()
    rows = torch.arange(H, device=DEV).float()
    dx = torch.randn(H // 16 + 1, device=DEV, generator=g).repeat_interleave(16)[:H] * 1.6 * s
    yb = (t * 1300) % (H + 600) - 300
    band = torch.exp(-((rows - yb) / 70) ** 2)
    dx = dx + band * (torch.randn(H, device=DEV, generator=g) * 22 + 26) * s
    yb2 = (t * 700 + 900) % (H + 400) - 200
    dx = dx + torch.exp(-((rows - yb2) / 30) ** 2) * 14 * s
    dx = dx + (rows > H - 46).float() * 30 * s  # «срыв» нижних строк
    grid = torch.stack([(_XS[None, :] + (dx * 2 / W)[:, None]), _YS[:, None].expand(H, W)], -1)[None]
    y = F.grid_sample(x, grid, mode="bilinear", padding_mode="border", align_corners=True)[0]
    sh = int(3 + 6 * s)
    y = torch.stack([torch.roll(y[0], sh, 1), y[1], torch.roll(y[2], -sh, 1)])
    gray = y.mean(0, keepdim=True)
    y = y * (1 - 0.3 * s) + gray * 0.3 * s
    y = y * (1 - 0.1 * s) + 14 * s
    y = y + torch.randn(1, H, W, device=DEV, generator=g) * 9 * s
    y = y + band[None, :, None] * torch.rand(1, H, W, device=DEV, generator=g).gt(0.82).float() * 120 * s
    y[:, 1::3] *= (1 - 0.13 * s)
    return y.permute(1, 2, 0).clamp(0, 255).half()


# ---------- экранные надписи (OSD) ----------
def osd_spr(kind: str, label: str, col) -> Spr:
    f = font("text-bold", 50)
    img = Image.new("RGBA", (620, 90), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for off, c in (((4, 4), (0, 0, 0, 170)), ((0, 0), col + (255,))):
        ox, oy = 14 + off[0], 18 + off[1]
        if kind == "rew":
            for k in range(2):
                d.polygon([(ox + 40 + 38 * k, oy), (ox + 40 + 38 * k, oy + 46), (ox + 2 + 38 * k, oy + 23)], fill=c)
            tx = ox + 104
        elif kind == "play":
            d.polygon([(ox + 4, oy), (ox + 4, oy + 46), (ox + 44, oy + 23)], fill=c)
            tx = ox + 66
        else:
            d.rectangle([ox + 4, oy, ox + 16, oy + 46], fill=c)
            d.rectangle([ox + 28, oy, ox + 40, oy + 46], fill=c)
            tx = ox + 62
        d.text((tx, oy - 8), label, font=f, fill=c)
    return Spr(img, 132, 190)


_cnt: dict = {}


def counter_spr(sec: int, col) -> Spr:
    if sec not in _cnt:
        f = font("text-bold", 44)
        img = Image.new("RGBA", (320, 70), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        s = f"0:{sec // 60:02d}:{sec % 60:02d}"
        d.text((18, 8), s, font=f, fill=(0, 0, 0, 170))
        d.text((14, 4), s, font=f, fill=col + (255,))
        _cnt[sec] = Spr(img, 132, 272)
    return _cnt[sec]


# ---------- звук ----------
def base_mix(P, st, music, music_db, rnd):
    """Дорожки основы (голос / звуки / музыка) на её времени 0…t_end, как build_audio, но раздельно."""
    n = int((P.t_end + 0.6) * SR)
    voice, fx, mus = (np.zeros((n, 2), np.float32) for _ in range(3))

    def put_(buf, x, t):
        i = int(t * SR)
        j = min(len(buf), i + len(x))
        if j > i:
            buf[i:j] += x[:j - i]

    def piece(a, b, t):
        x = core._wav(core.VOC, a, b - a)
        n1, n2 = int(0.01 * SR), int(0.04 * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]
        x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put_(voice, x, t)

    piece(0.0, 20.55, 0.0)
    piece(26.0, 31.95, P.t_find)
    piece(32.4, 35.55, P.t_out)
    for t, k in [(11.75, "whoosh"), (14.88, "whoosh"), (20.6, "whoosh"), (P.t_out, "whoosh"), (17.3, "tap"),
                 (P.t_find + 0.95, "tap"), (P.t_full, "ding")]:
        put_(fx, core.sfx(k, rnd) * (0.8 if k == "whoosh" else 1.0), t)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put_(fx, core.sfx("click", rnd) * 0.7, P.t_type + f / FPS)
    m = core._wav(music)
    m = np.tile(m, (int(math.ceil(n / len(m))), 1))[:n]
    env = np.abs(voice).max(1)
    k = int(0.25 * SR)
    c = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
    idx = np.arange(n)
    lo, hi = np.clip(idx - k // 2, 0, n), np.clip(idx + k // 2, 0, n)
    env = ((c[hi] - c[lo]) / np.maximum(1, hi - lo)).astype(np.float32)
    duck = 1 - 0.55 * np.clip(env / 0.05, 0, 1)
    mus = m * (10 ** (music_db / 20) * duck)[:, None] / max(1e-6, np.abs(m).max())
    return voice, fx * 0.6, mus


def clunk(rnd, vol=0.6):
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    x = _band(n, rnd, 300, 4000) * np.exp(-t * 60) * vol + np.sin(2 * np.pi * 85 * t) * np.exp(-t * 18) * vol
    x[int(0.07 * SR):] += _band(n - int(0.07 * SR), rnd, 1500, 6000) * np.exp(-t[:n - int(0.07 * SR)] * 90) * vol * 0.6
    return np.stack([x, x], 1).astype(np.float32)


# ---------- сборка ----------
def render(a: dict, st: dict, out: Path, v: int = 0):
    P = core.Plan(typing_s=len(st["plan"]) / FPS)
    dev = core.Device()
    rnd = np.random.default_rng(v)
    g = torch.Generator(device=DEV)
    g.manual_seed(v)
    stop = STOPS[v % 5]
    col = OSD_COL[(v // 5) % 3]
    rew_s = REW_S[v % 3]
    strength = [1.0, 0.75][(v // 3) % 2]
    music = MUSIC_DIR / f"{MUSIC[v % 3]}.mp3"
    zoom_to = [1.08, 1.12, 1.05][v % 3]
    CUT = P.t_out + 0.12                      # точка кольца: голос «Поздравляю» начинается с src 32.56
    nA = int(round((P.t_end - CUT) * FPS))
    nB = int(round(1.35 * FPS))
    nC = int(round(rew_s * FPS))
    nD = int(round(CUT * FPS))
    tB, tC, tD = nA / FPS, (nA + nB) / FPS, (nA + nB + nC) / FPS
    total = tD + nD / FPS

    # перемотка: время основы по кадрам (разгон → полный ход → торможение)
    u = np.linspace(0, 1, nC)
    sp = np.minimum(1, np.minimum(u / 0.3, (1 - u) / 0.15).clip(0.02, 1)) ** 1.5
    cum = np.cumsum(sp)
    cum = (cum - cum[0]) / (cum[-1] - cum[0])
    tb_rew = P.t_end - 1 / FPS - cum * (P.t_end - 1 / FPS)

    # 1) кадры для перемотки (по возрастанию времени основы) — в обычной памяти, в половину размера
    need = sorted(set(np.round(tb_rew * FPS).astype(int)))
    bank = {}
    b = Base(P, st, dev)
    for f in need:
        fr = b.frame(f / FPS)
        bank[f] = F.interpolate(fr.permute(2, 0, 1)[None], size=(H // 2, W // 2), mode="area")[0].byte().cpu()
    b.close()

    # 2) звук
    voice, fx, mus = base_mix(P, st, music, -22, rnd)
    base = voice + fx + mus
    mixed = np.zeros((int((total + 0.3) * SR), 2), np.float32)

    def add(x, t):
        i = int(t * SR)
        j = min(len(mixed), i + len(x))
        if j > i:
            mixed[i:j] += x[:j - i]

    iC = int(CUT * SR)
    a_seg = (voice + fx)[iC:int(P.t_end * SR)]
    add(a_seg, 0.0)                                   # A: голос и хвост «вжуха» без музыки
    add(clunk(rnd), tB)
    hum = _band(int(1.35 * SR), rnd, 60, 900) * 0.05
    add(np.stack([hum, hum], 1).astype(np.float32), tB)
    add(core.sfx("pop", rnd), tB + 0.18)
    add(core.sfx("pop", rnd), tB + 0.5)
    add(clunk(rnd, 0.5), tC)
    ts = np.arange(int(rew_s * SR)) / SR                  # C: дорожка основы задом наперёд с ускорением
    tb_a = np.interp(ts, np.arange(nC) / FPS, tb_rew)
    idx = np.clip((tb_a * SR).astype(int), 0, len(base) - 1)
    sq = base[idx] * 0.55
    hiss = _band(len(ts), rnd, 2000, 9000) * 0.04
    whine = np.sin(2 * np.pi * np.cumsum(900 + 2600 * np.interp(ts, np.arange(nC) / FPS, np.r_[0, np.abs(np.diff(tb_rew))] * FPS / 30)) / SR) * 0.03
    fade = np.minimum(1, np.minimum(ts / 0.05, (rew_s - ts) / 0.08)).clip(0, 1)
    add(((sq + np.stack([hiss + whine] * 2, 1)) * fade[:, None]).astype(np.float32), tC)
    add(clunk(rnd, 0.5), tD)
    d_seg = base[:iC].copy()                          # D: курс до точки кольца; музыка гаснет к концу
    nf = int(0.6 * SR)
    d_seg[-nf:] -= mus[iC - nf:iC] * (1 - np.linspace(1, 0, nf))[:, None]
    add(d_seg, tD)
    wav = out.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(wav)], input=np.clip(mixed, -1, 1).tobytes(), check=True)

    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(wav), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                            "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    wr = lambda fr: enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())

    o_pause, o_rew, o_play = osd_spr("pause", "ПАУЗА", col), osd_spr("rew", "ПЕРЕМОТКА", col), osd_spr("play", "С НАЧАЛА", col)
    fh = font("display-heavy", 150 if max(len(x) for x in stop) <= 10 else 104)
    s1 = text_spr([stop[0]], fh, WHT, 540, 905, deg=-3)
    s2 = text_spr([stop[1]], fh, YEL, 540, 1085, deg=-3)

    # A
    b = Base(P, st, dev)
    last = None
    for f in range(nA):
        last = b.frame(CUT + f / FPS)
        wr(last)
    b.close()
    # B: пауза
    for f in range(nB):
        t = f / FPS
        z = 1 + (zoom_to - 1) * ease(t / 0.5)
        hh, ww = int(H / z) // 2 * 2, int(W / z) // 2 * 2
        y0, x0 = int((H - hh) * 0.3), (W - ww) // 2
        fr = F.interpolate(last[y0:y0 + hh, x0:x0 + ww].permute(2, 0, 1)[None].float(), size=(H, W), mode="bilinear",
                           align_corners=False)[0].permute(1, 2, 0).half()
        fr = vhs(fr, t + (f % 2) * 0.003, 0.28 * strength, g)
        if (f // 9) % 2 == 0 or f > 20:
            put(fr, o_pause)
        k1, k2 = (t - 0.18) / 0.16, (t - 0.5) / 0.16
        if k1 > 0:
            put(fr, s1, 1.0, min(1.0, k1 * 2), scale=1.35 - 0.35 * ease_back(k1))
        if k2 > 0:
            put(fr, s2, 1.0, min(1.0, k2 * 2), scale=1.35 - 0.35 * ease_back(k2))
        wr(fr)
    # C: перемотка
    for f in range(nC):
        tb = tb_rew[f]
        small = bank[int(round(tb * FPS))].to(DEV).half().permute(2, 0, 1)[None]
        fr = F.interpolate(small.float(), size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
        fr = vhs(fr, tC + f / FPS, strength, g)
        if (f // 8) % 2 == 0 or f < 8:
            put(fr, o_rew)
        put(fr, counter_spr(int(math.ceil(tb)), col))
        if f < 3:
            fr = fr * 0.5 + 128 * 0.5 * (f < 1)
        wr(fr)
    # D: курс
    b = Base(P, st, dev)
    for f in range(nD):
        t = f / FPS
        fr = b.frame(t)
        if t < 0.6:
            fr = vhs(fr, tD + t, strength * (1 - ease(t / 0.6)) * 0.9, g)
        if t < 1.6 and ((f // 9) % 2 == 0 or t < 0.6):
            put(fr, o_play, 1.0, min(1.0, (1.6 - t) / 0.2))
        if t < 1.6:
            put(fr, counter_spr(0, col), 1.0, min(1.0, (1.6 - t) / 0.2))
        wr(fr)
    b.close()
    enc.stdin.close()
    enc.wait()
    wav.unlink(missing_ok=True)
    return out, dict(A=nA, B=nB, C=nC, D=nD, total=total)


if __name__ == "__main__":
    import json
    import time
    from es_ya_phone import Phone
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    v = pick_var(a, sys.argv[sys.argv.index("--var") + 1] if "--var" in sys.argv else 0)
    t0 = time.time()
    ph = Phone()
    st = ph.states(a)
    ph.close()
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        print(render(a, st, Path(sys.argv[3]), v), f"{time.time() - t0:.1f}s")
