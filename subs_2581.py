#!/usr/bin/env python3
"""POST-2581 Nextale — субтитры, перепроверенные (юзер 23.12: «на субтитры смотрим сильно», клиент: «у нас были ошибки»).

Ошибки прошлой сдачи (2365): хвосты фраз отдельной строкой с заглавной («Dies.», «Blinking,»), «-wives!», звёздочки
от фильтра слов («k****», «c**»), бессмыслица после замен («a jerk fortune», «big hit»), опечатки SRT клиента («p sized»),
нет знаков препинания. Здесь:
  1) merged(ep): короткий хвост (≤ 2 слов, «-…») склеивается с прошлой строкой, если та не кончает предложение;
  2) текст каждой строки — вычитанный (output/_work/2581/subs/fixed.json, ключ «серия|начало»), сверен с речью по
     чистому голосу (whisper по demucs-вокалу) и с SRT клиента; рискованные слова заменены по смыслу, без «*»;
  3) final_lines(ep) — строки для ролика; проверка: ни одной «*», ни одного слова из ban_words.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
D = ROOT / "output" / "_work" / "2581" / "subs"
END = re.compile(r"[.?!…][\"')\]]*$")


def merged(lines: list[tuple]) -> list[list]:
    out: list[list] = []
    for a, b, s in lines:
        s = s.strip()
        if not s:
            continue
        if out:
            pa, pb, ps = out[-1]
            short = len(s.split()) <= 2 or s.startswith("-")
            if short and not END.search(ps) and a - pb <= 0.6 and len(ps) + len(s) <= 64:
                out[-1] = [pa, b, ps + ("" if s.startswith("-") else " ") + s]
                continue
        out.append([a, b, s])
    return out


_FIXED: dict | None = None
LAX = bool(__import__("os").environ.get("SF_LAX"))       # только для пробного прогона до вычитки


def fixed() -> dict:
    global _FIXED
    if _FIXED is None:
        p = D / "fixed.json"
        _FIXED = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return _FIXED


def key(ep: str, a: float) -> str:
    return f"{ep}|{a:.2f}"


_ASR: dict = {}


def asr_words(ep: str) -> list:
    if ep not in _ASR:
        p = D / f"asr_{ep}.json"
        _ASR[ep] = [w for w in json.loads(p.read_text(encoding="utf-8")) if w[0] is not None and w[1] is not None] if p.exists() else []
    return _ASR[ep]


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", w.lower().replace("’", "'"))


def timed_segments(ep: str, a: float, b: float, text: str) -> list[tuple[float, float, str]]:
    """Длинная строка (SRT клиента — несколько фраз одним куском) → фразы со временем слов из речи (whisper по голосу):
    раньше куски по ~34 знака шли по доле знаков и могли стоять не на своих словах."""
    toks = text.split()
    ws = [w for w in asr_words(ep) if w[1] > a - 0.4 and w[0] < b + 0.4]
    if len(toks) < 7 or len(ws) < 3:
        return [(a, b, text)]
    import difflib
    sm = difflib.SequenceMatcher(None, [_norm(t) for t in toks], [_norm(w[2]) for w in ws], autojunk=False)
    t0s: list = [None] * len(toks)
    t1s: list = [None] * len(toks)
    hit = 0
    for blk in sm.get_matching_blocks():
        for q in range(blk.size):
            t0s[blk.a + q], t1s[blk.a + q] = ws[blk.b + q][0], ws[blk.b + q][1]
            hit += 1
    if hit < 0.5 * len(toks):
        return [(a, b, text)]
    known = [i for i, v in enumerate(t0s) if v is not None]       # пропуски — между соседями
    for i in range(len(toks)):
        if t0s[i] is None:
            lo = max([k for k in known if k < i], default=None)
            hi = min([k for k in known if k > i], default=None)
            if lo is None:
                t0s[i] = t1s[i] = max(a, t0s[hi] - 0.25 * (hi - i))
            elif hi is None:
                t0s[i] = t1s[i] = min(b, t1s[lo] + 0.25 * (i - lo))
            else:
                f = (i - lo) / (hi - lo)
                t0s[i] = t1s[i] = t1s[lo] + (t0s[hi] - t1s[lo]) * f
    endp = lambda t: bool(re.search(r"[.?!…][\"')]*$", t))  # noqa: E731
    segs, cur = [], []
    for i, t in enumerate(toks):
        cur.append(i)
        ln = len(" ".join(toks[j] for j in cur))
        cut = endp(t) or (re.search(r"[,;:—]$", t) and ln >= 18)
        if not cut and ln >= 30:                                    # длинно без знака: режем, если фраза не кончается
            ahead = [j for j in range(i + 1, min(len(toks), i + 3))]   # через 1–2 слова (тогда берём их сюда)
            ends = next((j for j in ahead if endp(toks[j])), None)
            cut = ends is None or len(" ".join(toks[j] for j in cur + list(range(i + 1, ends + 1)))) > 50
        if cut and i + 1 < len(toks):
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    k = 0                                                           # крошечный кусок («Ha!», «running?») — к соседу
    while k < len(segs):
        txt = " ".join(toks[j] for j in segs[k])
        if len(txt) < 10 and len(segs) > 1:
            if k + 1 < len(segs) and len(" ".join(toks[j] for j in segs[k] + segs[k + 1])) <= 44:
                segs[k:k + 2] = [segs[k] + segs[k + 1]]
                continue
            if k > 0 and len(" ".join(toks[j] for j in segs[k - 1] + segs[k])) <= 44:
                segs[k - 1:k + 1] = [segs[k - 1] + segs[k]]
                continue
        k += 1
    out = []
    for k, sg in enumerate(segs):
        s0 = max(a - 0.3, t0s[sg[0]]) if not out else max(t0s[sg[0]], out[-1][1] + 0.02)
        s1 = t1s[sg[-1]]
        want = max(s1 + 0.2, s0 + 0.7)
        if k + 1 < len(segs):
            want = min(want, t0s[segs[k + 1][0]] - 0.02)
        s1 = max(want, s0 + 0.3)
        out.append((round(s0, 3), round(s1, 3), " ".join(toks[j] for j in sg)))
    return out


def final_lines(ep: str, raw: list[tuple], clean) -> list[tuple[float, float, str]]:
    """Строки для ролика: вычитанный текст (fixed.json); длинные — по фразам со временем слов. Строка без вычитки
    (на краю куска) — рискованные слова убираются (не «*»)."""
    from core.ban_words import risky
    out = []
    fx = fixed()
    for a, b, s in merged(raw):
        t = fx.get(key(ep, a))
        if t is None:
            t = clean(s)
            t = " ".join(w for w in t.split() if "*" not in w and not risky(re.sub(r"[^A-Za-z']", "", w)))
        if t == "":
            continue
        bad = [w for w in re.findall(r"[A-Za-z'*]+", t) if "*" in w or risky(w)]
        if bad and not LAX:
            raise AssertionError((ep, a, t, bad))
        out += timed_segments(ep, a, b, t) if len(t) > 40 else [(a, b, t)]
    out.sort(key=lambda x: x[0])                                   # без наложений: две строки сразу не показываем
    res: list[list] = []
    for a, b, t in out:
        if res and a < res[-1][1] - 0.01:
            res[-1][1] = max(res[-1][0] + 0.3, a - 0.02)
            a = max(a, res[-1][1] + 0.02)
        if b - a >= 0.25:
            res.append([a, b, t])
    return [tuple(x) for x in res]
