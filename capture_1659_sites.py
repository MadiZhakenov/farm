#!/usr/bin/env python3
"""1659 Drops ear — крупные скрины сайтов (headless Edge, временный профиль, cookies не принимаем).
musicmap: карта = SVG; окно согласия скрываем, скрытые слои карты показываем, viewBox ставим на участок с названиями
жанров → крупные чёткие фрагменты 4:3 (ТЗ: «чтобы были видны названия и связи»).
samplette: отказ от cookies → трек + открытая панель Filters (несколько загрузок = разные треки).
→ downloads/drops_1659/shots/{musicmap,samplette}_NN.png

  .venv/Scripts/python.exe capture_1659_sites.py [musicmap N] [samplette N]
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent / "downloads" / "drops_1659" / "shots"
SHOW = ["bi-annual-lines", "supergenre-otherworld-areas", "supergenre-titles", "decades-text", "connection-lines",
        "star-nodes", "genres", "music-groups", "decades-lines", "disconnected-lines-letters"]
DECLINE = ("Reject", "Reject all", "Reject All", "Decline", "Do not consent", "Only necessary", "Necessary only", "Deny", "Refuse")


def decline(page) -> None:
    for label in DECLINE:
        try:
            b = page.get_by_role("button", name=label, exact=False).first
            if b.is_visible(timeout=300):
                b.click(timeout=1500)
                time.sleep(1)
                return
        except Exception:
            pass


def musicmap(ctx, n: int) -> None:
    page = ctx.new_page()
    page.goto("https://musicmap.info/", wait_until="load", timeout=90000)
    time.sleep(8)
    page.evaluate("""(show) => {
      for (const id of show) { const g = document.getElementById(id); if (g) { g.style.opacity = 1; g.style.display = 'inline'; } }
      for (const s of ['#fullscreen-overlay','[class*="cookie"]','[id*="cookie"]','[class*="consent"]','.fc-consent-root','iframe'])
        document.querySelectorAll(s).forEach(e => e.style.setProperty('display','none','important'));
      // только карта на весь экран: прячем всё, кроме двух svg карты
      const m = document.getElementById('musicmap'), bg = document.getElementById('background');
      for (const el of [bg, m]) { el.style.position = 'fixed'; el.style.left = '0'; el.style.top = '0';
        el.style.width = '100vw'; el.style.height = '100vh'; el.style.zIndex = el === m ? 100001 : 100000; }
      const vp = document.getElementById('viewport'); vp.setAttribute('transform', 'matrix(1,0,0,1,0,0)');
      vp.style.transform = 'none';
      // окно cookies, боковое меню, кнопки соцсетей и зума — всё, что поверх карты и не содержит её
      for (const el of document.querySelectorAll('body *')) {
        if (el === m || el === bg || m.contains(el) || bg.contains(el) || el.contains(m) || el.contains(bg)) continue;
        const p = getComputedStyle(el).position;
        if (p === 'fixed' || p === 'absolute' || p === 'sticky') el.style.setProperty('display', 'none', 'important');
      }
    }""", SHOW)
    time.sleep(1)
    # участки с названиями жанров: центры подписей жанров (их рамки в координатах карты)
    boxes = page.evaluate("""() => { const m = document.getElementById('musicmap');
        m.setAttribute('viewBox', '0 0 3460 1950'); const inv = m.getScreenCTM().inverse();
        return [...document.querySelectorAll('#genres text')].map(t => { const r = t.getBoundingClientRect();
          const p = new DOMPoint(r.x + r.width / 2, r.y + r.height / 2).matrixTransform(inv);
          return [p.x, p.y, t.textContent]; }); }""")
    xs = sorted(b[0] for b in boxes)
    print("x подписей:", int(xs[0]), int(xs[len(xs) // 2]), int(xs[-1]), flush=True)
    print("подписей жанров:", len(boxes), flush=True)
    rng = random.Random(1659)
    vw, vh = page.viewport_size["width"], page.viewport_size["height"]
    used: list = []
    k = 0
    for _ in range(n * 20):
        if k >= n:
            break
        cx, cy, _t = rng.choice(boxes)
        w = rng.uniform(220, 330)          # подписи жанров ~4 ед. → на слайде ≥ 15 px
        h = w * vh / vw
        x0, y0 = min(max(cx - w * rng.uniform(0.3, 0.7), 0), 3460 - w), min(max(cy - h * rng.uniform(0.3, 0.7), 0), 1950 - h)
        # сколько подписей в кадре — нужен «крупный фрагмент с названиями», не пустота
        inside = sum(1 for bx, by, _ in boxes if x0 + 20 < bx < x0 + w - 20 and y0 + 20 < by < y0 + h - 20)
        if inside < 4 or any(abs(x0 - a) < w * 0.35 and abs(y0 - b) < h * 0.35 for a, b in used):
            continue
        used.append((x0, y0))
        page.evaluate("""([x, y, w, h]) => { for (const id of ['musicmap', 'background'])
            document.getElementById(id).setAttribute('viewBox', `${x} ${y} ${w} ${h}`); }""", [x0, y0, w, h])
        time.sleep(0.8)
        k += 1
        page.screenshot(path=str(OUT / f"musicmap_{k:02d}.png"))
        print(f"  musicmap_{k:02d}  {int(x0)},{int(y0)} w{int(w)}  подписей {inside}", flush=True)
    page.close()


def samplette(ctx, n: int) -> None:
    page = ctx.new_page()
    page.set_viewport_size({"width": 1060, "height": 640})
    for k in range(1, n + 1):
        try:
            page.goto("https://samplette.io/", wait_until="load", timeout=60000)
            time.sleep(6)
            decline(page)
            time.sleep(4)
            for s in ['iframe[src*="ads"]', '[class*="cookie"]', '[id*="cookie"]', '[class*="consent"]', '.fc-consent-root']:
                page.evaluate(f"document.querySelectorAll('{s}').forEach(e => e.style.setProperty('display','none','important'))")
            page.screenshot(path=str(OUT / f"samplette_{k:02d}a.png"))
            try:
                page.locator("button.btn-filter[title='Filters']").first.click(timeout=3000)
                time.sleep(1.5)
                page.screenshot(path=str(OUT / f"samplette_{k:02d}f.png"))
            except Exception as e:
                print("   нет кнопки Filters:", str(e).splitlines()[0][:100], flush=True)
            print(f"  samplette_{k:02d}", flush=True)
        except Exception as e:
            print("   сбой samplette", str(e).splitlines()[0][:140], flush=True)
    page.close()


WHO = ["https://www.whosampled.com/Daft-Punk/Harder,-Better,-Faster,-Stronger/",
       "https://www.whosampled.com/Kanye-West/Stronger/",
       "https://www.whosampled.com/Vanilla-Ice/Ice-Ice-Baby/",
       "https://www.whosampled.com/Coolio/Gangsta%27s-Paradise/",
       "https://www.whosampled.com/Eminem/Stan/",
       "https://www.whosampled.com/The-Verve/Bitter-Sweet-Symphony/",
       "https://www.whosampled.com/Kanye-West/Gold-Digger/",
       "https://www.whosampled.com/Beyonc%C3%A9/Crazy-in-Love/"]


def whosampled(ctx, n: int) -> None:
    """Страница трека: шапка трека + блок «Contains samples of» (видно оригинальный сэмпл)."""
    k = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    for url in WHO[k:n]:
        try:
            page = ctx.new_page()
            page.set_viewport_size({"width": 1060, "height": 800})
            page.goto(url, wait_until="load", timeout=60000)
            time.sleep(6)
            decline(page)
            t = page.title()
            if "moment" in t.lower() or "attention" in t.lower() or "cloudflare" in t.lower():
                print("   проверка Cloudflare:", t, flush=True)
                time.sleep(12)
            for s in ['iframe', 'ins', '[id*="google_ads"]', '[class*="adsbygoogle"]', '[class*="cookie"]', '[id*="cookie"]',
                      '[class*="consent"]', '#onetrust-banner-sdk', '.fc-consent-root']:
                page.evaluate(f"document.querySelectorAll('{s}').forEach(e => e.style.setProperty('display','none','important'))")
            k += 1
            page.screenshot(path=str(OUT / f"whosampled_{k:02d}a.png"))
            try:
                el = page.get_by_text("Contains sample", exact=False).first
                el.scroll_into_view_if_needed(timeout=3000)
                page.evaluate("window.scrollBy(0, -120)")
                time.sleep(1)
                page.screenshot(path=str(OUT / f"whosampled_{k:02d}b.png"))
            except Exception as e:
                print("   нет блока сэмплов:", str(e).splitlines()[0][:90], flush=True)
            print(f"  whosampled_{k:02d}  {page.title()[:60]}", flush=True)
            page.close()
        except Exception as e:
            print("   сбой whosampled", str(e).splitlines()[0][:140], flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    OUT.mkdir(parents=True, exist_ok=True)
    a = sys.argv[1:]
    todo = {a[i]: int(a[i + 1]) for i in range(0, min(len(a), 2 if "whosampled" in a else len(a)), 2)} if a else {"musicmap": 40, "samplette": 8}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless="whosampled" not in todo)
        ctx = b.new_context(viewport={"width": 1200, "height": 900}, device_scale_factor=2, locale="en-US")
        if "musicmap" in todo:
            musicmap(ctx, todo["musicmap"])
        if "samplette" in todo:
            samplette(ctx, todo["samplette"])
        if "whosampled" in todo:
            whosampled(ctx, todo["whosampled"])
        b.close()
    print(json.dumps({k: len(list(OUT.glob(f"{k}_*.png"))) for k in todo}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
