#!/usr/bin/env python3
"""1660 Drops «websites that keep you inspired to make music» — свежие скрины сайтов (headless Edge, временный
профиль, куки НЕ принимаются — окна прячутся через JS). → downloads/night_1122/1660_shots/<site>_NN.png

Сайты: cratedrop, radiooooo, drops.game, Chrome Music Lab Song Maker, Learning Music (Ableton).
samplette — готовые скрины 20.11 (downloads/drops_1659/shots/samplette_*a.png).
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "downloads" / "night_1122" / "1660_shots"
HIDE = """(() => {
for (const el of document.querySelectorAll('div,section,aside,dialog,form')) {
  const t = (el.innerText || '').toLowerCase();
  const r = el.getBoundingClientRect();
  if (((t.includes('cookie') || t.includes('analytics') || t.includes('consent')) && t.length < 500 && r.width < 1300 && r.height < 500) ||
      (t.includes('finest musical collection') && t.length < 700) ||
      (t.includes('free week') && r.width < 600) ||
      (t.includes('sign up') && t.includes('password') && t.length < 700)) el.style.display = 'none';
}
for (const el of document.querySelectorAll('div')) {
  const s = getComputedStyle(el); const r = el.getBoundingClientRect();
  if ((s.position === 'fixed' || s.position === 'absolute') && r.width > 1000 && r.height > 600 &&
      s.backgroundColor.includes('rgba') && !el.querySelector('canvas,svg,img,video')) el.style.display = 'none';
}
})()"""
DECLINE = ("No thanks", "Reject all", "Reject All", "Decline", "Only necessary", "Necessary only", "Refuse", "Do not consent")


def decline(page) -> None:
    for label in DECLINE:
        try:
            b = page.get_by_role("button", name=label, exact=False).first
            if b.is_visible(timeout=300):
                b.click(timeout=1500)
                time.sleep(0.8)
                return
        except Exception:
            pass


def shot(page, name: str) -> None:
    time.sleep(0.6)
    try:
        page.evaluate(HIDE)
    except Exception:
        pass
    time.sleep(0.2)
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("  ", name, flush=True)


def go(page, url: str, wait: float = 6) -> None:
    page.goto(url, wait_until="load", timeout=60000)
    time.sleep(wait)
    decline(page)
    page.evaluate(HIDE)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])
        vps = ((1280, 800, "a"), (1440, 900, "b")) if not os.environ.get("CAP_VPS") else ((1366, 854, "c"), (1200, 750, "d"), (1536, 960, "e"))
        for vw, vh, tag in vps:
            ctx = b.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=2, locale="en-US")
            page = ctx.new_page()
            # --- drops.game ---
            if not only or "drops" in only:
                try:
                    go(page, "https://drops.game/", 7)
                    for i, y in enumerate((0, 760, 1500, 2300, 3100), 1):
                        page.evaluate(f"window.scrollTo(0, {y})")
                        time.sleep(1.4)
                        shot(page, f"drops_{tag}{i:02d}")
                except Exception as e:
                    print("   сбой drops", str(e).splitlines()[0][:150], flush=True)
            # --- cratedrop ---
            if not only or "cratedrop" in only:
                try:
                    go(page, "https://www.cratedrop.app", 7)
                    shot(page, f"cratedrop_{tag}01")
                    for lab in ("DIG", "Dig"):
                        try:
                            page.get_by_role("button", name=lab, exact=True).first.click(timeout=2500)
                            time.sleep(7)
                            break
                        except Exception:
                            pass
                    shot(page, f"cratedrop_{tag}02")
                    for i, crate in enumerate(("Boom Bap Source", "Africa Digs", "Dub Vault"), 3):
                        try:
                            page.get_by_text(crate, exact=True).first.click(timeout=2500)
                            time.sleep(6)
                            shot(page, f"cratedrop_{tag}{i:02d}")
                        except Exception as e:
                            print("   crate", crate, str(e).splitlines()[0][:100], flush=True)
                except Exception as e:
                    print("   сбой cratedrop", str(e).splitlines()[0][:150], flush=True)
            # --- Chrome Music Lab: Song Maker ---
            if not only or "songmaker" in only:
                try:
                    go(page, "https://musiclab.chromeexperiments.com/Song-Maker/", 8)
                    shot(page, f"songmaker_{tag}01")
                    # мелодия + бит: клики по сетке (мелодия — 14 строк в 14–70 % высоты, ударные — 2 строки 72–85 %)
                    import random
                    r = random.Random(1660 + vw)
                    pat = [10, 8, 6, 8, 10, 10, 10, 9, 8, 8, 8, 10, 12, 12, 11, 10]
                    pat = [x + r.choice((-1, 0, 0, 1)) for x in pat]
                    cols = 32
                    for c in range(cols):
                        x = vw * (c + 0.5) / cols
                        row = pat[c % 16] if c < 16 else pat[c % 16] - 2
                        page.mouse.click(x, vh * (0.14 + 0.56 * (row + 0.5) / 14)); time.sleep(0.04)
                        if c % 4 == 0:
                            page.mouse.click(x, vh * (0.14 + 0.56 * (row - 4 + 0.5) / 14)); time.sleep(0.04)
                        if c % 4 == 0:
                            page.mouse.click(x, vh * 0.815); time.sleep(0.04)
                        if c % 4 == 2:
                            page.mouse.click(x, vh * 0.755); time.sleep(0.04)
                    time.sleep(0.8)
                    shot(page, f"songmaker_{tag}02")
                except Exception as e:
                    print("   сбой songmaker", str(e).splitlines()[0][:150], flush=True)
            # --- Learning Music (Ableton) ---
            if not only or "learningmusic" in only:
                for i, u in enumerate(("https://learningmusic.ableton.com/",
                                       "https://learningmusic.ableton.com/make-beats/make-beats.html",
                                       "https://learningmusic.ableton.com/make-beats/tempo-and-genre.html",
                                       "https://learningmusic.ableton.com/chords/play-with-chords.html"), 1):
                    try:
                        go(page, u, 6)
                        try:                                   # окно согласия: «Close» = отказ (как пишет сам сайт)
                            page.get_by_role("button", name="Close", exact=True).first.click(timeout=2500)
                            time.sleep(1)
                        except Exception:
                            pass
                        shot(page, f"learningmusic_{tag}{i:02d}")
                    except Exception as e:
                        print("   сбой learningmusic", u, str(e).splitlines()[0][:120], flush=True)
            ctx.close()
        # --- radiooooo (вид карты — только при 1120×700, координаты стран из capture_drops_inspire3) ---
        if not only or "radiooooo" in only:
            ctx = b.new_context(viewport={"width": 1120, "height": 700}, device_scale_factor=2, locale="en-US")
            page = ctx.new_page()
            COUNTRY = {"uk": (515, 186), "italy": (683, 398), "spain": (482, 466), "germany": (650, 220),
                       "poland": (773, 186), "france": (549, 320)}
            DECADE_X = {"1930": 343, "1950": 467, "1960": 529, "1970": 591, "1980": 653, "1990": 715}
            try:
                go(page, "https://app.radiooooo.com", 9)
                shot(page, "radiooooo_c01")
                for i, (c, dec) in enumerate((("italy", "1960"), ("spain", "1970"), ("germany", "1980"),
                                              ("poland", "1950"), ("france", "1990"), ("uk", "1970")), 2):
                    page.mouse.click(*COUNTRY[c]); time.sleep(2.5)
                    page.keyboard.press("Escape"); page.evaluate(HIDE)
                    page.mouse.click(DECADE_X[dec], 549); time.sleep(4)
                    page.keyboard.press("Escape")
                    shot(page, f"radiooooo_c{i:02d}")
            except Exception as e:
                print("   сбой radiooooo", str(e).splitlines()[0][:150], flush=True)
            ctx.close()
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
