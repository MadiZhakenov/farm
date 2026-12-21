#!/usr/bin/env python3
"""Скачивает каталог Dramifly, оценивает сериалы локальной моделькой (Ollama qwen2.5).

Выход: output/_work/1818/catalog_scored.json — все сериалы + score (0–10) + причина.

  python fetch_dramifly_catalog.py               # полный прогон
  python fetch_dramifly_catalog.py --top 20      # вывести топ-20 по score
  python fetch_dramifly_catalog.py --skip-llm    # только каталог, без LLM-оценки
"""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output" / "_work" / "1818"
OUT.mkdir(parents=True, exist_ok=True)

CATALOG_URL = "https://api.mydramawave.com/v3/series/catalog"
HEADERS = {"Accept-Language": "en-US", "User-Agent": "Mozilla/5.0"}

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen2.5:27b"  # из memory: RTX 3070 — qwen2.5 27B Q3_K

SCORE_PROMPT = """\
You are a TikTok content strategist. Rate this drama series for viral short-clip potential on TikTok/Instagram for a US female audience (18–35).

Title: {title}
Synopsis: {synopsis}
Episodes: {episodes} | Views: {views}

Score 0–10 (10 = perfect viral hook potential). Consider:
- Forbidden romance / shocking twists / strong cliffhangers
- Clear single-sentence hook possibility
- Millennial/GenZ relatable tropes
- Avoid: slow family dramas, historical settings, no-romance plots

Reply JSON only: {{"score": <0-10>, "hook": "<one viral hook sentence>", "reason": "<15 words max>"}}"""


def fetch_catalog(lang: str = "en-US", page_size: int = 200) -> list[dict]:
    """Скачивает весь каталог постранично."""
    series = []
    page = 1
    while True:
        try:
            r = requests.get(CATALOG_URL, params={"language": lang, "page": page, "pageSize": page_size},
                             headers=HEADERS, timeout=15)
            r.raise_for_status()
            data = r.json()
            batch = data.get("data", {}).get("series", [])
            if not batch:
                break
            series.extend(batch)
            print(f"  стр {page}: +{len(batch)} = {len(series)}", flush=True)
            if len(batch) < page_size:
                break
            page += 1
            time.sleep(0.3)
        except Exception as e:
            print(f"  ошибка стр {page}: {e}")
            break

    # Если API не поддерживает пагинацию — берём из catalog_en.json
    if not series:
        f = OUT / "catalog_en.json"
        if f.exists():
            print("  API недоступен — читаю catalog_en.json")
            raw = json.loads(f.read_bytes().decode("utf-8", errors="replace"))
            series = raw.get("data", {}).get("series", [])

    return series


def score_llm(s: dict, model: str = OLLAMA_MODEL) -> dict:
    """Оценивает один сериал через Ollama."""
    prompt = SCORE_PROMPT.format(
        title=s["title"],
        synopsis=(s.get("synopsis") or "")[:400],
        episodes=s.get("episodeCount", "?"),
        views=s.get("viewsCount", 0),
    )
    try:
        r = requests.post(OLLAMA_URL, json={
            "model": model, "prompt": prompt,
            "stream": False, "options": {"temperature": 0.2, "num_predict": 120}
        }, timeout=120)
        text = r.json().get("response", "")
        # парсим JSON из ответа
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])
    except Exception as e:
        print(f"    LLM ошибка ({s['title'][:30]}): {e}")
    return {"score": -1, "hook": "", "reason": "error"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--model", default="qwen2.5:27b")
    ap.add_argument("--min-views", type=int, default=0, help="фильтр по просмотрам")
    a = ap.parse_args()

    # 1. Каталог
    scored_file = OUT / "catalog_scored.json"
    if scored_file.exists():
        print("Читаю существующий catalog_scored.json...")
        all_series = json.loads(scored_file.read_bytes().decode("utf-8", errors="replace"))
    else:
        print("Скачиваю каталог...")
        all_series = fetch_catalog()
        print(f"Всего сериалов: {len(all_series)}")
        # сохраняем без оценки
        scored_file.write_text(json.dumps(all_series, ensure_ascii=False, indent=2), encoding="utf-8")

    # Фильтр
    if a.min_views:
        all_series = [s for s in all_series if s.get("viewsCount", 0) >= a.min_views]
        print(f"После фильтра viewsCount≥{a.min_views}: {len(all_series)}")

    # 2. LLM-оценка
    if not a.skip_llm:
        # Оцениваем только те, у которых нет score
        to_score = [s for s in all_series if "score" not in s]
        print(f"Оцениваю {len(to_score)} сериалов через {OLLAMA_MODEL}...")
        for i, s in enumerate(to_score, 1):
            res = score_llm(s, model=a.model)
            s.update(res)
            if i % 10 == 0 or i == len(to_score):
                print(f"  {i}/{len(to_score)}: {s['title'][:40]} → score={s.get('score')}")
                scored_file.write_text(json.dumps(all_series, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(0.1)
        scored_file.write_text(json.dumps(all_series, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Сохранено: {scored_file}")

    # 3. Топ
    if a.top or not a.skip_llm:
        ranked = sorted([s for s in all_series if s.get("score", -1) >= 0],
                        key=lambda x: (x["score"], x.get("viewsCount", 0)), reverse=True)
        n = a.top or 20
        print(f"\n── Топ-{n} по score ──")
        for s in ranked[:n]:
            views = s.get("viewsCount", 0)
            print(f"  {s['score']:4.1f}  {s['title'][:45]:<45}  {views//1000:>6}K  {s.get('hook','')[:60]}")

    if not a.skip_llm:
        print(f"\nГотово. Файл: {scored_file}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
