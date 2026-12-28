"""Своя музыка, сгенерированная кодом (28.12, Яндекс 1/2 — 2637/2636): TikTok глушил даже «Pixabay без Content ID»
(26.12), а трек, которого нет ни в одной базе, не найдёт ни TikTok, ни YouTube.
Синтез: бочка/малый/клэп/хэты, бас (саб/808), электропиано (FM), пэд (пила + фильтр), щипок (Karplus-Strong),
реверб; стили lofi / house / pop / funk / trap. Аккорды — диатонические прогрессии, ритм — сетка с качанием.

  python own_music.py make 40          → output/_work/own_music/om_XX_<стиль>.wav (48 кГц стерео, ~96 с) + list.json
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/own_music"
SR = 48000

PROG = {  # ступени (0 = тоника), лад
    "maj": [[0, 4, 5, 3], [0, 5, 3, 4], [5, 3, 0, 4], [0, 3, 4, 3], [3, 4, 0, 5], [0, 5, 1, 4]],
    "min": [[0, 5, 2, 6], [0, 3, 4, 0], [0, 6, 5, 4], [0, 5, 6, 4], [0, 2, 5, 4], [0, 3, 6, 5]],
}
SCALE = {"maj": [0, 2, 4, 5, 7, 9, 11], "min": [0, 2, 3, 5, 7, 8, 10]}


def hz(m):
    return 440.0 * 2 ** ((np.asarray(m, float) - 69) / 12)


def env_ad(n, a, d):
    t = np.arange(n) / SR
    e = np.exp(-t / max(d, 1e-4))
    na = max(1, int(a * SR))
    e[:na] *= np.linspace(0, 1, na)
    return e


def lp(x, f, order=2):
    return signal.sosfilt(signal.butter(order, min(f, SR * 0.45), "low", fs=SR, output="sos"), x)


def hp(x, f, order=2):
    return signal.sosfilt(signal.butter(order, f, "high", fs=SR, output="sos"), x)


def bp(x, f1, f2, order=2):
    return signal.sosfilt(signal.butter(order, [f1, f2], "band", fs=SR, output="sos"), x)


# ---------- инструменты ----------
def kick(rng, tone=1.0):
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 46 * tone + 120 * np.exp(-t / 0.028)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.26)
    cl = hp(rng.standard_normal(n), 2500) * np.exp(-t / 0.003) * 0.25
    return np.tanh(1.6 * (x + cl)) * 0.9


def snare(rng):
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    nz = bp(rng.standard_normal(n), 1200, 7000) * np.exp(-t / 0.09)
    tn = np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.05)
    return (0.7 * nz / (np.abs(nz).max() + 1e-9) + 0.45 * tn) * 0.8


def clap(rng):
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    nz = bp(rng.standard_normal(n), 900, 5000)
    e = np.zeros(n)
    for k, d in enumerate((0.0, 0.011, 0.022)):
        i = int(d * SR)
        e[i:] += np.exp(-(t[: n - i]) / (0.006 if k < 2 else 0.13))
    x = nz * e
    return x / (np.abs(x).max() + 1e-9) * 0.75


def hat(rng, open_=False):
    n = int((0.32 if open_ else 0.07) * SR)
    t = np.arange(n) / SR
    x = hp(rng.standard_normal(n), 7000, 4) * np.exp(-t / (0.11 if open_ else 0.018))
    return x / (np.abs(x).max() + 1e-9) * 0.36


def bass_note(f, dur, kind="sub", glide_from=None):
    n = int(dur * SR)
    t = np.arange(n) / SR
    if kind == "808":
        ff = np.full(n, f)
        if glide_from:
            g = min(n, int(0.06 * SR))
            ff[:g] = np.geomspace(glide_from, f, g)
        ph = 2 * np.pi * np.cumsum(ff) / SR
        x = np.tanh(1.8 * np.sin(ph)) * np.exp(-t / 0.9)
    else:
        ph = 2 * np.pi * f * t
        x = np.tanh(1.3 * (np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)))
    e = np.ones(n)
    a, r = int(0.004 * SR), min(n // 2, int(0.03 * SR))
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r)
    return x * e * 0.8


def ep_chord(freqs, dur, bright=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        idx = (1.2 * bright) * np.exp(-t / 0.35)
        x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
        x += 0.15 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.2)
        out += x * np.exp(-t / 1.4)
    r = min(n // 3, int(0.08 * SR))
    out[-r:] *= np.linspace(1, 0, r)
    out *= 1 + 0.12 * np.sin(2 * np.pi * 4.5 * t)          # трепет
    return out / max(1, len(freqs)) * 0.9


def pad_chord(freqs, dur, cutoff=2200):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        for det in (-0.006, 0.0, 0.007):
            ph = (f * (1 + det) * t + np.random.rand()) % 1.0
            out += 2 * ph - 1
    out = lp(out, cutoff, 2)
    a, r = int(0.25 * SR), min(n // 2, int(0.35 * SR))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r)
    return out * e / (3 * max(1, len(freqs))) * 0.8


def pluck(f, dur, rng, damp=0.996, bright=0.5):
    n = int(dur * SR)
    N = max(2, int(SR / f))
    exc = np.zeros(n)
    burst = rng.uniform(-1, 1, N)
    burst = lp(burst, 1500 + 6000 * bright, 1)
    exc[:N] = burst
    a = np.zeros(N + 2)
    a[0] = 1.0
    a[N] = -damp / 2
    a[N + 1] = -damp / 2
    y = signal.lfilter([1.0], a, exc)
    r = min(n // 3, int(0.05 * SR))
    y[-r:] *= np.linspace(1, 0, r)
    return y * 0.6


def place(buf, x, t, gain=1.0, pan=0.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(x))
    lg, rg = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    buf[i:j, 0] += x[: j - i] * gain * lg * 1.414
    buf[i:j, 1] += x[: j - i] * gain * rg * 1.414


def reverb(x, rng, size=1.3, wet=0.18):
    n = int(size * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal((n, 2)) * np.exp(-t / (size / 4.5))[:, None]
    ir = lp(ir.T, 5000).T
    ir /= np.sqrt((ir ** 2).sum(0))
    y = np.stack([signal.fftconvolve(x[:, c], ir[:, c])[: len(x)] for c in range(2)], 1)
    return x + wet * y


# ---------- трек ----------
STYLES = {
    "lofi": dict(bpm=(74, 90), swing=0.6, mode=("maj", "min"), keys="ep", bass="sub", drums="lofi"),
    "house": dict(bpm=(118, 124), swing=0.5, mode=("min", "maj"), keys="pad", bass="sub", drums="house"),
    "pop": dict(bpm=(96, 110), swing=0.5, mode=("maj",), keys="ep", bass="sub", drums="pop"),
    "funk": dict(bpm=(100, 112), swing=0.54, mode=("min", "maj"), keys="ep", bass="sub", drums="funk"),
    "trap": dict(bpm=(136, 146), swing=0.5, mode=("min",), keys="pad", bass="808", drums="trap"),
}


def chord_notes(root, mode, deg, seventh, octave=4):
    sc = SCALE[mode]
    ns = []
    for k in (0, 2, 4) + ((6,) if seventh else ()):
        i = deg + k
        ns.append(12 * (octave + 1) + root + sc[i % 7] + 12 * (i // 7))
    return ns


def make_track(seed: int, style: str, dur: float = 96.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    np.random.seed(seed)
    S = STYLES[style]
    bpm = float(rng.integers(S["bpm"][0], S["bpm"][1] + 1))
    mode = S["mode"][int(rng.integers(len(S["mode"])))]
    root = int(rng.integers(0, 12))
    prog = PROG[mode][int(rng.integers(len(PROG[mode])))]
    seventh = style in ("lofi", "funk") or rng.random() < 0.4
    beat = 60.0 / bpm
    bar = 4 * beat
    nbars = int(np.ceil(dur / bar)) + 1
    n = int((nbars * bar + 2) * SR)
    drums, bassb, keys, plk = (np.zeros((n, 2)) for _ in range(4))
    sw = S["swing"]

    def t16(b, s):                                   # такт b, шестнадцатая s (0..15); качание — на нечётных шестнадцатых
        pos = (0.0, 0.5 * sw, 0.5, 0.5 + 0.5 * sw)
        return b * bar + (s // 4) * beat + pos[s % 4] * beat

    K, SN, CL = kick(rng, 0.95 + 0.1 * rng.random()), snare(rng), clap(rng)
    HC, HO = hat(rng), hat(rng, True)
    chords_per_bar = 1 if style in ("house", "pop", "funk") and rng.random() < 0.5 else 0.5  # 1 аккорд на 1 или 2 такта
    intro = 2
    brk = (nbars // 2, nbars // 2 + 2)                # 2 такта без барабанов посередине
    for b in range(nbars):
        ci = int(b * chords_per_bar) % len(prog)
        deg = prog[ci]
        cn = chord_notes(root, mode, deg, seventh, 4 if root < 6 else 3)
        rootn = 12 * 3 + root + SCALE[mode][deg % 7] - (12 if root >= 8 else 0)
        new_chord = (chords_per_bar == 1) or (b % 2 == 0)
        # клавиши / пэд
        if new_chord:
            cd = bar / chords_per_bar
            if S["keys"] == "ep":
                if style == "funk":
                    for s in (2, 6, 10, 14):
                        place(keys, ep_chord(hz(cn), beat * 0.45, 1.3), t16(b, s), 0.5, rng.uniform(-0.2, 0.2))
                    if chords_per_bar == 0.5:
                        for s in (2, 6, 10, 14):
                            place(keys, ep_chord(hz(cn), beat * 0.45, 1.3), t16(b + 1, s), 0.5, rng.uniform(-0.2, 0.2))
                else:
                    place(keys, ep_chord(hz(cn), cd, 0.9), b * bar, 0.6, 0.0)
            else:
                pc = pad_chord(hz(cn), cd, 1800 if style == "trap" else 2600)
                place(keys, pc, b * bar, 0.55, 0.0)
        # щипок: арпеджио / мелодия из звуков аккорда
        if b >= 1:
            pat = {"house": range(0, 16, 2), "pop": (0, 3, 6, 8, 10, 12, 14), "lofi": (0, 6, 8, 14), "funk": (0, 3, 7, 10, 12),
                   "trap": (0, 3, 6, 10, 12)}[style]
            ar = cn + [cn[0] + 12, cn[1] + 12]
            for k, s in enumerate(pat):
                if style == "lofi" and rng.random() < 0.3:
                    continue
                m = ar[(k * 2 + b) % len(ar)] + 12
                place(plk, pluck(hz(m), beat * 1.2, rng, 0.995, 0.4 + 0.2 * rng.random()), t16(b, s),
                      0.33 * (0.8 + 0.4 * rng.random()), 0.35 if k % 2 else -0.35)
        # бас
        bk = S["bass"]
        if style == "house":
            for s in (2, 6, 10, 14):
                place(bassb, bass_note(hz(rootn), beat * 0.4), t16(b, s), 0.75)
        elif style == "funk":
            for s, o in ((0, 0), (3, 12), (6, 0), (8, 0), (10, 12), (11, 0), (14, 7)):
                place(bassb, bass_note(hz(rootn + o), beat * 0.22), t16(b, s), 0.7)
        elif bk == "808":
            prev = None
            for s in (0, 7, 10):
                f = hz(rootn - 12 + (12 if s == 10 and rng.random() < 0.4 else 0))
                place(bassb, bass_note(f, beat * 1.4, "808", prev), t16(b, s), 0.85)
                prev = f
        else:
            for s in ((0, 6, 8, 14) if style == "pop" else (0, 10)):
                place(bassb, bass_note(hz(rootn), beat * (0.9 if style == "pop" else 1.6)), t16(b, s), 0.75)
        # барабаны
        if b < intro or brk[0] <= b < brk[1]:
            continue
        d = S["drums"]
        if d == "house":
            for s in (0, 4, 8, 12):
                place(drums, K, t16(b, s), 1.0)
            for s in (4, 12):
                place(drums, CL, t16(b, s), 0.42)
            for s in (2, 6, 10, 14):
                place(drums, HO, t16(b, s), 0.35, 0.2)
            for s in range(16):
                place(drums, HC, t16(b, s), 0.12 + 0.08 * rng.random(), -0.2)
        elif d == "trap":
            for s in (0, 7, 11) if b % 2 == 0 else (0, 3, 10):
                place(drums, K, t16(b, s), 1.0)
            place(drums, CL, t16(b, 8), 0.45)
            place(drums, SN, t16(b, 8), 0.25)
            for s in range(0, 16, 2):
                place(drums, HC, t16(b, s), 0.28, 0.15)
                if rng.random() < 0.25:                    # дробь
                    for r in range(3):
                        place(drums, HC, t16(b, s) + r * beat / 6, 0.18, 0.15)
        else:
            ks = {"lofi": (0, 7, 10), "pop": (0, 8, 10), "funk": (0, 3, 10)}[d]
            for s in ks:
                place(drums, K, t16(b, s), 0.95)
            for s in (4, 12):
                place(drums, SN if d != "pop" else CL, t16(b, s), 0.38)
            step = 1 if d == "funk" else 2
            for s in range(0, 16, step):
                place(drums, HC, t16(b, s), (0.22 if s % 4 == 0 else 0.13) * (0.7 + 0.5 * rng.random()), -0.15)
    # сведение
    if style == "house":                                  # «качание» пэда и баса от бочки
        tt = np.arange(n) / SR
        ph = (tt % beat) / beat
        pump = 0.45 + 0.55 * np.clip(ph / 0.45, 0, 1)
        keys *= pump[:, None]
        bassb *= (0.6 + 0.4 * np.clip(ph / 0.3, 0, 1))[:, None]
    mel = reverb(keys + plk, rng, 1.4 if style in ("lofi", "trap") else 1.1, 0.22)
    mix = drums * 0.85 + bassb * 0.9 + mel
    if style == "lofi":                                   # мягкий верх, лёгкий треск пластинки
        mix = lp(mix.T, 9000).T
        cr = np.zeros(n)
        idx = rng.integers(0, n, int(n / SR * 6))
        cr[idx] = rng.uniform(-0.25, 0.25, len(idx))
        mix += (lp(cr, 4000) + 0.004 * lp(rng.standard_normal(n), 3000))[:, None]
    mix = hp(mix.T, 32).T
    # мягкий компрессор + ограничитель
    rms = np.sqrt(signal.sosfilt(signal.butter(1, 4, "low", fs=SR, output="sos"), (mix ** 2).mean(1)) + 1e-9)
    g = np.minimum(1.0, (0.18 / rms) ** 0.35)
    mix *= g[:, None]
    mix = np.tanh(mix / (np.abs(mix).max() + 1e-9) * 1.4) / np.tanh(1.4)
    mix *= 0.89
    nf = int(0.05 * SR)
    mix[:nf] *= np.linspace(0, 1, nf)[:, None]
    return mix[: int(dur * SR)].astype(np.float32), dict(bpm=bpm, mode=mode, root=root, prog=prog, style=style)


def _one(args):
    k, style = args
    x, meta = make_track(9000 + k * 7, style)
    p = OUT / f"om_{k:02d}_{style}.wav"
    import soundfile as sf
    sf.write(p, x, SR, subtype="PCM_16")
    meta.update(file=p.name, seed=9000 + k * 7)
    return meta


def make(n: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    order = ["pop", "house", "lofi", "funk", "trap"]
    jobs = [(k, order[k % len(order)]) for k in range(n)]
    with ProcessPoolExecutor(8) as ex:
        meta = list(ex.map(_one, jobs))
    (OUT / "list.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(meta), "треков →", OUT)


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"]:
        make(int(sys.argv[2]) if len(sys.argv) > 2 else 40)
