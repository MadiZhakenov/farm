#!/usr/bin/env python3
"""1818 Dramifly — мини-драмы, США (женщины), текст и субтитры на английском, 9:16, до минуты. Три концепта ТЗ:
  c1 «сначала жесть» — 3–6 с горячей сцены из поздней серии → резкий кат на начало 1-й серии → обрыв на повороте;
  c2 «сериал сверху, залипалово снизу» — верхние ⅔ сериал (звук), нижняя ⅓ — залипательное видео без звука; хук-текст;
  c3 «таймер до вскрытия» — сериал на весь экран, поверх «Until … • 00:SS», на нуле — обещанный момент + реакция.
Первый тест (ТЗ): один сериал, одинаковые основной фрагмент, точка обрыва и CTA во всех трёх версиях.
CTA на последнем кадре: «Keep watching <Series> on Dramifly». Названий конкурентов нет.

  python build_1818_dramifly.py --test        # → output/_work/1818/test/1818_dramifly_c{1,2,3}_wrong_twin.mp4
"""
from __future__ import annotations

import json
from core.ban_words import replace_text
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
D = ROOT / "downloads" / "1818"
WORK = ROOT / "output" / "_work" / "1818"
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK, F_XB, F_B = FONTS / "TikTokSans12pt-Black.ttf", FONTS / "TikTokSans12pt-ExtraBold.ttf", FONTS / "TikTokSans12pt-Bold.ttf"
# юзер 24.11: «шрифт не красивый… прям эстетикой должно пахнуть» → антиква для хука/таймера/концовки + Inter для субтитров
F_SERIF = ROOT / "fonts" / "instrument" / "InstrumentSerif-Regular.ttf"
F_SERIF_I = ROOT / "fonts" / "playfair" / "PlayfairDisplay-Italic[wght].ttf"
F_SUB = ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"
F_NUM = ROOT / "fonts" / "inter" / "Inter-Medium.ttf"
SEP = WORK / "sep" / "out" / "htdemucs"
NVENC = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "8M", "-bufsize", "16M",
         "-pix_fmt", "yuv420p", "-r", str(FPS)]
CLEAN = ["-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
         "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0", "handler_name=",
         "-movflags", "+faststart"]

# ── сериал первого теста: Pregnant by the Wrong Twin (topapp id nR307ycKCk) ──
SERIES = dict(
    key="wrong_twin", title="Pregnant by the Wrong Twin",
    hot=[("ep04", 76.0, 79.1)],                          # «Admit it. You love it when I take control.» — до следующей фразы (юзер 24.11)
    main=[("ep01", 0.0, 26.3), ("ep01", 86.0, 97.0)],  # … «…was his twin brother» + реакция; до «who's out there» и бума (юзер 24.11)
    reveal=("ep01", 94.7),                             # «…was his TWIN brother» (по словам demucs+whisper) — c3: таймер до него
    # куски с отделённым голосом (demucs): ключ (серия, начало) → папка output/_work/1818/sep/out/htdemucs/<имя>
    stems={("ep04", 76.0): "ep04_76.0", ("ep01", 0.0): "ep01_0.0", ("ep01", 86.0): "ep01_86b"},
    slime="slime_yt/ejHLysj6Mlw.mp4",                  # юзер 24.11: слайм с YouTube @SlimeDazzleShop
    hook_c2="She's pregnant…\nbut he's not the father",
    timer_c3="Until she learns who's been\nin her bed",
    transition="Here's how it all started…",
    cta_head="Find out what happens next", cover_keep=0.57,   # обложка без названия (правка Карины)
    masks=[], skip={("ep01", 0.0): 17.6},   # имена/тайтл до 7.4 с — начинаем с 7.6   # UNIVERSITY HALLWAY, «Amber Stone»
)


def eff(S: dict, ep: str, a: float, b: float) -> tuple[float, float]:
    """Рабочий отрезок куска: начало сдвинуто (skip) и/или конец обрезан (cut) — чтобы в кадр не попадали названия/имена (юзер 24.11:
    «выбирай моменты, где нет тайтлов»). Озвучка (stems) остаётся от исходного (ep, a): слова сдвигаются на ea − a."""
    ea = a + float(S.get("skip", {}).get((ep, a), 0.0))
    eb = min(b, float(S.get("cut", {}).get((ep, a), b)))
    return ea, eb


