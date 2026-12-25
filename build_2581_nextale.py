#!/usr/bin/env python3
"""POST-2581 Nextale — 500 TT + 500 YT из одобренных роликов сериалов (2365 ×30 + ×100, концовка 2451).

ТЗ (23.12): «креативы согласовали, нужно только заменить скринкасты, чтобы открывался именно этот сайт
(nextale.com/watch), проверить корректность субтитров (у нас были ошибки)». Юзер: «не тайп в браузер, а как-то красиво
сам сайт показать; на субтитры смотрим сильно».

  • ролик серии — как в 2365 (сценарии specs/ + specs100/, переходы, музыка по настроению, сверка кадров);
  • субтитры — subs_2581 (вычитаны против речи по чистому голосу, без «*», хвосты не отдельной строкой, деление строки
    по запятой/точке);
  • концовка 4,6 с — end_2581: кадр серии уходит в экран iPhone → Safari, nextale.com/watch (настоящий сайт) →
    прокрутка до полки → нажатие на постер → страница сериала → «Watch ep 1 free»; сверху вопрос серии, потом
    «Watch the full series / on nextale.com/watch».

  python build_2581_nextale.py --test                 # 4 ролика → output/_work/2581/test
  python build_2581_nextale.py --plat TT --n 500      # партия
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("S2365_SET", "30")
if torch.cuda.is_available():                              # ожидание видеокарты без холостого цикла процессора (24.12)
    import ctypes
    try:
        ctypes.WinDLL(str(Path(torch.__file__).parent / "lib" / "cudart64_12.dll")).cudaSetDeviceFlags(4)
    except OSError:
        pass
import build_2365_series as S  # noqa: E402
import end_2581 as E  # noqa: E402
import subs_2581 as SF  # noqa: E402

S.SPEC_DIR = S.WORK / "specs100"                              # к ×30 добавляем ×100: все одобренные сценарии
S.load_specs()
B, X = S.B, S.X
W, H, FPS, DEV = S.W, S.H, S.FPS, S.DEV
SFX = S.SFX
END_D = E.END_N / FPS
S.CTA_D = END_D                                               # звук: длина концовки
WORK = ROOT / "output" / "_work" / "2581"
SITE = E.Site(DEV)
KEYS = sorted(k for k in S.V if k not in ("glut", "eof", "bill") and not k.startswith("pw")) + ["glut", "eof", "bill"]  # pw: сериала нет на сайте
CTA_TXT = [["Watch the full series", "on nextale.com/watch"], ["Watch episode 1 free", "on nextale.com/watch"],
           ["Watch what happens next", "on nextale.com/watch"]]
SECTIONS = ["Drama that hits", "Romance worth staying up for", "Thrillers with a twist", "Nextale Originals"]
CLOCKS = ["9:41", "10:17", "11:32", "12:08", "13:46", "14:21", "15:03", "16:54", "18:12", "19:37", "20:45", "21:58",
          "22:26", "23:14", "0:37", "8:52"]


def split_points(ws: list[str], nch: int) -> list[int]:
    """Деление реплики на nch строк: у ровной границы, но лучше после запятой/точки (±2 слова)."""
    cuts = [0]
    for q in range(1, nch):
        ideal = round(len(ws) * q / nch)
        best, score = ideal, 9.0
        for c in range(max(cuts[-1] + 1, ideal - 2), min(len(ws) - 1, ideal + 2) + 1):
            s = abs(c - ideal) * 1.0 - (2.5 if ws[c - 1][-1:] in ",.?!;:—" else 0.0)
            if s < score:
                best, score = c, s
        cuts.append(best)
    return cuts + [len(ws)]


def end_layers(lays: list, spec: dict, v: dict, hf, dur: float, total: float) -> None:
    """Текст концовки над телефоном: вопрос серии (шрифт ролика) → «Watch the full series» + крупно «nextale.com/watch»."""
    q = [spec["cta"][0]]
    lays.append(B.Layer(X.T(q, hf, X.fit(q, hf, 88)), 340, dur + 0.05, dur + 1.75, fade=0.15))
    c1, dom = CTA_TXT[v["text"]][0], "nextale.com/watch"
    fb = X.FN["ttB"]
    lays.append(B.Layer(X.T([c1], fb, X.fit([c1], fb, 58)), 292, dur + 1.8, total + 1, fade=0.18))
    lays.append(B.Layer(X.T([dom], fb, X.fit([dom], fb, 90)), 382, dur + 1.85, total + 1, fade=0.18))


_POOL: list[bytearray] = []                                  # буферы кадров nv12 повторно: без новых 3 МБ на кадр
_LENT: dict[int, list] = {}                                  # (Windows обнуляет каждую новую страницу — ~30 % ядра, 24.12)


def _give_back(frs) -> None:
    for buf in _LENT.pop(id(frs), ()):
        if len(_POOL) < 480:
            _POOL.append(buf)


def _read_full(pipe, arr: np.ndarray) -> None:
    mv, got = memoryview(arr).cast("B"), 0
    while got < len(mv):
        g = pipe.readinto(mv[got:])
        if not g:
            raise EOFError("слизь закончилась раньше ролика")
        got += g


def _rgb_mean_grid(f_: np.ndarray, is709: bool = False) -> np.ndarray:
    """среднее RGB по сетке [::20, ::20] из nv12 — та же мера, что у S.piece_frames на rgb24 (повторы кадров)."""
    y = (f_[:H:20, ::20].astype(np.float32) - 16) * (255 / 219)
    u = (f_[H::10, 0::20][:y.shape[0]].astype(np.float32) - 128) * (255 / 224)
    v = (f_[H::10, 1::20][:y.shape[0]].astype(np.float32) - 128) * (255 / 224)
    kr, kb = (0.2126, 0.0722) if is709 else (0.299, 0.114)
    r = y + 2 * (1 - kr) * v
    b = y + 2 * (1 - kb) * u
    g = (y - kr * r - kb * b) / (1 - kr - kb)
    return np.round((np.clip(r - 2.29, 0, 255) + np.clip(g - 1.71, 0, 255) + np.clip(b - 2.0, 0, 255)) / 3)


def piece_frames_nv12(ep: str, a_f: int, n: int) -> list[np.ndarray]:
    """S.piece_frames, но кадры nv12 (3 МБ вместо 6, без перевода цвета на процессоре); RGB — на видеокарте (nv12_rgb)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{a_f / FPS:.4f}", "-i", str(S.SRC / f"{S.EP[ep]}.mp4"),
                          "-frames:v", str(n), "-vf", f"scale={W}:{H}", "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "nv12", "-"], stdout=subprocess.PIPE)
    sz, out, lent = W * H * 3 // 2, [], []
    for _ in range(n):
        try:
            buf = _POOL.pop()
        except IndexError:
            buf = bytearray(sz)
        lent.append(buf)
        got = p.stdout.readinto(buf)
        while got and got < sz:
            g2 = p.stdout.readinto(memoryview(buf)[got:])
            if not g2:
                break
            got += g2
        if got < sz:
            break
        out.append(np.frombuffer(buf, np.uint8).reshape(H * 3 // 2, W))
    p.stdout.close()
    p.wait()
    _LENT[id(out)] = lent
    # серии клиента — 24 к/с, растянутые до 30 повтором каждого 5-го кадра: на движении это «фриз» → повтор заменяем
    # смесью соседних (один план; сразу после вспышки/склейки — только медленное движение, иначе NVENC выдаёт копию)
    is709 = m709(ep)
    sm = np.stack([_rgb_mean_grid(f_, is709) for f_ in out])
    d = np.abs(np.diff(sm, axis=0)).mean((1, 2))
    # двойной повтор посреди движения (3 почти одинаковых кадра подряд) → два средних — по прямой к следующему кадру
    dbl = set()
    for i in range(1, len(d) - 2):
        if d[i] < 0.15 and d[i + 1] < 0.3 and d[i - 1] > 0.6 and 0.6 < d[i + 2] < 30 and not dbl & {i, i + 1}:
            a0, a3 = out[i].astype(np.float32), out[i + 3].astype(np.float32)
            for q in (1, 2):
                out[i + q] = (a0 + (a3 - a0) * (q / 3) + 0.5).astype(np.uint8)
            dbl |= {i + 1, i + 2}
    dup = {i + 1 for i in range(len(d) - 1)
           if d[i] < 0.35 and 0.25 < d[i + 1] < 30 and (i == 0 or d[i - 1] < 30 or d[i + 1] < 8)
           and not dbl & {i, i + 1, i + 2}}
    for m in sorted(dup):
        out[m] = ((out[m - 1].astype(np.uint16) + out[m + 1]) // 2).astype(np.uint8)
    dup |= dbl
    # повтор сразу ПОСЛЕ склейки внутри куска → 4 своих кадра (без повтора) растягиваем на 5 мест вперёд
    for i in range(1, len(d) - 4):
        m = i + 1
        if d[i] < 0.35 and d[i - 1] >= 30 and m not in dup and max(d[i + 1:i + 4]) < 30:
            u = [out[q].astype(np.float32) for q in (i, i + 2, i + 3, i + 4)]
            for s in range(1, 4):
                x = s * 0.75
                lo = int(x)
                w = x - lo
                out[i + s] = (u[lo] * (1 - w) + u[lo + 1] * w + 0.5).astype(np.uint8)
            dup.add(m)
    # повтор прямо перед склейкой/рывком внутри куска (смешать не с чем) → 4 своих кадра растягиваем на 5 мест
    for i in range(4, len(d) - 1):
        m = i + 1
        if d[i] < 0.35 and d[i + 1] >= 30 and d[i - 1] > 0.6 and m not in dup:
            u = [out[q].astype(np.float32) for q in range(m - 4, m)]
            for s in range(1, 5):
                x = s * 0.75
                lo = min(int(x), 2)
                w = x - lo
                out[m - 4 + s] = (u[lo] * (1 - w) + u[lo + 1] * w + 0.5).astype(np.uint8)
    return out


_M709: dict[str, bool] = {}
_SWS_OFF = torch.tensor([2.29, 1.71, 2.00], device=DEV).view(3, 1, 1) / 255


def m709(ep: str) -> bool:
    """исходник помечен BT.709 → swscale (прежний путь rgb24) переводил по 709, иначе по 601 (сверено 24.12)."""
    if ep not in _M709:
        cs = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space",
                             "-of", "csv=p=0", str(S.SRC / f"{S.EP[ep]}.mp4")], capture_output=True, text=True).stdout
        _M709[ep] = cs.strip().startswith("bt709")
    return _M709[ep]


def nv12_rgb(u8: np.ndarray, is709: bool = False) -> torch.Tensor:
    """nv12 (H·3/2 × W) → RGB 3×H×W half [0,1] на видеокарте; limited, матрица как у swscale в прежнем пути."""
    kr, kb = (0.2126, 0.0722) if is709 else (0.299, 0.114)
    t = torch.from_numpy(u8).to(DEV)
    y = (t[:H].float() - 16) / 219
    uv = t[H:].view(H // 2, W // 2, 2).permute(2, 0, 1).float()[None]
    uv = F.interpolate(uv, size=(H, W), mode="bilinear", align_corners=False)[0]
    u, v = (uv[0] - 128) / 224, (uv[1] - 128) / 224
    r = y + 2 * (1 - kr) * v
    b = y + 2 * (1 - kb) * u
    g = (y - kr * r - kb * b) / (1 - kr - kb)
    # swscale (прежний путь) на 2 уровня темнее по всем яркостям: после этой поправки расхождение ~0,5 уровня (24.12)
    return (torch.stack([r, g, b]) - _SWS_OFF).clamp_(0, 1).half()


def rgb_yuv420(fr: torch.Tensor) -> np.ndarray:
    """RGB 3×H×W [0,1] → yuv420p (байты) на видеокарте; BT.601 limited, как swscale rgb24→yuv420p (сверено: Y ±0)."""
    x = (fr.float().clamp(0, 1) * 255).round() / 255
    y = 0.299 * x[0] + 0.587 * x[1] + 0.114 * x[2]
    u = (x[2] - y) / 1.772
    v = (x[0] - y) / 1.402
    Y = (16 + 219 * y).round()
    uv = F.avg_pool2d(torch.stack([u, v])[None], 2)[0]
    U, V = (128 + 224 * uv).round().clamp_(0, 255)
    return torch.cat([Y.flatten(), U.flatten(), V.flatten()]).byte()


class _NV12:
    """кадр nv12 в видеопамяти для NVENC: плоскости Y и UV по адресу тензора, без копии (как wrap_fast)."""

    class _CAI:
        def __init__(self, shape, strides, ptr):
            self.__cuda_array_interface__ = {"shape": shape, "strides": strides, "data": (int(ptr), False),
                                             "typestr": "|u1", "version": 3}

    def __init__(self, t: torch.Tensor):
        p = t.data_ptr()
        self.t = t
        self.pl = [self._CAI((H, W, 1), (W, 1, 1), p), self._CAI((H // 2, W // 2, 2), (W, 2, 1), p + W * H)]

    def cuda(self):
        return self.pl


def _wbs(f, bs) -> int:
    if not bs:
        return 0
    if isinstance(bs, (list, tuple)):
        for p in bs:
            f.write(bytes(p["data"]) if isinstance(p, dict) else bytearray(p))
        return len(bs)
    f.write(bytearray(bs))
    return 1


def rgb_nv12(fr: torch.Tensor, out: torch.Tensor) -> None:
    """RGB 3×H×W [0,1] → nv12 (H·3/2 × W) в out на видеокарте; те же числа, что rgb_yuv420 (BT.601 limited)."""
    x = (fr.float().clamp(0, 1) * 255).round() / 255
    y = 0.299 * x[0] + 0.587 * x[1] + 0.114 * x[2]
    uv = F.avg_pool2d(torch.stack([(x[2] - y) / 1.772, (x[0] - y) / 1.402])[None], 2)[0]
    out[:H] = (16 + 219 * y).round()
    out[H:] = (128 + 224 * uv).round().clamp_(0, 255).permute(1, 2, 0).reshape(H // 2, W)


class NvEnc:
    """NVENC (PyNvVideoCodec) прямо из видеопамяти → .h264 (Annex B): без трубы 3 МБ/кадр и ffmpeg (24.12).
    Кодировщик читает буфер асинхронно и отдаёт пакет на ~3 кадра позже → кольцо из K буферов; буфер переписываем,
    только когда пакет его прошлого кадра уже вышел (иначе — ошибка, ролик пересоберётся; урок wrap_fast 16:30)."""
    K = 8

    def __init__(self, out: Path):
        import PyNvVideoCodec as nvc
        self.f = open(out, "wb")
        self.es = torch.cuda.Stream()
        kw = dict(codec="h264", preset="P5", tuning_info="high_quality", rc="vbr", fps=FPS, gop=250, bf=0,
                  cudastream=self.es.cuda_stream, cq=20, maxbitrate=12_000_000, vbvbufsize=24_000_000)
        self.enc = nvc.CreateEncoder(W, H, "NV12", False, **kw)
        self.bufs = [torch.empty((H * 3 // 2, W), dtype=torch.uint8, device=DEV) for _ in range(self.K)]
        self.nv = [_NV12(x) for x in self.bufs]
        self.evs: list = [None] * self.K
        self.n_in = self.n_out = 0

    def put(self, fr: torch.Tensor) -> None:
        i, s = self.n_in, self.n_in % self.K
        if i >= self.K and self.n_out < i - self.K + 1:
            raise RuntimeError(f"NVENC отстаёт: кадр {i}, пакетов {self.n_out}")
        if self.evs[s] is not None:
            torch.cuda.current_stream().wait_event(self.evs[s])
        rgb_nv12(fr, self.bufs[s])
        torch.cuda.current_stream().synchronize()
        self.n_out += _wbs(self.f, self.enc.Encode(self.nv[s]))
        ev = torch.cuda.Event()
        ev.record(self.es)
        self.evs[s] = ev
        self.n_in += 1

    def close(self) -> None:
        self.n_out += _wbs(self.f, self.enc.EndEncode())
        self.f.close()
        self.es.synchronize()
        if self.n_out != self.n_in:
            raise RuntimeError(f"NVENC: кадров {self.n_in}, пакетов {self.n_out}")


AUDQ = WORK / "audq"


def _laptop_alive() -> bool:
    if os.environ.get("AUD_OFFLOAD", "1") != "1":
        return False
    now = __import__("time").time()
    for f in AUDQ.glob("worker_*.alive"):                   # по времени файла: часы ноутбука отстают (~1 мин)
        try:
            if now - f.stat().st_mtime < 20:
                return True
        except OSError:
            pass
    return False


def aud_run(args: list[str], check: bool = True):
    """звук ролика (S.build_audio): дорожки _vo/_mu в 2581 не нужны — убраны; ноутбук на связи → задание ему
    (aud_2581_worker.py), не взял за 20 с / ошибка / не успел за 240 с → собираем сами (24.12)."""
    import time
    args = list(args)
    fcf = Path(args[args.index("-filter_complex_script") + 1])
    fcf.write_text(fcf.read_text(encoding="utf-8").replace("[vo]asplit=2[vo][vod];[mu]asplit=2[mu][mud];", ""),
                   encoding="utf-8")
    oi = args.index("[out]")
    dest = Path(args[oi + 3])
    args = args[:oi - 1] + ["-map", "[out]", "-ar", "48000", str(dest)]
    if not _laptop_alive():
        return subprocess.run(args, check=check)
    AUDQ.mkdir(parents=True, exist_ok=True)
    stem = dest.stem
    job, take, ok, err = (AUDQ / f"{stem}{s}" for s in (".job", ".take", ".ok", ".err"))
    lap = dest.with_name(dest.stem + "_lap.wav")
    for f in (take, ok, err, lap):
        f.unlink(missing_ok=True)
    tj = AUDQ / f"{stem}.tmp"
    tj.write_text(json.dumps(dict(args=args[:-1] + [str(lap)]), ensure_ascii=False), encoding="utf-8")
    tj.replace(job)
    t0, got = time.time(), False
    try:
        while True:
            if ok.exists() and lap.exists():
                lap.replace(dest)
                got = True
                break
            if err.exists() or time.time() - t0 > 240:
                break
            if time.time() - t0 > 20 and not take.exists():
                try:
                    os.close(os.open(take, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                    break                                     # ноутбук не взял — сами
                except OSError:
                    pass
            time.sleep(0.5)
    finally:
        job.unlink(missing_ok=True)
    if not got:
        subprocess.run(args, check=check)
    for f in (take, ok, err, lap):
        f.unlink(missing_ok=True)


def render(key: str, v: dict, dest: Path):
    spec = dict(S.V[key])
    if v.get("long"):
        spec = long_spec(spec, v)
    spec["seed"] = spec["seed"] + 1000 * v["var"]
    if spec.get("c2"):
        spec["c2"] = v.get("slime") or spec["c2"]
    P = S.params(spec)
    for i in spec.get("mid", ()):                             # кусок продолжает тот же план → зум без рывка
        z1, c1 = P["zs"][i - 1][1], P["zs"][i - 1][3]
        P["zs"][i] = (z1, z1, c1, c1)
    c2 = spec.get("c2")
    pcs = []
    for pc in spec["pieces"]:
        ep, a, b = pc[:3]
        a_f, b_f = (round(a * FPS), round(b * FPS)) if len(pc) > 4 and pc[4] == "nosnap" else S.snap(ep, a, b)
        if (a_f, b_f) != (round(a * FPS), round(b * FPS)):
            print(f"  {key}: {ep} {a:.2f}–{b:.2f} → {a_f / FPS:.2f}–{b_f / FPS:.2f} (склейки исходника)", flush=True)
        b_f = S.trim_dup_end(ep, a_f, b_f)
        pcs.append((ep, a_f, b_f, pc[3] if len(pc) > 3 else 0.0))
    # раскладка по времени: куски + вставки переходов
    starts, t = [], 0
    for i, (ep, a_f, b_f, _) in enumerate(pcs):
        tr = spec["tr"][i]
        t += S.GAP.get(tr[0], 0) if tr else 0
        starts.append(t)
        t += b_f - a_f
    fz = spec.get("freeze")
    n_fz = FPS if fz else 0                                   # стоп-кадр на пике 1 с (концепция «обрыв»)
    n_pieces = t
    n_main = t + n_fz
    dur = n_main / FPS
    total = dur + END_D
    assert (59.5 <= total <= 91.0) if v.get("long") else total <= 33.0, (key, total)
    n_out = int(round(total * FPS))
    dest.parent.mkdir(parents=True, exist_ok=True)
    aud = dest.parent / f"_a_{dest.stem}.wav"
    vtmp = dest.parent / f"_v_{dest.stem}.mp4"
    events = [(0.0, SFX / "boom" / "impact03_294435.mp3", 0.45)]
    for i, tr in enumerate(spec["tr"]):
        if not tr:
            continue
        seam = starts[i] / FPS
        if tr[0] == "rewind":
            ep, a_f, b_f, _ = pcs[i - 1]
            g = S.GAP["rewind"] / FPS
            events += [(seam - g, "rewind", (ep, max(a_f / FPS, b_f / FPS - g * 7), min((b_f - a_f) / FPS, g * 7))),
                       (seam - g - 0.1, SFX / "whoosh" / "epic_478371.mp3", 0.4)]
        elif tr[0] == "whip":
            events.append((seam - 0.25, SFX / "whoosh" / "swing_487667.mp3", 0.28))
        elif tr[0] == "dip":
            events += [(seam - 0.45, SFX / "whoosh" / "cinematic_376875.mp3", 0.18),
                       (seam - 0.05, SFX / "boom" / "sub1_302682.mp3", 0.25)]
        elif tr[0] == "flash":
            events += [(seam - 0.9, SFX / "riser" / "sharp_327342.mp3", 0.3), (seam - 0.02, SFX / "boom" / "impact05_352465.mp3", 0.4)]
    if fz:
        events.append((n_pieces / FPS - 0.02, SFX / "boom" / "impact05_352465.mp3", 0.4))
    events.append((dur - 0.15, SFX / "whoosh" / "cinematic_376875.mp3", 0.35))
    _tl = E.timeline(v)
    events += [(dur + t / FPS, SFX / "pop" / ("pop_402324.mp3" if n == "tap2" else "pop_402323.mp3"), 0.2)
               for n, t in _tl.items() if n in ("chip", "tap", "tap2") and t >= 0]
    FI = {None: 0.05, "whip": 0.03, "rewind": 0.05, "dip": 0.4, "flash": 0.02}           # вход новой музыки
    FO = {"whip": 0.06, "rewind": S.GAP["rewind"] / FPS + 0.1, "dip": 0.5, "flash": 0.05}   # уход старой к стыку
    cues = []
    for c, (pi, mf, off, gdb) in enumerate(spec["music"]):
        t_s = starts[pi] / FPS if pi else 0.0
        nxt = spec["music"][c + 1][0] if c + 1 < len(spec["music"]) else None
        t_e = starts[nxt] / FPS if nxt is not None else total
        tr_in = spec["tr"][pi][0] if spec["tr"][pi] else None
        fo = FO[spec["tr"][nxt][0]] if nxt is not None else 0.8
        cues.append((t_s, t_e, mf, off, gdb, FI[tr_in], fo))
    import threading
    aud_err = []

    def _aud():
        try:
            S.build_audio(spec, [(ep, a_f, b_f, tail, starts[i] / FPS) for i, (ep, a_f, b_f, tail) in enumerate(pcs)],
                        events, dur, aud, cues, runner=aud_run)
        except Exception as e:  # noqa: BLE001
            aud_err.append(e)
    th_aud = threading.Thread(target=_aud, daemon=True)
    th_aud.start()                                            # звук собирается параллельно с кадрами (×100, 16.12)
    # слои текста
    sf, spx, sy = spec["sub"]
    fsub = ImageFont.truetype(str(X.FN[sf]), spx)
    lays = []
    for i, (ep, a_f, b_f, tail) in enumerate(pcs):
        a, b, t0 = a_f / FPS, b_f / FPS + tail, starts[i] / FPS
        for x0, x1, s in SF.final_lines(ep, S.SUBS[ep], S.clean):
            ws = s.split()
            nch = max(1, math.ceil(len(" ".join(ws)) / 44))              # длинная реплика → куски (фразы уже по словам)
            cuts = split_points(ws, nch)
            for q in range(nch):
                part = ws[cuts[q]:cuts[q + 1]]
                if not part:
                    continue
                y0 = x0 + (x1 - x0) * q / nch
                y1 = x0 + (x1 - x0) * (q + 1) / nch
                o0, o1 = max(y0, a), min(y1, b)
                clipped = y0 < a - 0.02 or y1 > b + 0.02          # обрезана краем куска: мелькание < 0,8 с не показываем
                if o1 - o0 >= (0.8 if clipped else 0.3):
                    lays.append(B.Layer(X.T(B.balance(" ".join(part), fsub, 740), X.FN[sf], spx), sy,
                                        t0 + o0 - a, t0 + o1 - a, fade=0.06))
    hf = X.FN[spec["font"]]
    hy = 276 if c2 else 360
    if spec.get("hook"):
        L = list(spec["hook"])
        L[0] = L[0][:1].upper() + L[0][1:]                  # хук с заглавной (в 2365 были «she heard…»)
        if L == ["Eating could kill her", "her husband didn't care"]:
            L = ["Eating could kill her.", "Her husband didn't care."]
        lays.append(B.Layer(X.T(L, hf, X.fit(L, hf, 50 if c2 else 70)), hy, 0.0, min(3.0, starts[1] / FPS), fade=0.15))
    for i, tr in enumerate(spec["tr"]):
        if tr and tr[1]:
            s, tf = tr[1], X.FN["serif"]
            lays.append(B.Layer(X.T([s], tf, X.fit([s], tf, 60 if c2 else 84)), hy, starts[i] / FPS - 0.05,
                                min(starts[i] / FPS + 2.3, dur), fade=0.2))
    if spec.get("comment"):                                   # карточка «Reply to …'s comment» сверху (концепция c08)
        from core.comment_sticker import render_reply_sticker
        cm = spec["comment"]
        im = render_reply_sticker(cm["nick"], cm["text"], body_px=46 if not c2 else 40, column_px=600 if not c2 else 560)
        lays.append(B.Layer(im, max((hy + 40) if not c2 else hy, 222 + im.height // 2), 0.15, min(float(cm.get("until", 3.0)), starts[1] / FPS if len(starts) > 1 else dur),
                            fade=0.15))
    if fz:
        L = [fz.get("text") or "What happens next?"]
        lays.append(B.Layer(X.T(L, hf, X.fit(L, hf, 84 if c2 else 100)), 600 if c2 else 960, n_pieces / FPS, dur, fade=0.08))
    end_layers(lays, spec, v, hf, dur, total)
    slime = None
    if c2:
        slime = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-stream_loop", "-1", "-i", str(S.SLIME / f"{c2}.mp4"),
                                  "-vf", f"fps={FPS},scale={W}:-2,crop={W}:{H - X.TOP}:0:(ih-{H - X.TOP})/2",
                                  "-frames:v", str(n_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    use_nvc = os.environ.get("ENC_2581", "nvc") == "nvc"
    if use_nvc:                                               # NVENC прямо из видеопамяти, без трубы (24.12)
        vtmp = vtmp.with_suffix(".h264")
        enc = NvEnc(vtmp)
    else:
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}",
                                "-r", str(FPS), "-i", "-", "-map", "0:v",
                                "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "12M",
                                "-bufsize", "24M", "-pix_fmt", "yuv420p", "-an",
                                "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact",
                                "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=",
                                "-t", f"{n_out / FPS:.4f}", str(vtmp)],
                               stdin=subprocess.PIPE)
    refs, plan, k = [], [], 0
    ybuf = torch.empty(W * H * 3 // 2, dtype=torch.uint8).pin_memory()   # один закреплённый буфер на ролик (24.12)
    ybuf_np = ybuf.numpy()
    sbuf = torch.empty((H - X.TOP) * W * 3, dtype=torch.uint8).pin_memory() if c2 else None
    WHITE = torch.ones(3, 1, 1, device=DEV, dtype=torch.float16)

    shown = [None]

    def emit(fr, j, zz, raw=False):
        nonlocal k
        if c2 and not raw:
            _read_full(slime.stdout, sbuf.numpy())
            bot = sbuf.to(DEV).view(H - X.TOP, W, 3).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([fr[:, X.Y0:X.Y0 + X.TOP, :], bot], 1)
        t = k / FPS
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        shown[0] = fr
        plan.append((j, rows, zz))
        if use_nvc:
            enc.put(fr)
        else:
            ybuf.copy_(rgb_yuv420(fr))
            enc.stdin.write(ybuf_np)
        k += 1
        if k % 150 == 0:
            X.progress(f"2581 сборка {dest.name}", k, n_out)

    last = None
    from concurrent.futures import ThreadPoolExecutor
    pre = ThreadPoolExecutor(1)                               # следующий кусок распаковывается, пока собирается этот (24.12)
    fut = pre.submit(piece_frames_nv12, pcs[0][0], pcs[0][1], pcs[0][2] - pcs[0][1])
    for si, (ep, a_f, b_f, _) in enumerate(pcs):
        n = b_f - a_f
        frs = fut.result()
        if si + 1 < len(pcs):
            fut = pre.submit(piece_frames_nv12, pcs[si + 1][0], pcs[si + 1][1], pcs[si + 1][2] - pcs[si + 1][1])
        assert len(frs) == n, (ep, a_f, len(frs), n)
        is709 = m709(ep)
        tr_in = spec["tr"][si]
        tr_out = spec["tr"][si + 1] if si + 1 < len(pcs) else None
        z0, z1, c0, c1 = P["zs"][si]
        if tr_in and tr_in[0] in S.GAP:                       # вставка перед куском
            g = S.GAP[tr_in[0]]
            if tr_in[0] == "rewind":                          # перемотка прошлого куска назад (каждый 7-й кадр), к белому
                for q in range(g):
                    fr = rw[min(len(rw) - 1, q)]
                    w8 = max(0.0, (q - (g - 5)) / 4)
                    emit(fr * (1 - w8) + WHITE * w8, -1, None)
            else:                                             # тёмная пауза: последний кадр гаснет
                for q in range(g):
                    emit(S.floor_dark(S.zoomed(last, (1.0, 0.0, 0.0), 1 + 0.025 * (q + 1)) * (0.92 - 0.06 * q)), -1, None)
        for m, u8 in enumerate(frs):
            x = nv12_rgb(u8, is709)
            refs.append(F.interpolate(x[None].float().mean(1, keepdim=True), size=(192, 108), mode="area")[0, 0] * 255)
            fr = X.grade_t(x, P["grade"])
            pp = m / max(1, n - 1)
            zz = (z0 + (z1 - z0) * pp, c0[0] + (c1[0] - c0[0]) * pp, c0[1] + (c1[1] - c0[1]) * pp)
            j, eff = len(refs) - 1, False
            ni, no = S.TR_IN.get(tr_in[0], 0) if tr_in else 0, S.TR_OUT.get(tr_out[0], 0) if tr_out else 0
            if tr_in and m < ni:                              # вход
                p = 1 - m / ni
                eff = True
                if tr_in[0] == "whip":
                    fr = S.zoomed(fr, zz, 1 + 0.25 * p, blur=True)
                elif tr_in[0] in ("rewind", "flash"):
                    fr = S.zoomed(fr, zz)
                    fr = fr * (1 - p) + (WHITE if tr_in[0] == "rewind" else torch.tensor([0.85, 1.0, 0.85], device=DEV,
                                                                                       dtype=fr.dtype).view(3, 1, 1)) * p
                else:                                         # dip: из темноты
                    fr = S.floor_dark(S.zoomed(fr, zz) * (0.2 + 0.8 * (1 - p)))
            elif tr_out and m >= n - no:                      # выход
                p = (m - (n - no) + 1) / no
                eff = True
                if tr_out[0] == "whip":
                    fr = S.zoomed(fr, zz, 1 + 0.25 * p, blur=True)
                elif tr_out[0] == "flash":
                    fr = S.zoomed(fr, zz)
                    fr = fr * (1 - p) + torch.tensor([0.85, 1.0, 0.85], device=DEV, dtype=fr.dtype).view(3, 1, 1) * p
                else:                                         # dip: в темноту
                    fr = S.floor_dark(S.zoomed(fr, zz) * (1 - 0.78 * p))
            else:
                fr = S.zoomed(fr, zz)
            last = fr.clone()
            emit(fr, -1 if eff else j, None if eff else zz)
        if si + 1 < len(pcs) and spec["tr"][si + 1] and spec["tr"][si + 1][0] == "rewind":
            idx = list(range(n - 8, -1, -7))[:S.GAP["rewind"]]  # кадры перемотки этого куска (с тем же цветом/зумом)
            rw = []
            for q in idx:
                x = nv12_rgb(frs[q].copy(), is709)
                pp = q / max(1, n - 1)
                zz = (z0 + (z1 - z0) * pp, c0[0] + (c1[0] - c0[0]) * pp, c0[1] + (c1[1] - c0[1]) * pp)
                rw.append(S.zoomed(X.grade_t(x, P["grade"]), zz))
        _give_back(frs)
        del frs
    if fz:                                                    # стоп-кадр: последний кадр, медленный наезд
        base = last.clone()
        for q in range(n_fz):
            last = S.zoomed(base, (1.0, 0.0, 0.0), 1 + 0.045 * (q + 1) / n_fz)
            emit(last, -1, None)
    pre.shutdown()
    assert k == n_main, (k, n_main)
    end = E.Ending(SITE, shown[0].clone(), v, {})             # концовка: сайт nextale.com/watch в телефоне
    q = 0
    while k < n_out:
        emit(end.frame_at(q), -1, None, raw=True)
        q += 1
    del end
    if use_nvc:
        enc.close()
    else:
        enc.stdin.close()
        enc.wait()
    if slime:
        slime.kill()
    th_aud.join()
    if aud_err:
        raise aud_err[0]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *(["-r", str(FPS)] if use_nvc else []), "-i", str(vtmp), "-i", str(aud),
                    "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                    "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0",
                    "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)], check=True)
    vtmp.unlink(missing_ok=True)
    aud.unlink(missing_ok=True)
    ref = torch.stack(refs)
    del refs
    # кусками по 256 кадров: целиком [N,3,192,108] float у длинного ролика — всплеск ~2 ГБ видеопамяти (24.12)
    grey = torch.cat([X.grade_t(ref[i:i + 256, None].expand(-1, 3, -1, -1) / 255.0, P["grade"]).mean(1) * 255
                      for i in range(0, len(ref), 256)])
    del ref
    rs = np.cumsum([0] + [b_f - a_f for _, a_f, b_f, _ in pcs])
    return dest, plan, grey, bool(c2), rs




_DUR: dict = {}
LONG_EVERY = 10          # клиент 24.12: «длительность у пары роликов нужно 1–1,5 минуты» → каждый 10-й ролик 60–90 с
CONT_MAX = 6.5           # кусок продолжения ≤ 6,5 с (кадры куска целиком в памяти)


def ep_dur(ep: str) -> float:
    if ep not in _DUR:
        _DUR[ep] = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                         str(S.SRC / f"{S.EP[ep]}.mp4")], capture_output=True, text=True).stdout)
    return _DUR[ep]


def short_main(spec: dict) -> float:
    g = sum(S.GAP.get(tr[0], 0) for tr in spec["tr"] if tr) / FPS
    return sum(p[2] - p[1] for p in spec["pieces"]) + g + (1.0 if spec.get("freeze") else 0.0)


def cont_avail(spec: dict) -> list[tuple[str, float, float]]:
    """Нетронутые отрезки той же серии после последнего куска: история идёт дальше, без повторов показанного."""
    ep, a, b = spec["pieces"][-1][:3]
    end = ep_dur(ep) - 1.5                                    # хвост эпизода (заставка/титры) не берём
    used = sorted((p[1], p[2]) for p in spec["pieces"] if p[0] == ep)
    segs, t = [], b
    for u0, u1 in used:
        if u1 <= t + 0.01:
            continue
        if u0 > t + 0.5:
            segs.append((ep, t, min(u0, end)))
        t = max(t, u1)
    if end - t > 0.5:
        segs.append((ep, t, end))
    return [x for x in segs if x[2] - x[1] >= 1.0]


def long_ok(key: str) -> bool:
    sp = S.V[key]
    return short_main(sp) + sum(x[2] - x[1] for x in cont_avail(sp)) + END_D >= 66


def _sub_spans(ep: str) -> list[tuple[float, float]]:
    return [(a, b) for a, b, _ in SF.final_lines(ep, S.SUBS[ep], S.clean)]


def cont_pieces(spec: dict, want: float) -> list[tuple[str, int, int, bool]]:
    """Продолжение длиной ≈ want с: отрезки → куски по склейкам исходника (≤ CONT_MAX); длинный план делится на равные
    части (mid — та же картинка, зум без рывка). Конец — на склейке исходника, лучше между репликами."""
    avail = cont_avail(spec)
    want = min(want, sum(x[2] - x[1] for x in avail) - 0.2)
    out, got = [], 0.0
    for ep, a, b in avail:
        if got >= want - 0.5:
            break
        a_f, b_f = round(a * FPS), round(b * FPS)
        allc = S.src_cuts(ep)
        if got + (b - a) >= want - 0.5:                      # последний отрезок: конец на склейке
            tgt = a_f + round((want - got) * FPS)
            lines = SF.final_lines(ep, S.SUBS[ep], S.clean)
            free = lambda c: not any(x0 < c / FPS - 0.05 and x1 > c / FPS + 0.05 for x0, x1, _ in lines)  # noqa: E731

            def said(c):                                      # последняя реплика до склейки закончила фразу
                prev = [x for x in lines if x[1] <= c / FPS + 0.05 and x[1] > c / FPS - 3]
                return not prev or bool(re.search(r"[.?!…][\"')]*$", prev[-1][2]))
            win = [c for c in allc if a_f + 2 * FPS < c <= b_f and tgt - 4 * FPS <= c <= tgt + 3 * FPS]
            cand = [c for c in win if free(c) and said(c)] or [c for c in win if free(c)] \
                or [c for c in allc if a_f + 2 * FPS < c <= b_f and tgt - 3 * FPS <= c <= tgt + 2 * FPS]
            b_f = min(cand, key=lambda c: abs(c - tgt)) if cand else min(b_f, tgt)
        cl = [a_f]
        for c in allc:                                        # склейки ближе 0,4 с к краю/соседу — не границы
            if a_f < c < b_f and c - cl[-1] >= 12 and b_f - c >= 12:
                cl.append(c)
        cl.append(b_f)
        cur = cl[0]
        for i in range(1, len(cl)):
            if cl[i] - cur <= CONT_MAX * FPS:
                continue
            if cl[i - 1] > cur:                               # куски до прошлой склейки
                out.append((ep, cur, cl[i - 1], False))
                cur = cl[i - 1]
            if cl[i] - cur > CONT_MAX * FPS:                  # один длинный план → равные части
                k = math.ceil((cl[i] - cur) / (CONT_MAX * FPS))
                step = (cl[i] - cur) // k
                for q in range(k - 1):
                    out.append((ep, cur, cur + step, q > 0))
                    cur += step
                out.append((ep, cur, cl[i], True))
                cur = cl[i]
        if cl[-1] > cur:
            out.append((ep, cur, cl[-1], False))
        got += (b_f - a_f) / FPS
    return out


def long_spec(spec: dict, v: dict) -> dict:
    sp = dict(spec)
    want = v["long"] - END_D - short_main(spec)
    cps = cont_pieces(spec, want)
    n0 = len(spec["pieces"])
    sp["pieces"] = list(spec["pieces"]) + [(ep, a_f / FPS, b_f / FPS, 0.0, "nosnap") for ep, a_f, b_f, _ in cps]
    sp["tr"] = list(spec["tr"]) + [None] * len(cps)
    sp["mid"] = [n0 + j for j, c in enumerate(cps) if c[3]]
    return sp


def check_fast(dest: Path, ref: torch.Tensor, plan, c2: bool, rs, chunk: int = 128) -> list[str]:
    """То же, что S.check_out (каждый кадр ближе всего к своему кадру исходника ±3 того же куска, вне текста + bad_frames),
    но пачками по chunk кадров на видеокарте: по одному кадру было ~90 мс/кадр (½ времени ролика, 24.12)."""
    from core import gpu_ffmpeg as G
    sw, sh, f = 108, 192, 10
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", f"scale={sw}:{sh}:flags=area",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    out = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, sh, sw).copy()).to(DEV).float()
    errs = [] if len(out) == len(plan) else [f"кадров {len(out)} / план {len(plan)}"]
    rs_ = np.asarray(rs)
    items = []
    for k, (j, rows, zz) in enumerate(plan[:len(out)]):
        if j < 0:
            continue
        m = np.ones(sh, np.float32)
        for a, b in rows:
            m[max(0, a // f - 1):b // f + 1] = 0
        if c2:
            m[X.TOP // f - 1:] = 0
        if m.sum() * sw < 400:
            continue
        si = int(np.searchsorted(rs_, j, side="right") - 1)
        items.append((k, j, zz, m, max(int(rs_[si]), j - 3), min(int(rs_[si + 1]), j + 4)))
    ys = (torch.arange(sh, device=DEV, dtype=torch.float32) + 0.5) / sh * 2 - 1
    xs = (torch.arange(sw, device=DEV, dtype=torch.float32) + 0.5) / sw * 2 - 1
    for c0 in range(0, len(items), chunk):
        it = items[c0:c0 + chunk]
        n = len(it)
        z = torch.tensor([float(x[2][0]) for x in it], device=DEV, dtype=torch.float32)
        cx = torch.tensor([float(x[2][1]) for x in it], device=DEV, dtype=torch.float32)
        cy = torch.tensor([float(x[2][2]) for x in it], device=DEV, dtype=torch.float32)
        gx = (xs[None] / z[:, None] + cx[:, None])[:, None, :].expand(n, sh, sw)
        gy = (ys[None] / z[:, None] + cy[:, None])[:, :, None].expand(n, sh, sw)
        g = torch.stack([gx, gy], -1)
        m = torch.from_numpy(np.stack([x[3] for x in it]).astype(np.float32)).to(DEV)[:, :, None]
        ms = m.sum((1, 2)) * sw
        o = out[[x[0] for x in it]]
        js = torch.tensor([x[1] for x in it], device=DEV)
        lo = torch.tensor([x[4] for x in it], device=DEV)
        hi = torch.tensor([x[5] for x in it], device=DEV)
        D = []
        for off in range(-3, 4):
            idx = js + off
            ok = (idx >= lo) & (idx < hi)
            e = F.grid_sample(ref[idx.clamp(0, len(ref) - 1)].float()[:, None], g, mode="bilinear", padding_mode="border",
                              align_corners=False)[:, 0]
            if c2:
                e = torch.cat([e[:, X.Y0 // f:(X.Y0 + X.TOP) // f], torch.zeros(n, sh - X.TOP // f, sw, device=DEV)], 1)
            d = ((o - e).abs() * m).sum((1, 2)) / ms
            D.append(torch.where(ok, d, torch.full_like(d, float("inf"))))
        D = torch.stack(D, 1)
        own, best = D[:, 3], D.min(1)
        bad = (own > 14) | ((own > 3) & (own > 1.6 * best.values + 0.5))
        for q in torch.nonzero(bad).flatten().tolist():
            errs.append(f"кадр {it[q][0]}: свой {it[q][1]} {float(own[q]):.1f}, лучший {it[q][1] + int(best.indices[q]) - 3} "
                        f"{float(best.values[q]):.1f}")
    bf = G.bad_frames(dest)

    def _src_rep(k: int) -> bool:                             # повтор есть в самом исходнике (24→30 к/с) — не наш брак
        j = plan[k][0] if k < len(plan) else -1
        return 0 < j < len(ref) and float((ref[j] - ref[j - 1]).abs().mean()) < 0.6
    bf = [k for k in bf if not _src_rep(k)]
    return errs + ([f"bad_frames {bf[:10]}"] if bf else [])


def variants(n_per: int = 8) -> list[dict]:
    """Все варианты: сценарий × вариант; у каждого свой зум/цвет (seed), слайм, концовка (обложка, полка, постер,
    размер телефона, время, текст)."""
    out = []
    heroes = list(range(len(SITE.heroes)))
    for i, key in enumerate(KEYS):
        for var in range(n_per):
            rng = random.Random(2581_000 + i * 31 + var)
            sw = rng.choice([580, 596, 610, 624])
            ph = round(sw * E.CSS_H / E.CSS_W) + 2 * round(sw * 0.042) + 8
            out.append(dict(key=key, var=var, hero=rng.choice(heroes), section=rng.choice(SECTIONS), poster=rng.randint(0, 2),
                            sw=sw, py=H - ph - rng.randint(0, 24), clock=rng.choice(CLOCKS), text=rng.randint(0, 2),
                            slime=S.SLIMES[(i + var) % len(S.SLIMES)],
                            own=key.split("_")[0], chip_t=rng.randint(30, 36), pad=rng.randint(-40, 40),
                            mode=os.environ.get("MODE_2581", "find") if SITE.own_series[key.split("_")[0]].get("orig") else "direct"))   # direct: сразу страница; find: Originals → сериал
        assert key.split("_")[0] in SITE.own_series, key
    return out


def run(items: list[dict], out_dir: Path, names: list[str]) -> int:
    bad = 0
    out_dir.mkdir(parents=True, exist_ok=True)
    for v, name in zip(items, names):
        dest = out_dir / name
        if dest.exists():
            continue
        with torch.no_grad():
            p, plan, ref, c2, rs = render(v["key"], v, dest)
            errs = check_fast(p, ref, plan, c2, rs)
        torch.cuda.empty_cache()
        if errs:
            bad += 1
            p.rename(p.with_suffix(".bad.mp4"))
        print("ok" if not errs else "БРАК", name, v["key"], f"{len(plan) / FPS:.1f}s", errs[:6], flush=True)
    return bad


def batch_list() -> list[dict]:
    """500 TT (варианты 0–3) + 500 YT (4–7): сценарии по кругу, чтобы каждый был ~4 раза на площадку."""
    allv = variants()
    out = []
    lk = long_keys()
    for pi, (plat, vars_) in enumerate((("TT", (0, 1, 2, 3)), ("YT", (4, 5, 6, 7)))):
        pick = [v for var in vars_ for v in allv if v["var"] == var][:500]
        for n, v in enumerate(pick, 1):
            if n % LONG_EVERY == 0:                           # длинный 60–90 с: сценарий, у которого серия идёт дальше
                j = n // LONG_EVERY - 1 + pi * (len(lk) // 2)
                key, var = lk[j % len(lk)], vars_[(j // len(lk)) % len(vars_)]
                v = next(x for x in allv if x["key"] == key and x["var"] == var)
                v = dict(v, long=round(random.Random(f"2581L{plat}{n}").uniform(62, 85), 1))
            out.append(dict(v, plat=plat, n=n))
    return out


def long_keys() -> list[str]:
    """Сценарии с продолжением ≥ 66 с, по кругу по сериалам (чтобы длинные были про разные сериалы)."""
    by: dict = {}
    for k in KEYS:
        if long_ok(k):
            by.setdefault(k.split("_")[0], []).append(k)
    out, i = [], 0
    while any(by.values()):
        for s in sorted(by):
            if by[s]:
                out.append(by[s].pop(0))
    return out


def out_path(v: dict) -> Path:
    return ROOT / "output" / f"2581_nextale_{v['plat']}_500" / f"2581_nextale_{v['plat']}_{v['n']:04d}.mp4"


def batch(reverse: bool, only: str = "") -> int:
    import time
    from core.farm_node import Claims, Progress
    rr = batch_list()
    if only:
        rr = [v for v in rr if bool(v.get("long")) == (only == "long")]
    if reverse:
        rr = rr[::-1]
    cl = Claims(WORK / "claims")
    prog = Progress("build_2581_nextale.py")
    t0, made = time.time(), 0
    for v in rr:
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or cl.is_done(key) or not cl.take(key):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        ok = False
        # брак сверки → тот же сценарий с другим зумом/цветом; не прошёл трижды (пограничный порог на почти неподвижном
        # кадре — так же и в одобренном пути, 25.12) → другой одобренный сценарий той же серии
        ser = v["key"].split("_")[0]
        alts = [dict(v, var=v["var"] + a) for a in (0, 100, 200)]
        alts += [dict(v, key=k2) for k2 in KEYS if k2 != v["key"] and k2.split("_")[0] == ser
                 and (not v.get("long") or long_ok(k2))][:3]
        for vv in alts:
            tmp = dest.with_name(dest.stem + "_tmp.mp4")
            try:
                with torch.no_grad():
                    p_, plan, ref, c2, rs = render(vv["key"], vv, tmp)
                    errs = check_fast(p_, ref, plan, c2, rs)
                torch.cuda.empty_cache()
            except Exception as e:  # noqa: BLE001
                errs = [f"ошибка {str(e)[-160:]}"]
            for j in tmp.parent.glob(f"_a_{tmp.stem}*"):     # звук/фильтр/дорожки для замера — не в папку сдачи
                j.unlink(missing_ok=True)
            if not errs:
                tmp.replace(dest)
                ok = True
                break
            print("брак", key, v["key"], errs[:3], flush=True)
            tmp.unlink(missing_ok=True)
        if ok:
            for _ in range(5):
                try:
                    cl.done(key)
                    break
                except OSError:
                    time.sleep(3)
            made += 1
        else:
            cl.drop(key)
        if made and made % 10 == 0:
            print(f"  {made} готово здесь, {made / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("POST-2581 Nextale: сборка", len(list(cl.d.glob("*.done"))), len(rr))
    prog.close()
    print(f"эта копия собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--keys", nargs="*")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--only", choices=["short", "long"], default="")
    ap.add_argument("--long", type=float, default=0)
    a = ap.parse_args()
    if a.batch:
        return batch(a.reverse, a.only)
    if a.test:
        allv = {(v["key"], v["var"]): v for v in variants()}
        keys = a.keys or ["eof_c02", "glut_c03", "wof_c02", "gob_2", "sm_c03"]
        items = [dict(allv[(k, 0)], long=a.long) for k in keys]
        od = Path(os.environ.get("OUT_2581") or WORK / "test")
        return run(items, od, [f"2581_test_{i + 1}_{v['key']}.mp4" for i, v in enumerate(items)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
