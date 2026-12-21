"""Яндекс «ES YA», концепция 33 «Бит-ремикс» — свой цикл сборки (основа es_ya_core не подходит: другой порядок и длительность).

Фразы Егора (только из vocals.wav) нарезаны в трек на сетке долей бита: «По-по-по-ПОЗДРАВЛЯЮ!» → «Ребята!» → «что ИИ-ИИ
это сложно?» → «Погнали! Погнали!» → «Берём телефон / открываем ya.ru» → «пишем вопрос» → вопрос печатается в ритм
(буква на 1/16, крупное слово над телефоном) → «Нажимаем кнопку Най-Най-НАЙТИ» → «Всё, нейросеть выдаёт готовый ответ»
(настоящий ответ на экране) → «Поздравляю, теперь вы умеете пользоваться ИИ-ИИ-ИИ!» → карточка ya.ru.
Каждая фраза начинается на долю бита — склейки картинки тоже на долю; Егор — кадры той же фразы (губы совпадают),
зум-удары 1.0…1.35 каждые 2 доли, вспышки на заиканиях, крупные слова поверх.

  python es_ya_c_remix.py <answers.json> <idx> <out.mp4> [--var N]
Переменные ролика (v): вопрос+ответ · бит/темп (3 трека) · цвета карточек (2) · порядок зум-ударов (2).
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

import es_ya_core as core
from es_ya_words import BLK, RED, WHT, YEL, blend_c, ease_out, ease_out_back, font, pick_var, text_w, to_t, word_sprite

ROOT = Path(__file__).resolve().parent
W, H, FPS, SR, DEV = core.W, core.H, core.FPS, core.SR, core.DEV
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
TRACKS = ["trap_591318", "phonk_633169", "hiphop90s_617537"]
FACE_CY = 760                        # центр зума: лицо (y 100–550) остаётся в кадре при 1.35


def beat_grid(path: Path):
    import librosa
    sr = 22050
    y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-t", "60", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                                     capture_output=True).stdout, np.float32).copy()
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    B = 60.0 / tempo
    while B < 0.42:
        B *= 2
    bt = librosa.frames_to_time(beats, sr=sr)
    m0 = float(next((b for b in bt if b >= 4.0), bt[0]))
    return B, m0


class Remix:
    def __init__(self, a: dict, v: int):
        self.a, self.v = a, v
        self.track = MUSIC_DIR / f"{TRACKS[v % 3]}.mp3"
        self.cols = [(RED, WHT), (YEL, BLK)] if (v // 3) % 2 == 0 else [(YEL, BLK), (RED, WHT)]
        self.zooms = [1.0, 1.18, 1.35, 1.1] if (v // 6) % 2 == 0 else [1.35, 1.0, 1.22, 1.08]
        self.B, self.m0 = beat_grid(self.track)
        self.seq, self.cur, self.fx = [], 0.0, []

    # ---------- сценарий ----------
    def add(self, va, vb, vis, text=None, beats=None, flash=False, style="w"):
        B = self.B
        d = (vb - va) / B if va is not None else 0
        L = beats if beats else max(0.5, math.ceil(d * 2 - 0.2) / 2)
        self.seq.append(dict(t=self.cur * B, dur=L * B, va=va, vb=vb, vis=vis, text=text, flash=flash, style=style,
                             zi=len(self.seq)))
        self.cur += L

    def script(self, q: str):
        e = lambda s: ("egor", s)
        po = (32.55, 32.71)
        for _ in range(3):
            self.add(*po, e(po[0]), "ПО-", beats=0.5, flash=True, style="h2")
        self.add(32.55, 33.40, e(32.55), "ПОЗДРАВЛЯЮ!", beats=2, style="h1")
        self.add(0.21, 0.80, e(0.21), "РЕБЯТА!", beats=1.5)
        self.add(2.22, 2.95, e(2.22), "ЧТО ИИ", beats=1.5)
        self.add(2.64, 2.95, e(2.64), "ИИ", beats=0.5, flash=True, style="h1")
        self.add(2.95, 3.85, e(2.95), "СЛОЖНО?", beats=2, style="h2")
        self.add(10.08, 10.48, ("card", 0), "ПОГНАЛИ!", beats=1, style="card")
        self.add(10.08, 10.48, ("card", 1), "ПОГНАЛИ!", beats=1, style="card")
        self.add(11.38, 12.45, ("phone", "safari_home"), "БЕРЁМ ТЕЛЕФОН", beats=2)
        self.add(12.52, 13.90, ("phone", "home"), "ОТКРЫВАЕМ YA.RU", beats=3, style="h1")
        self.add(17.56, 18.44, e(17.56), "ПИШЕМ ВОПРОС", beats=2, style="h2")
        n_beats = math.ceil(len(q) / 4) + 1
        self.add(None, None, ("type",), None, beats=n_beats)
        self.add(26.24, 26.88, ("phone", "input_last"), "НАЖИМАЕМ", beats=1.5)
        self.add(26.92, 27.12, ("phone", "input_last"), "НАЙ-", beats=0.5, flash=True, style="h2")
        self.add(26.92, 27.12, ("phone", "input_last"), "НАЙ-", beats=0.5, flash=True, style="h2")
        self.add(26.92, 27.52, ("phone", "find"), "НАЙТИ!", beats=1.5, style="h1")
        self.add(28.26, 30.22, ("answer",), "ГОТОВЫЙ ОТВЕТ", beats=max(4, math.ceil((30.22 - 28.26) / self.B) + 1))
        self.add(None, None, ("phone", "full"), None, beats=3)
        self.add(32.55, 34.93, e(32.55), "ПОЗДРАВЛЯЮ!", beats=max(4, math.ceil((34.93 - 32.55) / self.B * 2) / 2))
        ii = (35.08, 35.22)
        self.add(*ii, e(35.08), "И-", beats=0.5, flash=True, style="h2")
        self.add(*ii, e(35.08), "И-", beats=0.5, flash=True, style="h2")
        self.add(35.08, 35.45, e(35.08), "ИИ!", beats=1.5, style="h1")
        self.add(None, None, ("end",), None, beats=3)
        self.total = self.cur * self.B

    # ---------- звук ----------
    def audio(self, out: Path, st: dict):
        total = int((self.total + 0.2) * SR)
        rnd = np.random.default_rng(self.v)
        voice = np.zeros((total, 2), np.float32)
        fx = np.zeros_like(voice)

        def put(buf, x, t):
            i = int(t * SR); j = min(len(buf), i + len(x))
            if j > i:
                buf[i:j] += x[:j - i]

        for s in self.seq:
            if s["va"] is None:
                continue
            x = core._wav(core.VOC, s["va"], s["vb"] - s["va"])
            n1, n2 = int(0.004 * SR), int(0.03 * SR)
            x[:n1] *= np.linspace(0, 1, n1)[:, None]; x[-n2:] *= np.linspace(1, 0, n2)[:, None]
            x = x[:int(s["dur"] * SR)]
            put(voice, x * 1.1, s["t"])
        for s in self.seq:
            k = s["vis"][0]
            if s["zi"] == 0:
                put(fx, core.sfx("boom", rnd), s["t"])
            if s["style"] == "card" and s["vis"][1] == 0:
                put(fx, core.sfx("boom", rnd), s["t"])
            if k == "phone" and s["vis"][1] in ("safari_home", "home"):
                put(fx, core.sfx("whoosh", rnd), max(0, s["t"] - 0.12))
            if k == "phone" and s["vis"][1] == "find":
                put(fx, core.sfx("tap", rnd), s["t"])
            if k == "type":
                for i in range(len(self.a["q"])):
                    put(fx, core.sfx("click", rnd) * 0.9, s["t"] + (i + 1) * self.B / 4)
            if k == "phone" and s["vis"][1] == "full":
                put(fx, core.sfx("ding", rnd), s["t"])
            if k == "end":
                put(fx, core.sfx("pop", rnd), s["t"])
        m = core._wav(self.track, self.m0, self.total + 0.5)[:total]
        if len(m) < total:
            m = np.concatenate([m, np.zeros((total - len(m), 2), np.float32)])
        env = np.abs(voice).max(1)
        k = int(0.08 * SR)
        env = np.convolve(env, np.ones(k) / k, "same")
        duck = 1 - 0.35 * np.clip(env / 0.05, 0, 1)
        fade = np.ones(total, np.float32); nf = int(1.0 * SR); fade[-nf:] = np.linspace(1, 0, nf)
        mix = voice + fx * 0.6 + m * (10 ** (-13 / 20) / max(1e-6, np.abs(m).max()) * duck * fade)[:, None]
        mix = np.clip(mix, -1, 1).astype(np.float32)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(out)], input=mix.tobytes(), check=True)

    # ---------- картинка ----------
    def _zoom(self, img: torch.Tensor, k: float) -> torch.Tensor:
        if k <= 1.001:
            return img.half()
        ch, cw = int(H / k) // 2 * 2, int(W / k) // 2 * 2
        y0 = int(min(H - ch, max(0, FACE_CY - ch / 2)))
        x0 = (W - cw) // 2
        c = img[y0:y0 + ch, x0:x0 + cw].permute(2, 0, 1)[None].half()
        return F.interpolate(c, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0)

    def render(self, st: dict, out: Path):
        q = self.a["q"]
        self.script(q)
        tmp_a = out.with_suffix(".wav")
        self.audio(tmp_a, st)
        dev = core.Device()
        rd = core.Reader(11.0, 12.0)
        bg_ph = (core.blur(rd.at(11.6)) * 0.55).half()
        rd.close()
        spr = {}
        for s in self.seq:
            if s["text"] and s["style"] != "card":
                size = 120 if len(s["text"]) <= 8 else 96
                while text_w(s["text"], font("display-heavy", size)) > 780:
                    size -= 4
                if s["style"] == "w":
                    im = word_sprite(s["text"], size, fill=WHT)
                else:
                    bx, fg = self.cols[0] if s["style"] == "h1" else self.cols[1]
                    im = word_sprite(s["text"], size, fill=fg, box=bx, pad_x=int(size * .2), pad_y=int(size * .06), radius=int(size * .2))
                spr[s["zi"]] = to_t(im)
        card_w = to_t(word_sprite("ПОГНАЛИ!", 190, fill=WHT))
        card_k = to_t(word_sprite("ПОГНАЛИ!", 190, fill=BLK, shadow=False))
        end_s = to_t(word_sprite("ya.ru", 230, fill=WHT))
        end_t = to_t(word_sprite("Теперь вы умеете", 76, fill=WHT, fname="display-bold"))
        words = q.split()
        wspr = {}
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                                "-i", "-", "-i", str(tmp_a), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21",
                                "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                                "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
        n = int(round(self.total * FPS))
        si, reader = -1, None
        for f in range(n):
            t = f / FPS
            while si + 1 < len(self.seq) and self.seq[si + 1]["t"] <= t + 1e-6:
                si += 1
                if reader:
                    reader.close(); reader = None
            s = self.seq[si]
            tr = t - s["t"]
            kind = s["vis"][0]
            zk = self.zooms[(s["zi"] + int(tr / (2 * self.B))) % len(self.zooms)]
            if kind == "egor":
                if reader is None:
                    reader = core.Reader(s["vis"][1], s["vis"][1] + s["dur"] + 0.3)
                fr = self._zoom(reader.at(s["vis"][1] + tr), zk)
            elif kind == "card":
                bgc = RED if s["vis"][1] == 0 else YEL
                fr = torch.tensor(bgc, device=DEV, dtype=torch.half).expand(H, W, 3).clone()
                fr = blend_c(fr, card_w if s["vis"][1] == 0 else card_k, 540, 960, 1.4 - 0.4 * ease_out_back(tr / 0.25, 1.5))
            elif kind == "end":
                fr = torch.tensor(RED, device=DEV, dtype=torch.half).expand(H, W, 3).clone()
                fr = blend_c(fr, end_t, 540, 780, 1.0, min(1, tr / 0.15))
                fr = blend_c(fr, end_s, 540, 940, 0.5 + 0.5 * ease_out_back(tr / 0.3, 1.8))
            else:
                if kind == "type":
                    nch = min(len(q), int(tr / (self.B / 4)))
                    png = st["input"][min(nch, len(st["input"]) - 1)]
                elif kind == "answer":
                    p = tr / s["dur"]
                    png = st["loading"] if p < 0.12 else st["stream"][min(len(st["stream"]) - 1, int((p - 0.12) / 0.8 * len(st["stream"])))]
                else:
                    key = s["vis"][1]
                    png = st["input"][-1] if key == "input_last" else st[key]
                sc = 0.8 if kind in ("type", "answer") or s["vis"][1] in ("input_last", "find", "full") else 0.8 + 0.06 * (1 - ease_out(tr / 0.3))
                fr = dev.paste(bg_ph.clone(), png, 440 + 160 * (1 - ease_out(tr / 0.22)) if s["vis"][1] in ("safari_home",) else 440,
                               scale=sc)
                if kind == "type":
                    nch = min(len(q), int(tr / (self.B / 4)))
                    typed = q[:nch]
                    wi = len(typed.split()) - 1 if typed.strip() else -1
                    if wi >= 0:
                        wd = words[wi].upper()
                        if wd not in wspr:
                            size = 110
                            while text_w(wd, font("display-heavy", size)) > 780:
                                size -= 4
                            bx, fg = self.cols[wi % 2]
                            wspr[wd] = to_t(word_sprite(wd, size, fill=fg, box=bx, pad_x=24, pad_y=6, radius=22))
                        fr = blend_c(fr, wspr[wd], 540, 318, 1.0)
            if s["text"] and s["zi"] in spr:
                y = 318 if kind in ("phone", "answer", "type") else 1180
                fr = blend_c(fr, spr[s["zi"]], 540, y, 0.5 + 0.5 * ease_out_back(tr / 0.16, 2.2), min(1, tr / 0.05))
            if s["flash"] and tr < 0.07:
                fr = fr * 0.5 + 127
            enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())
        reader and reader.close()
        enc.stdin.close(); enc.wait()
        tmp_a.unlink(missing_ok=True)
        return out


if __name__ == "__main__":
    import json
    import time
    from es_ya_phone import Phone
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    v = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else pick_var(a)
    t0 = time.time()
    ph = Phone(); st = ph.states(a); ph.close()
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = Remix(a, v)
        r.render(st, Path(sys.argv[3]))
    print(f"remix v={v} B={r.B:.3f}s total={r.total:.1f}s in {time.time() - t0:.1f}s")