def _safe_texts(S: dict) -> dict:
    """Наши надписи (хук, таймер, переход, CTA): рискованные слова → безопасные замены (правка Карины 24.11: «sex shop» в таймере)."""
    for k in ("hook_c2", "timer_c3", "transition", "cta_head"):
        if S.get(k):
            S[k] = chr(10).join(replace_text(line) for line in S[k].split(chr(10)))
    return S


def load_series(key: str) -> dict:
    """Сериал из output/_work/1818/series/<key>.json (поля как у SERIES; stems строятся сами: <key>_<ep>_<a>)."""
    if key == "wrong_twin":
        sn = WORK / "series" / "_snap_wrong_twin.json"                       # подрезка по границам сцен (snap_pieces.py)
        if sn.exists():
            j = json.loads(sn.read_text(encoding="utf-8"))
            SERIES["skip"] = {(e, a): v for e, a, v in j["skip"]}
            SERIES["cut"] = {(e, a): v for e, a, v in j["cut"]}
        return _safe_texts(SERIES)
    j = json.loads((WORK / "series" / f"{key}.json").read_text(encoding="utf-8"))
    j["key"] = key
    j["hot"] = [tuple(x) for x in j.get("hot", [])]
    j["main"] = [tuple(x) for x in j["main"]]
    j["reveal"] = tuple(j["reveal"])
    j["stems"] = {(ep, a): f"{key}_{ep}_{a}" for ep, a, b in j["hot"] + j["main"]}
    j["skip"] = {(e, a): v for e, a, v in j.get("skip", [])}
    j["cut"] = {(e, a): v for e, a, v in j.get("cut", [])}
    j.setdefault("slime", "slime_yt/ejHLysj6Mlw.mp4")
    return _safe_texts(j)


def prep(S: dict) -> None:
    """Голос отдельно от фона (demucs) + слова с таймингом (whisper) для каждого куска — кэш в SEP/<имя>."""
    todo = []
    for ep, a, b in S["hot"] + S["main"] + ([tuple(S["opener"])] if S.get("opener") else []):
        name = S["stems"].setdefault((ep, a), f"{S['key']}_{ep}_{a}")
        if (SEP / name / "vocals.wav.words.json").exists():
            continue
        wav = WORK / "sep" / f"{name}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a}", "-to", f"{b + 0.3}", "-i", str(D / S["key"] / f"{ep}.mp4"),
                        "-vn", "-ac", "2", "-ar", "44100", str(wav)], check=True)
        todo.append(wav)
    if not todo:
        return
    import os, time
    lock = WORK / "gpu_prep.lock"                         # demucs/whisper по одному (несколько сборок параллельно)
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL)); break
        except FileExistsError:
            if time.time() - lock.stat().st_mtime > 900:
                lock.unlink(missing_ok=True)
            time.sleep(2)
    try:
        _prep_gpu(todo)
    finally:
        lock.unlink(missing_ok=True)


def _prep_gpu(todo) -> None:
    subprocess.run([str(ROOT / ".venv" / "Scripts" / "demucs.exe"), "-n", "htdemucs", "--two-stems", "vocals", "-o",
                    str(WORK / "sep" / "out"), *map(str, todo)], check=True, capture_output=True)
    subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), str(WORK / "words_vocals.py"),
                    *[str(SEP / w.stem / "vocals.wav") for w in todo]], check=True, capture_output=True)


def font(p, px):
    return ImageFont.truetype(str(p), px)


def segs(ep: str) -> list:
    return json.loads((WORK / "asr" / f"{SERIES['key']}_{ep}.json").read_text(encoding="utf-8"))


