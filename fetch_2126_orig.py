#!/usr/bin/env python3
"""2126 Bandle: оригинал песни для момента «You got it!» (юзер 09.12: «когда выходит — да вы угадали — чтобы сама
песня игралась… не драмы, а ориг»).

В записях игры после ответа песни с голосом нет (whisper по 12 с после каждой победы — пусто), поэтому берём
официальное 30-секундное превью оригинала (iTunes Search API) и ищем в нём строку с названием (припев) — whisper по
словам. Итог: downloads/2126/orig/<ключ>.m4a + downloads/2126/orig.json {title: {"file", "hook", "hook_words"}}.

  python fetch_2126_orig.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
D26 = ROOT / "downloads" / "2126"
OUT = D26 / "orig"
BAD = re.compile(r"\b(live|remix|karaoke|instrumental|acoustic|version|remaster(ed)? 20\d\d|cover|tribute|edit)\b", re.I)


def norm(s: str) -> str:
    s = re.sub(r"\(feat\.[^)]*\)|\[[^\]]*\]", "", s)
    return re.sub(r"[^a-z0-9 ]+", "", s.lower().replace("&", "and")).strip()


def search(title: str) -> dict | None:
    artist, track = [x.strip() for x in title.split(" - ", 1)]
    res = []
    for cc in ("US", "GB", "SE", "DE"):                 # в США части треков нет (Loreen, Sade, Muse)
        for term in (f"{artist} {re.sub(r'[(].*', '', track)}", re.sub(r"[(].*", "", track)):
            q = urllib.parse.urlencode({"term": term, "entity": "song", "limit": 25, "country": cc})
            res += json.load(urllib.request.urlopen("https://itunes.apple.com/search?" + q, timeout=30))["results"]
        if any(norm(artist).split()[0] in norm(r["artistName"]) for r in res):
            break
    na, nt = norm(artist).split()[0], norm(track)
    best, score = None, -1e9
    for r in res:
        if not r.get("previewUrl"):
            continue
        a, t = norm(r["artistName"]), norm(r["trackName"])
        sc = (5 if na in a else 0) + (6 if t == nt else 3 if (nt in t or t in nt) else 0) - (4 if BAD.search(r["trackName"]) else 0)             - (4 if ("feat" in r["trackName"].lower() and "feat" not in title.lower()) else 0)
        if sc > score:
            best, score = r, sc
    return best if best and score >= 8 else None


def key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", norm(title))[:60]


def fetch(title: str) -> tuple[str, Path | None, str]:
    dst = OUT / f"{key(title)}.m4a"
    if dst.exists():
        return title, dst, "кэш"
    r = search(title)
    if not r:
        return title, None, "не найдено"
    dst.write_bytes(urllib.request.urlopen(r["previewUrl"], timeout=60).read())
    return title, dst, f"{r['artistName']} — {r['trackName']}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    titles = sorted({t for t in json.loads((D26 / "titles.json").read_text(encoding="utf-8")).values() if " - " in t})
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(fetch, titles))
    for t, p, how in got:
        print(f"{t[:50]:50s} → {how}")
    import torch
    from transformers import pipeline
    asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", torch_dtype=torch.float16,
                   device="cuda:0")
    out = {}
    for t, p, _ in got:
        if not p:
            continue
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True).stdout
        x = np.frombuffer(raw, np.float32).copy()
        r = asr({"raw": x, "sampling_rate": 16000}, return_timestamps="word", chunk_length_s=30,
                generate_kwargs={"language": "en", "task": "transcribe"})
        ws = [(norm(c["text"]), c["timestamp"][0] or 0.0) for c in r["chunks"]]
        tw = [w for w in norm(t.split(" - ", 1)[1]).split() if len(w) > 2 or w.isdigit()][:2]
        hook = None
        for i, (w, a) in enumerate(ws):
            if tw and tw[0] in w and (len(tw) == 1 or any(tw[1] in ws[j][0] for j in range(i + 1, min(i + 4, len(ws))))):
                hook = a
                break
        # громкость по секундам: запасной вариант — самый плотный кусок со словами
        sec = [float(np.sqrt((x[i * 16000:(i + 1) * 16000] ** 2).mean() + 1e-12)) for i in range(len(x) // 16000)]
        out[t] = dict(file=str(p.relative_to(ROOT)), hook=hook, dur=round(len(x) / 16000, 2),
                      words=" ".join(f"{w}[{a:.1f}]" for w, a in ws)[:400], loud=[round(20 * np.log10(s), 1) for s in sec])
        print(f"{t[:44]:44s} hook={hook} | {out[t]['words'][:150]}", flush=True)
        torch.cuda.empty_cache()
    (D26 / "orig.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
