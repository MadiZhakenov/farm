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


def render(key: str, v: dict, dest: Path):
    spec = dict(S.V[key])
    spec["seed"] = spec["seed"] + 1000 * v["var"]
    if spec.get("c2"):
        spec["c2"] = v.get("slime") or spec["c2"]
    P = S.params(spec)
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
    assert total <= 33.0, (key, total)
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
                        events, dur, aud, cues)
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
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-map", "0:v",
                            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-an",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact",
                            "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=",
                            "-t", f"{n_out / FPS:.4f}", str(vtmp)],
                           stdin=subprocess.PIPE)
    refs, plan, k = [], [], 0
    WHITE = torch.ones(3, 1, 1, device=DEV, dtype=torch.float16)

    shown = [None]

    def emit(fr, j, zz, raw=False):
        nonlocal k
        if c2 and not raw:
            bot = torch.from_numpy(np.frombuffer(slime.stdout.read(W * (H - X.TOP) * 3), np.uint8)
                                   .reshape(H - X.TOP, W, 3).copy()).to(DEV).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([fr[:, X.Y0:X.Y0 + X.TOP, :], bot], 1)
        t = k / FPS
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        shown[0] = fr
        plan.append((j, rows, zz))
        enc.stdin.write((fr * 255 + 0.5).clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy())
        k += 1
        if k % 150 == 0:
            X.progress(f"2581 сборка {dest.name}", k, n_out)

    last = None
    for si, (ep, a_f, b_f, _) in enumerate(pcs):
        n = b_f - a_f
        frs = S.piece_frames(ep, a_f, n)
        assert len(frs) == n, (ep, a_f, len(frs), n)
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
            x = torch.from_numpy(u8).to(DEV).permute(2, 0, 1).half() / 255.0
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
                x = torch.from_numpy(frs[q].copy()).to(DEV).permute(2, 0, 1).half() / 255.0
                pp = q / max(1, n - 1)
                zz = (z0 + (z1 - z0) * pp, c0[0] + (c1[0] - c0[0]) * pp, c0[1] + (c1[1] - c0[1]) * pp)
                rw.append(S.zoomed(X.grade_t(x, P["grade"]), zz))
        del frs
    if fz:                                                    # стоп-кадр: последний кадр, медленный наезд
        base = last.clone()
        for q in range(n_fz):
            last = S.zoomed(base, (1.0, 0.0, 0.0), 1 + 0.045 * (q + 1) / n_fz)
            emit(last, -1, None)
    assert k == n_main, (k, n_main)
    end = E.Ending(SITE, shown[0].clone(), v, {})             # концовка: сайт nextale.com/watch в телефоне
    q = 0
    while k < n_out:
        emit(end.frame_at(q), -1, None, raw=True)
        q += 1
    del end
    enc.stdin.close()
    enc.wait()
    if slime:
        slime.kill()
    th_aud.join()
    if aud_err:
        raise aud_err[0]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vtmp), "-i", str(aud), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                    "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0",
                    "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)], check=True)
    vtmp.unlink(missing_ok=True)
    aud.unlink(missing_ok=True)
    ref = torch.stack(refs)
    grey = X.grade_t(ref[:, None].expand(-1, 3, -1, -1) / 255.0, P["grade"]).mean(1) * 255
    rs = np.cumsum([0] + [b_f - a_f for _, a_f, b_f, _ in pcs])
    return dest, plan, grey, bool(c2), rs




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
                            mode=os.environ.get("MODE_2581", "direct")))   # direct: сразу страница; find: Originals → сериал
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
            errs = S.check_out(p, ref, plan, c2, rs)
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
    for plat, vars_ in (("TT", (0, 1, 2, 3)), ("YT", (4, 5, 6, 7))):
        pick = [v for var in vars_ for v in allv if v["var"] == var][:500]
        for n, v in enumerate(pick, 1):
            out.append(dict(v, plat=plat, n=n))
    return out


def out_path(v: dict) -> Path:
    return ROOT / "output" / f"2581_nextale_{v['plat']}_500" / f"2581_nextale_{v['plat']}_{v['n']:04d}.mp4"


def batch(reverse: bool) -> int:
    import time
    from core.farm_node import Claims, Progress
    rr = batch_list()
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
        for alt in (0, 100, 200):                       # брак сверки → тот же сценарий с другим зумом/цветом
            vv = dict(v, var=v["var"] + alt)
            tmp = dest.with_name(dest.stem + "_tmp.mp4")
            try:
                with torch.no_grad():
                    p_, plan, ref, c2, rs = render(vv["key"], vv, tmp)
                    errs = S.check_out(p_, ref, plan, c2, rs)
                torch.cuda.empty_cache()
            except Exception as e:  # noqa: BLE001
                errs = [f"ошибка {str(e)[-160:]}"]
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
    a = ap.parse_args()
    if a.batch:
        return batch(a.reverse)
    if a.test:
        allv = {(v["key"], v["var"]): v for v in variants()}
        keys = a.keys or ["eof_c02", "glut_c03", "wof_c02", "gob_2", "sm_c03"]
        items = [allv[(k, 0)] for k in keys]
        od = Path(os.environ.get("OUT_2581") or WORK / "test")
        return run(items, od, [f"2581_test_{i + 1}_{v['key']}.mp4" for i, v in enumerate(items)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