def sub_chunks(pieces) -> list[tuple[float, float, str]]:
    """Реплики кусков → строки субтитров в времени ролика (длинные — делим по словам пропорционально)."""
    out, t_base = [], 0.0
    for ep, a, b in pieces:
        for s0, s1, text in segs(ep):
            s1 = s1 if s1 else s0 + 2.5
            if s1 <= a or s0 >= b or not text.strip():
                continue
            words = text.replace("\n", " ").split()
            c0, c1 = max(s0, a), min(s1, b)
            frac0 = (c0 - s0) / max(0.01, s1 - s0)
            frac1 = (c1 - s0) / max(0.01, s1 - s0)
            words = words[int(len(words) * frac0): max(int(len(words) * frac0) + 1, round(len(words) * frac1))]
            n = max(1, (len(words) + 5) // 6)
            per = (c1 - c0) / n
            for i in range(n):
                w = words[i * len(words) // n:(i + 1) * len(words) // n]
                if w:
                    out.append((t_base + c0 - a + i * per, t_base + c0 - a + (i + 1) * per, " ".join(w)))
        t_base += b - a
    return out


def word_subs(pieces, S) -> list[tuple[float, float, str]]:
    """Субтитры по словам чистого голоса (demucs + whisper, юзер 24.11: «субтитры выходят рано или поздно»).
    Фраза: до знака препинания, паузы > 0,45 с, 6 слов или 34 знаков; показ с начала первого слова до конца последнего
    (+0,15 с, не дальше начала следующей). Первые слова whisper растягивает — начало = max(начало, конец − 0,45)."""
    out, base = [], 0.0
    for ep, a, b in pieces:
        words = json.loads((SEP / S["stems"][(ep, a)] / "vocals.wav.words.json").read_text(encoding="utf-8"))
        ea, eb = eff(S, ep, a, b)
        sk, dd = ea - a, eb - ea
        words = [(w0 - sk, w1 - sk, t) for w0, w1, t in words if w1 - sk > 0.05]
        if words and (len(words) / max(0.5, dd) > 4.0 or len(set(t.lower() for _, _, t in words)) < len(words) / 3):
            words = []                                     # стоны/музыка: whisper «галлюцинирует» повторами — без субтитров
        if " ".join(t for _, _, t in words).strip().lower().rstrip(".!") in ("thank you", "thanks for watching", "you", "bye"):
            words = []                                     # типичная «галлюцинация» whisper на тишине/стонах
        cur = []
        for w0, w1, t in words:
            w0 = max(w0, w1 - 0.45)
            if w1 > dd + 0.05:
                break
            if cur and (w0 - cur[-1][1] > 0.45 or len(cur) >= 6 or len(" ".join(x[2] for x in cur + [[0, 0, t]])) > 34):
                out.append([base + cur[0][0], base + cur[-1][1] + 0.15, " ".join(x[2] for x in cur)])
                cur = []
            cur.append([w0, w1, t])
            if t[-1:] in ".?!,":
                out.append([base + cur[0][0], base + cur[-1][1] + 0.15, " ".join(x[2] for x in cur)])
                cur = []
        if cur:
            out.append([base + cur[0][0], base + cur[-1][1] + 0.15, " ".join(x[2] for x in cur)])
        base += dd
    for i in range(len(out) - 1):                       # без наложений
        out[i][1] = min(out[i][1], out[i + 1][0])
    return [(a, b, replace_text(t)) for a, b, t in out]      # слова из core/ban_words.py → безопасные замены (правка Карины 24.11)


def text_png(lines: list[str], px: int, y_center: int, path: Path, plate: bool = False, fnt=F_XB,
             max_w: int = 760, stroke: int = 2, shadow: float = 0.85, color=(255, 255, 255)) -> tuple:
    """Белый текст с тёмной обводкой и тенью (или белая плашка с чёрным текстом) — внутри безопасной рамки 9:16."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(fnt, px)
    while max(d.textlength(s, font=f) for s in lines) > max_w and px > 30:
        px -= 2
        f = font(fnt, px)
    lh = int(px * 1.18)
    top = y_center - lh * len(lines) // 2
    boxes = []
    for i, s in enumerate(lines):
        tw = d.textlength(s, font=f)
        x, y = (W - tw) / 2, top + i * lh
        if plate:
            pad = int(px * 0.32)
            d.rounded_rectangle((x - pad, y - pad * 0.55, x + tw + pad, y + lh - pad * 0.2), radius=int(px * 0.3),
                                fill=(255, 255, 255, 255))
            d.text((x, y), s, font=f, fill=(0, 0, 0, 255))
        else:
            d.text((x, y), s, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        boxes.append((int(x), int(y), int(x + tw), int(y + lh)))
    if not plate:                                       # мягкая тень под белым текстом (правило: белый без плашки — тень)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(img.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(min(255, v * shadow * 1.4))))
        base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        base.alpha_composite(sh, (0, 5))
        base.alpha_composite(img)
        img = base
    bb = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    if bad := check_box(W, H, bb):
        raise SystemExit(f"текст вне безопасной зоны {path.name}: {bad}")
    img.save(path)
    return bb


def timer_png(lines: list[str], left: int, path: Path) -> None:
    """Таймер c3: подпись (белый, тень) + крупные цифры 00:SS под ней; последние 3 с цифры красные."""
    a, b = path.with_name(path.stem + "_cap.png"), path.with_name(path.stem + "_num.png")
    bb = text_png(lines, 70, 300, a, fnt=F_SERIF, stroke=0)
    text_png([f"00:{left:02d}"], 104, bb[3] + 74, b, fnt=F_NUM, stroke=0,
             color=(255, 92, 92) if left <= 3 else (255, 255, 255))
    img = Image.open(a).convert("RGBA")
    img.alpha_composite(Image.open(b).convert("RGBA"))
    img.save(path)


def cta_png(S: dict, path: Path) -> None:
    """Концовка: тёмный фон, обложка сериала (обрезана над значком платформы-источника), под ней «Keep watching on
    Dramifly». Название — на самой обложке (ТЗ: «Keep watching [Series Title] on Dramifly»)."""
    img = Image.new("RGBA", (W, H), (10, 10, 12, 255))
    cov = Image.open(D / S["key"] / "cover.jpg").convert("RGB")
    cov = cov.crop((0, 0, cov.width, int(cov.height * S.get("cover_keep", 0.57))))
    cw = 760
    cov = cov.resize((cw, int(cov.height * cw / cov.width)), Image.LANCZOS)
    m = Image.new("L", cov.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, cov.width - 1, cov.height - 1), radius=34, fill=255)
    x, y = (W - cw) // 2, 250
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle((x - 6, y - 6, x + cw + 6, y + cov.height + 6), radius=40,
                                           fill=(255, 255, 255, 60))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(18)))
    img.paste(cov, (x, y), m)
    d = ImageDraw.Draw(img)
    f1, f2 = font(F_SERIF_I, 56), font(F_SERIF, 96)
    ty = y + cov.height + 40
    for s_, f_ in ((S.get("cta_head", "Keep watching") + " on", f1), ("Dramifly", f2)):
        tw = d.textlength(s_, font=f_)
        d.text(((W - tw) / 2, ty), s_, font=f_, fill=(255, 255, 255, 255))
        ty += int(f_.size * 1.2)
    if bad := check_box(W, H, (x, y, x + cw, ty)):
        raise SystemExit(f"концовка вне безопасной зоны: {bad}")
    img.save(path)


def wrap(text: str, f, max_w: int) -> list[str]:
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and d.textlength(c, font=f) > max_w:
            out.append(cur)
            cur = w
        else:
            cur = c
    return out + ([cur] if cur else [])


def build(concept: int, out: Path, S: dict) -> None:
    tmp = WORK / "tmp" / S["key"] / f"c{concept}"           # своя папка на сериал: параллельные сборки не мешают
    tmp.mkdir(parents=True, exist_ok=True)
    pieces = (list(S["hot"]) if concept == 1 else []) + S["main"]
    OPEN_D = 0.0
    if concept in (2, 3) and S.get("opener"):                         # правка Карины 24.11: начинаем со связной откровенной сцены сериала (6 с)
        op = tuple(S["opener"])
        S["stems"].setdefault((op[0], op[1]), f"{S['key']}_{op[0]}_{op[1]}")
        pieces = [op] + pieces
        OPEN_D = op[2] - op[1]
    hook = D / "hooks" / f"hook_{S['key']}.mp4"                       # правка Карины 24.11: первые 3 с — самые откровенные/эмоциональные кадры
    HOOK_D = 0.0
    if hook.exists() and (SEP / f"hook_{S['key']}").exists():
        HOOK_D = 3.0
        S["stems"][("HOOK", 0.0)] = f"hook_{S['key']}"
        pieces = [("HOOK", 0.0, HOOK_D)] + pieces
    dur = sum(eff(S, ep, a, b)[1] - eff(S, ep, a, b)[0] for ep, a, b in pieces)
    cta_d = 2.8
    total = dur + cta_d
    inputs, fc = [], []
    # куски сериала: обрезка по времени, 1080×1920 30 к/с
    for i, (ep, a, b) in enumerate(pieces):
        cp = D / "clean" / f"{S['key']}_{ep}_{a:.2f}_piece.mp4"          # кусок с уже стёртыми надписями (LaMa), 1080×1920/30
        ea, eb = eff(S, ep, a, b)
        inputs += (["-t", f"{eb - ea:.3f}", "-i", str(cp)] if cp.exists() else
                   ["-ss", f"{ea:.3f}", "-t", f"{eb - ea:.3f}", "-i", str(D / "hooks" / f"hook_{S['key']}.mp4" if ep == "HOOK" else D / S["key"] / f"{ep}.mp4")])
        chain, cur = f"[{i}:v]fps={FPS},scale={W}:{H},setsar=1,setpts=PTS-STARTPTS", f"p{i}"
        fc.append(chain + f"[{cur}];")
        for j, (mep, t0, t1, x0, y0, x1, y1) in enumerate(S.get("masks", [])):         # правка Карины 24.11: названия, имена, чужие подписи → ИИ-закраска (LaMa) или размытие
            if mep != ep or t1 <= eff(S, ep, a, b)[0] or t0 >= eff(S, ep, a, b)[1]:
                continue
            nxt = f"p{i}m{j}"
            if (D / "clean" / f"{S['key']}_{ep}_{a:.2f}_piece.mp4").exists():
                continue                                       # надписи уже стёрты ИИ (lama_clean_1818.py compose) в готовом куске
            if False:
                pass
            else:
                px, py, pw, ph = int(x0 * W) // 2 * 2, int(y0 * H) // 2 * 2, int((x1 - x0) * W) // 2 * 2, int((y1 - y0) * H) // 2 * 2
                fc.append(f"[{cur}]split=2[{nxt}a][{nxt}b];[{nxt}b]crop={pw}:{ph}:{px}:{py},boxblur=28:5[{nxt}c];"
                          f"[{nxt}a][{nxt}c]overlay={px}:{py}:enable='between(t,{max(0.0, t0 - a):.3f},{t1 - a:.3f})'[{nxt}];")
            cur = nxt
        fc.append(f"[{cur}]null[v{i}];")
    n = len(pieces)
    # звук (юзер 24.11: «нормализуй голос, музыка не перебивает»): голос и фон разделены demucs; голос выровнен
    # по громкости и слегка сжат, фон −9 дБ под ним — настроение остаётся, реплики читаются
    ai = n
    for i, (ep, a, b) in enumerate(pieces):
        st = SEP / S["stems"][(ep, a)]
        ea, eb = eff(S, ep, a, b)
        sk, dd = ea - a, eb - ea
        inputs += ["-ss", f"{sk:.3f}", "-t", f"{dd:.3f}", "-i", str(st / "vocals.wav"), "-ss", f"{sk:.3f}", "-t", f"{dd:.3f}", "-i", str(st / "no_vocals.wav")]
        fc.append(f"[{ai}:a]aresample=48000,loudnorm=I=-16:TP=-2:LRA=7,acompressor=threshold=-22dB:ratio=3:attack=8:"
                  f"release=120,aformat=channel_layouts=stereo[vo{i}];"
                  f"[{ai + 1}:a]aresample=48000,volume=-9dB,aformat=channel_layouts=stereo[bg{i}];"
                  f"[vo{i}][bg{i}]amix=inputs=2:normalize=0,atrim=0:{dd:.3f},asetpts=PTS-STARTPTS[a{i}];")
        ai += 2
    fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[sv][sa];")
    # CTA: последний кадр стоит 2,6 с
    # концовка со звуком-эффектом (юзер 24.11): whoosh на появлении обложки
    inputs += ["-i", str(ROOT / "downloads" / "drops_beats" / "sfx" / "whoosh" / "cinematic_376875.mp3")]
    fc.append(f"[sv]tpad=stop_mode=clone:stop_duration={cta_d}[svp];[sa]apad=pad_dur={cta_d}[sa0];"
              f"[{ai}:a]aresample=48000,aformat=channel_layouts=stereo,volume=-4dB,adelay={int(dur * 1000)}|{int(dur * 1000)},"
              f"apad[fx];[sa0][fx]amix=inputs=2:normalize=0:duration=first[sap];")
    ai += 1
    ni = ai
    if concept == 2:                                    # юзер 24.11: 50/50 по высоте — сверху сериал, снизу слайм
        TOP = 960
        inputs += ["-stream_loop", "-1", "-t", f"{total:.3f}", "-i", str(D / S["slime"])]
        fc.append(f"[svp]crop={W}:{TOP}:0:380[top];"
                  f"[{ni}:v]fps={FPS},scale={W}:-2,crop={W}:{H - TOP}:0:(ih-{H - TOP})/2,setsar=1[bot];"
                  f"[top][bot]vstack=inputs=2[base];")
        ni += 1
    else:
        fc.append("[svp]null[base];")
    # слои: субтитры, хук/таймер, CTA
    lays = []
    sub_y = 840 if concept == 2 else 1240               # c2: у низа верхней половины; иначе — нижняя треть рамки
    t_off = 0.0
    subs = word_subs(pieces, S)
    fsub = font(F_SUB, 56)
    for k, (s0, s1, txt) in enumerate(subs):
        p = tmp / f"sub_{k:03d}.png"
        text_png(wrap(txt, fsub, 800), 56, sub_y, p, fnt=F_SUB, stroke=0, shadow=1.0)
        lays.append((p, s0 + t_off, min(s1 + t_off, dur)))
    if concept == 2:
        p = tmp / "hook.png"
        text_png(S["hook_c2"].split("\n"), 84, 330, p, fnt=F_SERIF, stroke=0, shadow=1.0)
        lays.append((p, 0.0, 3.8))
    if concept == 3:                                    # таймер: обратный отсчёт до момента вскрытия
        rv_ep, rv_t = S["reveal"]
        t_rev, acc = None, 0.0
        for ep, a, b in pieces:
            ea, eb = eff(S, ep, a, b)
            if ep == rv_ep and ea <= rv_t <= eb:
                t_rev = acc + rv_t - ea
            acc += eb - ea
        secs = int(t_rev)
        for s in range(secs + 1):
            p = tmp / f"timer_{s:02d}.png"
            left = secs - s
            timer_png(S["timer_c3"].split("\n"), left, p)
            # каждая цифра — ровно секунду; первая держится и неполную долю до первой целой секунды (юзер 24.11)
            t0 = 0.0 if left == secs else t_rev - left
            t1 = t_rev - left + 1 if left else dur
            lays.append((p, t0, t1))
    p = tmp / "cta.png"
    cta_png(S, p)
    if (concept == 1 or OPEN_D) and S.get("transition"):   # переход к началу истории: после горячей сцены (c1 — hot, c2/c3 — opener)
        t_tr = HOOK_D + (OPEN_D if concept != 1 else sum(eff(S, ep, a, b)[1] - eff(S, ep, a, b)[0] for ep, a, b in S["hot"]))
        p2 = tmp / "transition.png"
        text_png([S["transition"]], 78, 620 if concept == 3 else 330, p2, fnt=F_SERIF, stroke=0, shadow=1.0)   # c3: сверху таймер — переход ниже
        lays.append((p2, t_tr, t_tr + 2.4))
    lays.append((p, dur, total + 0.1))
    cur = "base"
    for j, (p, t0, t1) in enumerate(lays):
        im = Image.open(p)                                # слой обрезаем до содержимого: память в десятки раз меньше
        bb = im.getchannel("A").getbbox() or (0, 0, 2, 2)
        x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
        pc = p.with_name(p.stem + "_c.png")
        im.crop((x0, y0, bb[2] + (bb[2] - x0) % 2, bb[3] + (bb[3] - y0) % 2)).save(pc)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{min(total, t1 + 0.5):.3f}", "-i", str(pc)]
        nxt = f"o{j}"
        fc.append(f"[{cur}][{ni}:v]overlay={x0}:{y0}:eof_action=pass:enable='between(t,{t0:.3f},{t1:.3f})'[{nxt}];")
        cur, ni = nxt, ni + 1
    fc.append(f"[{cur}]format=yuv420p[vout];[sap]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    fcf = tmp / "graph.txt"                                    # граф в файл: длинная командная строка Windows (WinError 206)
    fcf.write_text("".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex_script", str(fcf), "-map", "[vout]", "-map", "[aout]",
           "-t", f"{total:.3f}", *NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *CLEAN, str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr[-1500:])
    print(out.name, f"{total:.1f} с, субтитров {len(subs)}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", default="wrong_twin")
    ap.add_argument("--concepts", default="1,2,3")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    S = load_series(a.series)
    prep(S)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for c in map(int, a.concepts.split(",")):
        build(c, out / f"1818_dramifly_c{c}_{S['key']}.mp4", S)
