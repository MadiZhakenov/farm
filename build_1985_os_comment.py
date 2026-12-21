#!/usr/bin/env python3
"""1985 OneState KR «подпись сверху — геймплей — комментарий снизу» (ТЗ 27.11): 250 TT + 250 YT, 1080×1920 30 к/с.

Повтор концепта 1806 → немного другой (правило юзера 27.11), формула та же (3 слоя: подпись / геймплей / скрин
комментария + промобаннер STATEDQVH):
  • подпись — в стиле 예능 자막 (ТЗ): крупный жирный шрифт, цветной с толстой контрастной обводкой и тенью,
    динамическое появление («выпрыгивает» за 4 кадра), а не ровный чёрный текст 1806;
  • тексты — новые из ТЗ 1985 (4 без озвучки, 8–10 с); варианты с озвучкой (6, 10–15 с) — после файлов ElevenLabs;
  • 60 FPS/Ultra из ТЗ → по правилу юзера 30 к/с 1080p.
Геймплей, моменты, проверки повторов кадров, карточка комментария, баннер — из build_1806_os_comment.

  python build_1985_os_comment.py --test
  python build_1985_os_comment.py --test-vo [--vo 1,5]      # с озвучкой: 1985_vo_t<N>.mp4
  python build_1985_os_comment.py --batch --tt 250 --yt 250 --jobs 4 [--vo-share 0.6]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1806_os_comment as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS = B.W, B.H, B.FPS
WORK = ROOT / "output" / "_work" / "1985"
OUT_TEST = ROOT / "output" / "_work" / "marathon_1128" / "tests" / "1985"
FOLDER = {"TT": "1985_onestate_STATEDQVH_TT_250", "YT": "1985_onestate_STATEDQVH_YT_250"}
B.WORK = WORK                                       # tmp-папки рендера — свои (моменты/сцены 1806 уже загружены)
# ТЗ дословно (варианты без озвучки 1–4); переносы по смыслу; концепт A — графика 1.3, остальные — моменты
PAIRS = [
    (["이게 진짜 폰으로 하는", "게임이라고?"], ["잠깐만 이거 모바일 맞음?", "그래픽 뭐야 ㄷㄷ"], "A"),
    (["처음엔 그냥", "게임 트레일러인 줄 알았음"], ["아니 실제 플레이 화면이라고?"], "A"),
    (["이 게임 대체", "뭐 하는 게임임?"], ["할 게 왜 이렇게 많음ㅋㅋ"], "mix"),
    (["별생각 없이 봤다가", "계속 보게 됨"], ["이런 게임은 친구들이랑 하면", "진짜 재밌겠다"], "chase"),
]
B.PAIRS = PAIRS
_ORIG_STATIC = B.static_png
# 예능 자막 палитры: (заливка, обводка, тень)
STYLES = [((255, 226, 64), (20, 20, 24), (255, 120, 40)), ((255, 255, 255), (30, 60, 200), (10, 20, 60)),
          ((255, 255, 255), (230, 40, 110), (60, 10, 30)), ((120, 255, 140), (15, 40, 20), (0, 0, 0))]
POP = [0.55, 0.85, 1.08, 1.0]


def caption_png(lines: list[str], style: int, px: int, sc: float, dest: Path, fitw: int | None = None) -> None:
    """Подпись 예능: жирный корейский, толстая обводка + сдвинутая цветная тень; масштаб sc — кадры «выпрыгивания»."""
    fill, stroke, shadow = STYLES[style]
    px0 = B.fit_px(lines, B.FB, px, fitw or (B.X1 - B.X0 - 60))
    f = B.font(B.FB, max(20, round(px0 * sc)))
    lh = int(f.size * 1.3)
    sw = max(4, f.size // 9)
    img = Image.new("RGBA", (W, B.BAND_Y), (0, 0, 0, 0))
    total = lh * len(lines)
    y0 = max(208, (B.BAND_Y - 20 - total) // 2 + 70)      # рамка 9:16: текст не выше y 200
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        x = (W - B.text_w(f, s)) // 2
        y = y0 + i * lh
        sd.text((x + 6, y + 7), s, font=f, fill=shadow + (255,), stroke_width=sw, stroke_fill=shadow + (255,))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(1)))
    for i, s in enumerate(lines):
        x = (W - B.text_w(f, s)) // 2
        d.text((x, y0 + i * lh), s, font=f, fill=fill + (255,), stroke_width=sw, stroke_fill=stroke + (255,))
    img.save(dest)


def static_png(v: dict, dest: Path) -> None:
    """Белый холст: подпись НЕ рисуем (она слоями с «выпрыгиванием»), только «→ $10,000 게임머니» (как 1806).
    Без подмены B.PAIRS: в потоках глобальная подмена путала комментарии между роликами."""
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    fm = B.font(B.FB, 36)
    pre, num, post = "→ ", "$10,000", " 게임머니"
    x = (W - B.text_w(fm, pre + num + post)) // 2
    d.text((x, B.MONEY_Y), pre, font=fm, fill=(20, 20, 24))
    x += B.text_w(fm, pre)
    d.text((x, B.MONEY_Y), num, font=fm, fill=(196, 140, 20))
    x += B.text_w(fm, num)
    d.text((x, B.MONEY_Y), post, font=fm, fill=(20, 20, 24))
    im.save(dest)


def render(v: dict, dest: Path) -> None:
    """Как 1806, но подпись — 4 слоя «выпрыгивания» поверх белого верха."""
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    orig_static = B.static_png
    B.static_png = static_png
    try:
        caps = []
        for j, sc in enumerate(POP):
            p = keep / f"cap{j}.png"
            caption_png(PAIRS[v["pair"]][0], v["style"], v["cap_px"], sc, p)
            caps.append(p)
        # собираем как 1806 во временный файл без подписи, потом накладываем подпись (быстро, NVENC)
        base = keep / f"{dest.stem}_base.mp4"        # своё имя: B.render кладёт tmp в папку по имени файла
        B.render(v, base)
    finally:
        B.static_png = orig_static
    ins = ["-i", str(base)] + sum((["-i", str(p)] for p in caps), [])
    fc, cur = [], "0:v"
    spans = [(0, 0), (1, 1), (2, 2), (3, B.NF)]
    for j, (a, b) in enumerate(spans):
        fc.append(f"[{1 + j}:v]format=rgba[c{j}];[{cur}][c{j}]overlay=0:0:enable='between(n,{a},{b})'[o{j}]")
        cur = f"o{j}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "0:a",
           "-frames:v", str(B.NF), *G.NVENC, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "160k",
           *G.CLEAN, str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    if G.bad_frames(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError("брак кадров")
    tmp.replace(dest)
    import shutil
    shutil.rmtree(keep, ignore_errors=True)


# ---------------- варианты с озвучкой (ElevenLabs Vita, downloads/marathon_vo/1985_01–06) ----------------
VO_DIR = ROOT / "downloads" / "marathon_vo"
VO_START, VO_TAIL = 0.25, 0.6
# ТЗ дословно (хук / коммент), переносы по смыслу; концепт геймплея
VO_PAIRS = [
    (["이게 모바일이라고", "진짜?"], ["이거 모바일이라고 말 안 해주면", "절대 모를 듯ㅋㅋ"], "A"),
    (["계획은 완벽했는데", "왜 이렇게 됐지?"], ["조용히 끝나는 법이 없네ㅋㅋ"], "chase"),
    (["친구들이랑 하면", "무조건 난리 나겠는데?"], ["친구들이랑 하면", "하루 종일 할 듯ㅋㅋ"], "chase"),
    (["저 사람들 다", "실제 유저임?"], ["NPC임?", "아니면 실제 유저들이 플레이하는 거임?"], "mix"),
    (["이거 보고 친구들한테", "바로 보냄"], ["같이 할 사람 구합니다ㅋㅋ"], "mix"),
    (["5분만 하려고", "했는데…"], ["타이머 안 맞추면", "진짜 끝이 없음ㅋㅋ"], "mix"),
]
SUB_Y, SUB_BOX, SUB_PX = 958, 140, 62      # субтитры: 958–1098, низ окна геймплея (445–1105), коммент с 1118
LAUGH = re.compile(r"^[크킄ㅋ흐하히ㅎ]{3,}[.,!?…]*$")


def vo_words(k: int) -> list[tuple[float, float, str, bool]]:
    """Слова озвучки: (начало, конец, текст для экрана, конец фразы). Смех «크흐흐흐» → «ㅋㅋㅋ», точки/запятые убираем."""
    out = []
    for a, b, t in json.loads((VO_DIR / f"1985_{k + 1:02d}.words.json").read_text(encoding="utf-8")):
        t = t.strip()
        brk = 2 if t[-1:] in ".?!…" else 1 if t[-1:] == "," else 0     # 2 — конец предложения
        if LAUGH.match(t):
            t, brk = "ㅋㅋㅋ", 2
        t = t.rstrip(".,")
        if t:
            out.append((float(a), float(b), t, brk))
    return out


def sub_chunks(words, max_chars: int = 12) -> list[tuple[int, int, str]]:
    """Куски 2–4 слова по фразам → [(кадр_с, кадр_по, текст)] во времени ролика."""
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x[2]) for x in cur)
        if (nxt is None or len(cur) >= 4 or w[3] == 2 or (w[3] and len(cur) >= 2) or (nxt[0] - w[1] > 0.25 and len(cur) >= 2)
                or (chars + len(nxt[2]) > max_chars and len(cur) >= 1 and (len(cur) >= 2 or chars >= 6))):
            groups.append(cur)
            cur = []
    out = []
    for j, g in enumerate(groups):
        a = g[0][0]
        nxt = groups[j + 1][0][0] if j + 1 < len(groups) else None
        b = nxt if nxt is not None and nxt - g[-1][1] < 0.45 else g[-1][1] + 0.3
        out.append((round((VO_START + a) * FPS), round((VO_START + b) * FPS) - 1, " ".join(x[2] for x in g)))
    return out


def sub_png(text: str, dest: Path) -> None:
    """Белый malgunbd, чёрная обводка + мягкая тень; по центру, ширина ≤ 760 (рамка x 140–940)."""
    px = B.fit_px([text], B.FB, SUB_PX, 740)
    f = B.font(B.FB, px)
    sw = max(4, px // 12)
    img = Image.new("RGBA", (W, SUB_BOX), (0, 0, 0, 0))
    x = (W - B.text_w(f, text)) // 2
    y = (SUB_BOX - int(px * 1.25)) // 2
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((x + 3, y + 5), text, font=f, fill=(0, 0, 0, 170), stroke_width=sw, stroke_fill=(0, 0, 0, 170))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)))
    ImageDraw.Draw(img).text((x, y), text, font=f, fill=(255, 255, 255, 255), stroke_width=sw,
                             stroke_fill=(10, 10, 12, 255))
    img.save(dest)


def plan_lens(nf: int, words, n: int) -> list[int]:
    """Длины кусков (кадры): склейки в паузах между фразами озвучки, если пауза рядом с ровным делением."""
    cand = sorted(round((VO_START + (words[i][1] + words[i + 1][0]) / 2) * FPS)
                  for i in range(len(words) - 1) if words[i + 1][0] - words[i][1] >= 0.12)
    cuts, prev = [], 0
    for j in range(1, n):
        ideal = prev + (nf - prev) / (n - j + 1)
        ok = [c for c in cand if c - prev >= 2 * FPS and nf - c >= (n - j) * 2 * FPS and abs(c - ideal) <= 0.9 * FPS]
        c = min(ok, key=lambda c: abs(c - ideal)) if ok else round(ideal)
        cuts.append(c)
        prev = c
    bnd = [0] + cuts + [nf]
    return [b - a for a, b in zip(bnd, bnd[1:])]


def src_cuts() -> dict[str, list[float]]:
    """Склейки внутри исходников моментов (резкий скачок кадра против соседей): кусок через склейку = вспышка
    чужого плана («25 кадр», Mines_job 4,13 с). Кэш output/_work/1985/src_cuts.json."""
    cache = WORK / "src_cuts.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    out = {}
    for f in sorted({m[0] for kk in B.MOMENTS for m in B.MOMENTS[kk]}):
        px = B.D / "px" / Path(f).name
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(px if px.exists() else ROOT / f), "-vf",
                              f"fps={FPS},scale=64:36:flags=area,format=gray", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64).astype(np.float32)
        d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
        cuts = []
        for i in range(len(d)):
            nb = np.concatenate([d[max(0, i - 6):i], d[i + 1:i + 7]])
            if d[i] > 15 and d[i] > 3.5 * (float(np.median(nb)) if len(nb) else 0.0) + 2:
                cuts.append(round((i + 1) / FPS, 3))
        out[f] = cuts
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


def _split(ms, cuts) -> list[tuple[str, float, float]]:
    """Моменты (файл, a, b) → куски между склейками исходника (запас 0,1 с)."""
    out = []
    for f, a, b in ms:
        edges = [a] + [c for c in cuts.get(f, []) if a < c < b] + [b]
        for x, y in zip(edges, edges[1:]):
            if y - x > 0.4:
                out.append((f, x + (0.1 if x > a else 0), y - (0.1 if y < b else 0)))
    return out


# Режим без озвучки (B.variant) — те же моменты 1806, но разрезанные по склейкам исходника, и окно куска целиком
# внутри момента (прежний clean_t0 при коротком моменте отдавал t0=a, и кусок ×1,5 выезжал за склейку → вспышка).
# Подмена один раз при импорте (не из потоков).
_CUTS = src_cuts()
B.MOMENTS = {kk: [(f2, a2, b2, sp) for f, a, b, sp in ms for f2, a2, b2 in _split([(f, a, b)], _CUTS)]
             for kk, ms in B.MOMENTS.items()}
_ORIG_CLEAN_T0 = B.clean_t0


def _clean_t0_strict(rng: random.Random, f: str, a: float, b: float, span: float) -> float | None:
    return None if b - a < span + 0.05 else _ORIG_CLEAN_T0(rng, f, a, b, span)


B.clean_t0 = _clean_t0_strict


def variant_vo(rng: random.Random, k: int) -> dict:
    words = vo_words(k)
    dur = min(15.0, max(10.0, VO_START + words[-1][1] + VO_TAIL))
    nf = round(dur * FPS)
    lens = plan_lens(nf, words, rng.choice([3, 4]))
    kind = VO_PAIRS[k][2]
    cuts = src_cuts()
    allm = _split([(f, a, b) for kk in B.MOMENTS for f, a, b, _ in B.MOMENTS[kk]], cuts)
    pool = ([(f, a, b) for f, a, b in B.GFX] if kind == "A" else
            _split([(f, a, b) for f, a, b, _ in B.MOMENTS["chase"]], cuts) if kind == "chase" else allm)
    pieces, used = [], set()
    for L in lens:                                     # скорость ровно 1; один исходник — один кусок
        got = False
        for src in (pool, allm):
            cand = [m for m in src if m[0] not in used and m[2] - m[1] >= L / FPS + 0.1]
            rng.shuffle(cand)
            for f, a, b in cand:
                t0 = B.clean_t0(rng, f, a, b, L / FPS)
                if t0 is not None:
                    pieces.append((f, t0, L, 1.0))
                    used.add(f)
                    got = True
                    break
            if got:
                break
        if not got:
            raise RuntimeError(f"нет момента на {L} кадров")
    starts_comment = words[0][2].startswith("댓글")
    return dict(vo=k, pair=k, pieces=pieces, nf=nf, zoom=round(rng.uniform(1.0, 1.15), 3), xoff=rng.uniform(0.2, 0.8),
                style=rng.randrange(len(STYLES)), cap_px=rng.choice([72, 78, 84]),
                card_n=round(VO_START * FPS) + 2 if starts_comment else rng.randint(30, 54),
                person=rng.randrange(len(B.NAMES)), seed=rng.randrange(10 ** 9), music=rng.randrange(len(B.MUSIC)),
                moff=rng.uniform(0, 40), card_lines=VO_PAIRS[k][1])


def _pcm(path: Path, ss: float = 0.0, t: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-i", str(path)] + (["-t", f"{t:.3f}"] if t else []) + \
          ["-f", "f32le", "-ac", "2", "-ar", str(B.SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


def build_vo_audio(v: dict, dest: Path) -> None:
    """VO громко (RMS речи −17 dBFS) + музыка OneState тихо (~12 дБ ниже, ≈ −26 LU после loudnorm −14)."""
    sr, n = B.SR, v["nf"] * B.SR // FPS
    p = B.MUSIC[v["music"]]
    md = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                              capture_output=True, text=True).stdout.strip())
    m = _pcm(p, v["moff"] % max(1.0, md - 16), n / sr + 0.1)[:n]
    if len(m) < n:
        m = np.concatenate([m, np.zeros((n - len(m), 2), np.float32)])
    fi, fo = int(0.25 * sr), int(0.8 * sr)
    m[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    m[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    m *= 10 ** ((-29 - 20 * np.log10(np.sqrt((m ** 2).mean()) + 1e-9)) / 20)
    vo = _pcm(VO_DIR / f"1985_{v['vo'] + 1:02d}.wav")
    act = np.abs(vo).max(axis=1) > 0.01
    vo *= 10 ** ((-17 - 20 * np.log10(np.sqrt((vo[act] ** 2).mean()) + 1e-9)) / 20)
    s = int(VO_START * sr)
    vo = vo[:n - s]
    m[s:s + len(vo)] += vo
    x = (0.95 * np.tanh(m / 0.95)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def render_vo(v: dict, dest: Path) -> None:
    """Один проход: геймплей (cuvid crop/resize → память) + подпись-«выпрыгивание» + коммент + баннер + субтитры по
    словам озвучки (обычный overlay) → NVENC; звук VO + музыка, loudnorm −14, 48 кГц."""
    from core.farm_node import local_dir
    from core.gpu_slots import gpu_slot
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    nf, k = v["nf"], v["vo"]
    build_vo_audio(v, keep / "a.wav")
    fitw = int((B.X1 - B.X0 - 40) / max(POP))          # подпись и на кадре «1,08» внутри x 140–940
    tops = []
    for j, sc in enumerate(POP):
        caption_png(VO_PAIRS[k][0], v["style"], v["cap_px"], sc, keep / f"cap{j}.png", fitw)
        t = Image.new("RGBA", (W, B.BAND_Y), (255, 255, 255, 255))
        t.alpha_composite(Image.open(keep / f"cap{j}.png"))
        t.convert("RGB").save(keep / f"top{j}.png")
        tops.append(keep / f"top{j}.png")
    static_png(v, keep / "bg.png")
    Image.open(keep / "bg.png").crop((0, B.MONEY_Y - 8, W, B.MONEY_Y + 52)).save(keep / "money.png")
    B.card_png(v, keep / "card.png")
    subs = sub_chunks(vo_words(k))
    for j, (_, _, s) in enumerate(subs):
        sub_png(s, keep / f"s{j}.png")
    ins, fc, labs, crops = [], [], [], []
    for j, (f, t0, L, sp) in enumerate(v["pieces"]):
        px = B.D / "px" / Path(f).name                 # заготовка 1920×1080 30 к/с
        if not px.exists() or (B.D / "px" / (Path(f).name + ".part")).exists():
            raise RuntimeError(f"нет заготовки {px.name}")
        _, sw, sh = G.probe(px)
        ch = int(sh / v["zoom"]) // 2 * 2
        cwid = int(ch * W / B.BAND_H) // 2 * 2
        cx = int((sw - cwid) * v["xoff"]) // 2 * 2
        cy = (sh - ch) // 2 // 2 * 2
        crops.append((cx, cy, cwid, ch))
        ins += ["-ss", f"{t0:.3f}", "-t", f"{(L + 8) / FPS:.3f}", *B.gin(px, (cx, cy, cwid, ch), (W, B.BAND_H))]
        fc.append(f"[{j}:v]setpts=N/{FPS}/TB,setsar=1,tpad=stop_mode=clone:stop={L},trim=end_frame={L},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[p{j}]")
        labs.append(f"[p{j}]")
    v["crops"] = crops
    i = len(v["pieces"])
    fc.append(f"{''.join(labs)}concat=n={i}:v=1:a=0,setpts=N/{FPS}/TB[band]")
    fc.append(f"[band]pad={W}:{H}:0:{B.BAND_Y}:white[b0]")
    tl = []
    for j, (p, n_) in enumerate(zip(tops, [1, 1, 1, nf - 3])):
        ins += ["-framerate", str(FPS), "-i", str(p)]
        fc.append(f"[{i}:v]format=yuv420p,loop=loop={n_ - 1}:size=1:start=0,setpts=N/{FPS}/TB[t{j}]")
        tl.append(f"[t{j}]")
        i += 1
    fc.append(f"{''.join(tl)}concat=n=4:v=1:a=0,setpts=N/{FPS}/TB[tp]")
    fc.append("[b0][tp]overlay=0:0:format=yuv420[b1]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "card.png")]
    n0 = v["card_n"]
    fc.append(f"[{i}:v]format=yuva420p,loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={nf}[cd]")
    fc.append(f"[b1][cd]overlay={B.X0}:'{B.CARD_Y}+90*pow(max(0,1-(n-{n0})/9),2)':enable='gte(n,{n0})':eval=frame:"
              f"format=yuv420[b2]")
    i += 1
    bh = round(252 * B.BAN_W / 984 / 2) * 2
    ins += ["-stream_loop", "-1", "-i", str(B.BANNER_CROP)]
    fc.append(f"[{i}:v]fps={FPS},format=yuva420p,trim=end_frame={nf},setpts=PTS-STARTPTS,scale={B.BAN_W}:{bh}[bn]")
    fc.append(f"[b2][bn]overlay={(W - B.BAN_W) // 2}:{B.BAN_Y}:format=yuv420[b3]")
    i += 1
    ins += ["-framerate", str(FPS), "-i", str(keep / "money.png")]
    fc.append(f"[{i}:v]format=yuv420p,loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB[mn]")
    fc.append(f"[b3][mn]overlay=0:{B.MONEY_Y - 8}:format=yuv420[c0]")
    i += 1
    cur = "c0"
    for j, (a, b, _) in enumerate(subs):
        ins += ["-framerate", str(FPS), "-i", str(keep / f"s{j}.png")]
        fc.append(f"[{i}:v]format=yuva420p,loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={nf}[s{j}]")
        fc.append(f"[{cur}][s{j}]overlay=0:{SUB_Y}:enable='between(n,{a},{min(b, nf - 1)})':format=yuv420[x{j}]")
        cur = f"x{j}"
        i += 1
    fc.append(f"[{cur}]format=yuv420p[v]")
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{i}:a", "-frames:v", str(nf), *G.NVENC, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000",
           "-c:a", "aac", "-b:a", "160k", "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def test_vo(only: list[int] | None = None) -> int:
    from core.preflight import check_files
    OUT_TEST.mkdir(parents=True, exist_ok=True)
    ks = only or list(range(len(VO_PAIRS)))

    def one(k):
        for t in range(3):
            v = variant_vo(random.Random(f"1985vo-{k}-{t}"), k)
            dest = OUT_TEST / f"1985_vo_t{k + 1}.mp4"
            try:
                t0 = time.time()
                render_vo(v, dest)
                print(dest.name, f"{v['nf'] / FPS:.2f} с", [(Path(f).stem, t0_, L) for f, t0_, L, _ in v["pieces"]],
                      f"{time.time() - t0:.0f} с", flush=True)
                return dest
            except Exception as e:  # noqa: BLE001
                print("повтор", k + 1, str(e)[-300:], flush=True)
    with ThreadPoolExecutor(3) as ex:
        res = [d for d in ex.map(one, ks) if d]
    print("preflight:", check_files(res, dur=(10.0, 15.0)) or "ок", flush=True)
    return 0


def vo_row(plat: str, i: int, share: float) -> tuple[bool, int]:
    """Строка партии: (с озвучкой?, индекс пары/озвучки). share=0 — как раньше (только пары без озвучки)."""
    nvo = math.floor(i * share)
    if math.floor((i + 1) * share) > nvo:
        return True, (nvo + (3 if plat == "YT" else 0)) % len(VO_PAIRS)
    return False, (i - nvo + (2 if plat == "YT" else 0)) % len(PAIRS)


def variant(rng: random.Random, pair: int | None = None) -> dict:
    v = B.variant(rng, pair)
    v["style"] = rng.randrange(len(STYLES))
    v["cap_px"] = rng.choice([72, 78, 84])
    return v


def test() -> int:
    OUT_TEST.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1985)

    def one(pair):
        for k in range(4):
            try:
                v = variant(rng, pair)
                dest = OUT_TEST / f"1985_t{pair + 1}_style{v['style']}.mp4"
                render(v, dest)
                return dest
            except Exception as e:  # noqa: BLE001
                print("повтор", pair, str(e)[-120:], flush=True)
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, range(len(PAIRS))))
    for d in res:
        print(d, flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False, vo_share: float = 0.0) -> int:
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1985_os_comment.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"1985_onestate_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        is_vo, pair = vo_row(plat, i, vo_share)
        for k in range(6):
            try:
                rng = random.Random(f"{plat}-{i}-{k}")
                if is_vo:
                    render_vo(variant_vo(rng, pair), dest)
                else:
                    render(variant(rng, pair), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog("1985 OneState comment: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=250)
    ap.add_argument("--yt", type=int, default=250)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--test-vo", action="store_true", help="по тесту на каждую озвучку 1985_01–06")
    ap.add_argument("--vo", default="", help="--test-vo только эти номера озвучек, напр. 1,5")
    ap.add_argument("--vo-share", type=float, default=0.6, help="доля строк партии с озвучкой (0 — без озвучки)")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test_vo:
        return test_vo([int(x) - 1 for x in a.vo.split(",") if x.strip()] or None)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse, a.vo_share)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
