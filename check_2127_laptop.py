"""Проверка ноутбука для 2127: есть ли playwright и Chrome/Edge для покадровой отрисовки (запускается через farm_jobs)."""
import sys, time, platform
print("python", sys.version.split()[0], platform.node(), flush=True)
try:
    import playwright
    from playwright.sync_api import sync_playwright
    print("playwright OK", flush=True)
    with sync_playwright() as p:
        for ch in ("chrome", "msedge", None):
            try:
                b = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                pg = b.new_page(viewport={"width": 1080, "height": 1920})
                pg.set_content("<div style='width:1080px;height:1920px;background:linear-gradient(#300,#000)'></div>")
                t = time.time()
                for _ in range(30):
                    pg.screenshot(type="jpeg", quality=90)
                print(ch or "chromium", "OK", b.version, f"{(time.time() - t) / 30 * 1000:.0f} мс/кадр", flush=True)
                b.close()
            except Exception as e:
                print(ch or "chromium", "НЕТ", str(e)[:120], flush=True)
except ImportError as e:
    print("playwright НЕТ", e, flush=True)
