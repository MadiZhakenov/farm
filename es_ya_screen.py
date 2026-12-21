"""Яндекс «ES YA»: чистый экран поиска с ответом ИИ в оформлении исходника (тёмная тема, шрифт YS), без рекламы и акций.

Текст ответа — настоящий (собран во встроенном браузере), интерфейс рисуем сами: строка поиска с красной «Я»,
вкладки «Алиса AI · Поиск · Картинки · Видео · Карты», карточка «Быстрый ответ ИИ», источники, обычная выдача.
  python es_ya_screen.py <answer.json> <out.png> [--typed N]   (экран 964×1690 — место экрана телефона в кадре исходника)
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FONTS = ROOT / "fonts" / "ys_yandex"


def _f(name: str) -> str:
    import base64
    return "data:font/woff2;base64," + base64.b64encode((FONTS / name).read_bytes()).decode()


W, H = 964, 1690

CSS = f"""
@font-face {{ font-family: YST; src: url('{_f("4_text-regular.woff2")}'); font-weight: 400; }}
@font-face {{ font-family: YST; src: url('{_f("4_text-medium.woff2")}'); font-weight: 500; }}
@font-face {{ font-family: YST; src: url('{_f("4_text-bold.woff2")}'); font-weight: 700; }}
@font-face {{ font-family: YSD; src: url('{_f("4_display-bold.woff2")}'); font-weight: 700; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ width: {W}px; height: {H}px; background: #000; font-family: YST; color: #ececee; overflow: hidden; }}
.head {{ background: #161518; border-radius: 0 0 44px 44px; padding: 14px 37px 26px; }}
.bar {{ height: 137px; border: 3px solid #3d3c41; border-radius: 70px; background: #1c1b1f; display: flex; align-items: center;
        padding: 0 12px; }}
.ya {{ width: 110px; height: 110px; border-radius: 50%; background: #fc3f1d; color: #fff; font: 700 76px YSD;
       display: flex; align-items: center; justify-content: center; padding-top: 4px; flex: none; }}
.q {{ flex: 1; font-size: 45px; color: #f4f4f6; margin-left: 30px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.q .cur {{ display: inline-block; width: 3px; height: 50px; background: #fc3f1d; vertical-align: -8px; margin-left: 2px; }}
.x {{ width: 64px; height: 64px; position: relative; margin: 0 22px; flex: none; }}
.x::before, .x::after {{ content: ''; position: absolute; left: 30px; top: 2px; width: 4px; height: 60px; background: #8e8e93; }}
.x::before {{ transform: rotate(45deg); }} .x::after {{ transform: rotate(-45deg); }}
.sep {{ width: 3px; height: 52px; background: #3d3c41; margin-right: 18px; flex: none; }}
.av {{ width: 110px; height: 110px; border-radius: 50%; background: #2f2e33; flex: none; position: relative; overflow: hidden; }}
.av::before {{ content: ''; position: absolute; left: 36px; top: 22px; width: 38px; height: 38px; border-radius: 50%; background: #7d7c82; }}
.av::after {{ content: ''; position: absolute; left: 22px; top: 66px; width: 66px; height: 60px; border-radius: 33px 33px 0 0; background: #7d7c82; }}
.tabs {{ display: flex; gap: 4px; margin-top: 22px; font-size: 37px; color: #8e8e93; align-items: center; }}
.tabs span {{ padding: 15px 25px; border-radius: 44px; white-space: nowrap; }}
.tabs .on {{ background: #2b2a2f; color: #fff; font-weight: 500; }}
.card {{ background: #161518; border-radius: 44px; margin-top: 18px; padding: 40px 37px 46px; position: relative; }}
.ttl {{ font-size: 38px; color: #8e8e93; font-weight: 500; display: flex; justify-content: space-between; }}
.dots {{ width: 8px; height: 40px; background: radial-gradient(circle, #8e8e93 3.5px, transparent 4px) 0 0 / 8px 14px repeat-y; margin-top: 4px; }}
.ans {{ margin-top: 34px; font-size: 40px; line-height: 56px; color: #dededf; max-height: var(--mh, 760px); overflow: hidden; position: relative; }}
.ans::after {{ content: ''; position: absolute; left: 0; right: 0; bottom: 0; height: 120px; background: linear-gradient(rgba(22,21,24,0), #161518); }}
.ans b {{ color: #fff; font-weight: 700; }}
.ans p + p, .ans ul {{ margin-top: 26px; }}
.ans li {{ list-style: none; padding-left: 52px; position: relative; margin-top: 18px; }}
.ans li::before {{ content: '—'; position: absolute; left: 0; color: #fff; }}
.chips {{ display: flex; gap: 14px; margin-top: 24px; flex-wrap: nowrap; overflow: hidden; }}
.chip {{ display: flex; align-items: center; gap: 12px; background: #262529; border-radius: 40px; padding: 12px 24px 12px 14px;
         font-size: 34px; color: #c9c9cd; white-space: nowrap; }}
.fav {{ width: 44px; height: 44px; border-radius: 50%; color: #fff; font: 700 26px YST; display: flex; align-items: center;
        justify-content: center; }}
.more {{ position: absolute; left: 50%; top: var(--mt, 820px); transform: translateX(-50%); width: 200px; height: 88px; border-radius: 44px;
         background: #2b2a2f; border: 3px solid #3d3c41; display: flex; align-items: center; justify-content: center; }}
.more::before {{ content: ''; width: 26px; height: 26px; border-right: 5px solid #fff; border-bottom: 5px solid #fff;
                 transform: rotate(45deg); margin-top: -14px; }}
.fade {{ position: absolute; left: 0; right: 0; bottom: 0; height: 190px; border-radius: 0 0 44px 44px;
         background: linear-gradient(rgba(22,21,24,0), #161518 70%); }}
.res {{ background: #161518; border-radius: 44px; margin-top: 70px; padding: 40px 37px; }}
.res .t {{ font-size: 50px; line-height: 60px; color: #8ab8f5; font-weight: 700; }}
.res .u {{ font-size: 36px; color: #c9c9cd; margin-top: 16px; }}
.res .s {{ font-size: 38px; line-height: 54px; color: #c9c9cd; margin-top: 16px; }}
"""
FAV = ["#2f6fe4", "#16a34a", "#e11d48", "#9333ea", "#ea580c", "#0891b2"]


def page(a: dict, typed: int | None = None) -> str:
    q = a["q"] if typed is None else a["q"][:typed]
    cur = '<span class="cur"></span>' if typed is not None else ""
    if a.get("blocks"):  # формат сборщика из встроенного браузера: p / li / ol / h
        body, lst = "", None
        for bl in a["blocks"]:
            kind = bl["t"] if bl["t"] in ("li", "ol") else None
            if kind != lst:
                body += ("</ul>" if lst else "") + ("<ul>" if kind else "")
                lst = kind
            body += f"<li>{bl['h']}</li>" if kind else (f"<p><b>{bl['h']}</b></p>" if bl["t"] == "h" else f"<p>{bl['h']}</p>")
        body += "</ul>" if lst else ""
    else:
        body = "".join(f"<p>{x}</p>" for x in a.get("intro", []))
        if a.get("items"):
            body += "<ul>" + "".join(f"<li>{x}</li>" for x in a["items"]) + "</ul>"
    a = dict(a, src=[s for s in a.get("src", []) if not s.endswith(".kz")])
    if not a.get("result") and a.get("org"):
        a["result"] = a["org"][0]
    chips = "".join(f'<div class="chip"><div class="fav" style="background:{FAV[i % len(FAV)]}">{html.escape(s[0].upper())}</div>'
                    f"{html.escape(s)}</div>" for i, s in enumerate(a.get("src", [])[:3]))
    res = a.get("result")
    res_html = (f'<div class="res"><div class="t">{html.escape(res["t"])}</div><div class="u">{html.escape(res["u"])}</div>'
                f'<div class="s">{html.escape(res["s"])}</div></div>') if res else ""
    ans = "" if typed is not None else f"""
<div class="card"><div class="ttl"><span>Быстрый ответ ИИ</span><span class="dots"></span></div>
<div class="ans">{body}</div><div class="chips">{chips}</div><div class="more"></div></div>{res_html}"""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="head"><div class="bar"><div class="ya">Я</div><div class="q">{html.escape(q)}{cur}</div><div class="x"></div>
<div class="sep"></div><div class="av"></div></div>
<div class="tabs"><span>Алиса AI</span><span class="on">Поиск</span><span>Картинки</span><span>Видео</span><span>Карты</span></div></div>
{ans}</body></html>"""


def render(a: dict, out: Path, typed: int | None = None) -> Path:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        pg.set_content(page(a, typed), wait_until="load")
        pg.evaluate("document.fonts.ready")
        pg.evaluate("""() => { const a = document.querySelector('.ans'), m = document.querySelector('.more');
            if (a && m) m.style.top = (a.offsetTop + a.offsetHeight - 44) + 'px'; }""")
        pg.wait_for_timeout(200)
        pg.screenshot(path=str(out))
        b.close()
    return out


if __name__ == "__main__":
    a = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    typed = int(sys.argv[sys.argv.index("--typed") + 1]) if "--typed" in sys.argv else None
    print(render(a, Path(sys.argv[2]), typed))
