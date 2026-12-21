#!/usr/bin/env python3
"""2125 Bandle: разметка раундов в записях геймплея (оригиналы downloads/2125/gameplay/*/*.MP4, 888×1920 HEVC).

Раунд = после паузы в звуке вступает 1-й слой: ряд 1 списка горит зелёным, красных рядов нет.
Для каждого раунда:
  t0    — начало звука 1-го слоя;
  run   — сколько звук идёт без паузы;
  clean — сколько секунд от t0 на экране тот же «1-й слой» (без клавиатуры, без перехода к ряду 2);
  row1  — подпись ряда 1 («Drums», «Drums + Bass»…);
  song  — ответ «The song was: …» с экрана после раунда;
  banned — Queen / Michael Jackson / Disney (ТЗ клиента: даже на экране — нельзя).
Один проход распаковки на видеокарте (hevc_cuvid -resize, 2 к/с) → признаки экрана; распознавание текста
(easyocr на видеокарте, на ноутбуке rapidocr) — только 2–4 кадра на раунд.
ПК + ноутбук: клипы делятся заявками (claims_rounds), каждый клип пишет свой rounds/<клип>.json.

  python analyze_2125_rounds.py [--jobs 4] [клип …]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (ноутбук: cuvid → процессор)
from core.farm_node import HOST, Claims  # noqa: E402

D = ROOT / "downloads" / "2125"
OUTD = D / "rounds"
SW, SH = 270, 584                       # кадр признаков (¼ от 1080×2336)
FPS_A = 2
ROW1_Y = (560, 660)                     # центр ряда 1 в координатах 1080×2336
BANNED = re.compile(r"queen|michael jackson|jackson 5|jackson five|disney|frozen|let it go|lion king|moana|encanto|"
                    r"little mermaid|aladdin|hakuna|bohemian rhapsody|billie jean|beat it|thriller|we will rock|"
                    r"another one bites|don.t stop me now|under pressure|somebody to love|smooth criminal|"
                    r"we are the champions|radio ga ga|man in the mirror|black or white|remember me|how far i.ll go|"
                    r"you.ve got a friend in me|circle of life|zero to hero|surface pressure|we don.t talk about bruno|"
                    r"halloween|nightmare before|citizens of halloween",
                    re.I)
_OCR, _OCR_LOCK = None, threading.Lock()


def clips() -> dict[str, Path]:
    return {f.stem.replace(" ", ""): f for f in sorted((D / "gameplay").rglob("*.MP4"))}


def ocr_lines(img: np.ndarray) -> list[str]:
    global _OCR
    with _OCR_LOCK:
        if _OCR is None:
            try:
                import torch
                if not torch.cuda.is_available():
                    raise RuntimeError
                import easyocr
                _OCR = ("easy", easyocr.Reader(["en"], gpu=True, verbose=False))
            except Exception:  # noqa: BLE001
                from rapidocr_onnxruntime import RapidOCR
                _OCR = ("rapid", RapidOCR())
        kind, eng = _OCR
        if kind == "easy":
            res = [(r[0], r[1]) for r in eng.readtext(img, detail=1, paragraph=False)]
        else:
            res = [(b, t) for b, t, _ in (eng(img[:, :, ::-1])[0] or [])]
    # рамки → строки: одна строка = рамки с близким центром по y, слева направо
    items = sorted(((sum(pt[1] for pt in b) / 4, min(pt[0] for pt in b), t) for b, t in res))
    lines: list[list] = []
    for cy, x, t in items:
        if lines and abs(lines[-1][0] - cy) < 14:
            lines[-1][1].append((x, t))
        else:
            lines.append([cy, [(x, t)]])
    return [" ".join(t for _, t in sorted(ws)) for _, ws in lines]


def silences(p: Path) -> tuple[list[tuple[float, float]], float]:
    e = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(p), "-vn", "-af", "silencedetect=n=-45dB:d=0.4", "-f", "null",
                        "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", e)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", e)]
    h, m, s = re.findall(r"Duration: (\d+):(\d+):([\d.]+)", e)[0]
    dur = int(h) * 3600 + int(m) * 60 + float(s)
    return list(zip(st, en + [dur] * (len(st) - len(en)))), dur


def features(p: Path) -> np.ndarray:
    """По кадру каждые 0,5 с: y зелёного ряда (полные координаты) или −1, красные пиксели, клавиатура (0/1)."""
    cmd = ["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-resize", f"{SW}x{SH}", "-i", str(p),
           "-vf", f"fps={FPS_A}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, fsz = [], SW * SH * 3
    while True:
        b = pr.stdout.read(fsz)
        if len(b) < fsz:
            break
        im = np.frombuffer(b, np.uint8).reshape(SH, SW, 3).astype(np.int16)
        reg = im[60:420, 10:140]
        r, g, bb = reg[..., 0], reg[..., 1], reg[..., 2]
        green = (g > 160) & (r < 150) & (bb < 150)
        red = (r > 190) & (g < 100) & (bb < 100)
        gy = np.where(green.sum(1) >= 3)[0]
        y = int((gy[0] + 60) * 4) if len(gy) else -1
        kb = im[470:580, 10:260]
        keyboard = int(((kb.mean(2) > 150) & (np.abs(kb[..., 0] - kb[..., 2]) < 20)).mean() > 0.25)
        out.append((y, int(red.sum()), keyboard))
    pr.wait()
    return np.array(out, np.int32)


def frame_full(p: Path, t: float) -> np.ndarray | None:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1",
                          "-vf", "scale=888:1920", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1920, 888, 3) if len(raw) == 888 * 1920 * 3 else None


def song_from(lines: list[str]) -> str:
    for k, ln in enumerate(lines):
        low = ln.lower()
        if "song was" in low:
            tail = ln.split(":", 1)[1].strip() if ":" in ln else ""
            return tail or (lines[k + 1] if k + 1 < len(lines) else "")
    return ""


def analyze(name: str, p: Path) -> list[dict]:
    sil, dur = silences(p)
    sounds, prev = [], 0.0
    for a, b in sil:
        if a - prev > 0.5:
            sounds.append((prev, a))
        prev = b
    if dur - prev > 0.5:
        sounds.append((prev, dur))
    F = features(p)

    def st(t: float):
        i = min(len(F) - 1, max(0, int(round(t * FPS_A))))
        return F[i]

    def is_l1(t: float) -> bool:
        y, red, kb = st(t)
        return ROW1_Y[0] <= y <= ROW1_Y[1] and red < 15 and not kb

    rounds = []
    for s0, s1 in sounds:
        if s1 - s0 < 4.0 or not (is_l1(s0 + 0.6) and is_l1(s0 + 1.2)):
            continue
        clean = 0.0
        while s0 + clean + 0.5 < dur and is_l1(s0 + clean + 0.5):
            clean += 0.5
        rounds.append(dict(clip=name, src=str(p.relative_to(ROOT)), t0=round(s0, 2), run=round(s1 - s0, 2),
                           clean=round(clean, 1)))
    for i, r in enumerate(rounds):
        img = frame_full(p, r["t0"] + 1.0)
        r["row1"] = " ".join(ocr_lines(img[440:560, 20:880])) if img is not None else ""
        nxt = rounds[i + 1]["t0"] if i + 1 < len(rounds) else dur
        segs = [s for s in sounds if r["t0"] < s[0] < nxt]
        cands = []
        if segs:
            a, b = segs[-1]
            cands += [a + min(1.5, (b - a) / 2), (a + b) / 2]
        cands += [nxt - 0.8, nxt - 3.0]
        song = ""
        for t in cands:
            if t <= r["t0"] + 2:
                continue
            img = frame_full(p, t)
            if img is None:
                continue
            song = song_from(ocr_lines(img[200:1500]))
            if song:
                break
        r["song"] = song
        r["banned"] = bool(BANNED.search(song))
    return rounds


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    jobs = 4
    if "--jobs" in args:
        i = args.index("--jobs")
        jobs = int(args[i + 1])
        del args[i:i + 2]
    rev = "--reverse" in args
    args = [a for a in args if a != "--reverse"]
    cs = clips()
    names = [n for n in cs if not args or n in args]
    if rev:
        names = names[::-1]
    OUTD.mkdir(parents=True, exist_ok=True)
    cl = Claims(ROOT / "output" / "_work" / "2125" / "claims_rounds")

    def one(n: str) -> str:
        dst = OUTD / f"{n}.json"
        if dst.exists() or not cl.take(n):
            return f"{HOST}: пропуск {n}"
        try:
            rr = analyze(n, cs[n])
        except Exception as e:  # noqa: BLE001
            cl.drop(n)
            return f"{HOST}: ОШИБКА {n}: {e!r}"
        tmp = dst.with_name(f"{n}.{HOST}.tmp")
        tmp.write_text(json.dumps(rr, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(dst)
        cl.done(n)
        lines = [f"{HOST}: {n}: раундов {len(rr)}, запрещённых {sum(r['banned'] for r in rr)}"]
        for r in rr:
            lines.append(f"   {r['t0']:7.2f} run {r['run']:5.1f} clean {r['clean']:4.1f}  {r['row1'][:22]:22s}  "
                         f"{r['song'][:45]}{'  ✗ ЗАПРЕТ' if r['banned'] else ''}")
        return "\n".join(lines)

    with ThreadPoolExecutor(jobs) as ex:
        for msg in ex.map(one, names):
            print(msg, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
