"""Яндекс «ES YA»: кадры экрана телефона по состояниям (тёмная тема ya.ru, шрифт YS), без рекламы и акций.

Экран 964×2088 (iPhone, как в исходнике). Одна страница, состояния переключаются JS-ом, снимки подряд:
  home → input_<n> (набор вопроса, клавиатура, нажатая клавиша) → find (нажата «Найти») → loading («Готовлю ответ…»)
  → ans_<k> (ответ появляется по словам) → full (ответ целиком + источники + ссылка из выдачи).
Текст ответа — настоящий, из es_ya_answers.json (сборщик во встроенном браузере).
  python es_ya_phone.py <answers.json> <idx> <outdir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import es_ya_screen as S

SW, SH = 964, 2088
KB_ROWS = ["йцукенгшщзх", "фывапролджэ", "ячсмитьбю"]

CSS = S.CSS.replace(f"width: {S.W}px; height: {S.H}px;", f"width: {SW}px; height: {SH}px;") + """
.status { height: 150px; display: flex; align-items: center; justify-content: space-between; padding: 22px 86px 0 104px;
          font: 600 50px -apple-system, 'SF Pro Text', 'Segoe UI', sans-serif; color: #fff; }
.status .ic { display: flex; gap: 14px; align-items: center; }
.sig { display: flex; gap: 5px; align-items: flex-end; height: 34px; } .sig i { width: 8px; background: #fff; border-radius: 2px; display: block; }
.bat { width: 68px; height: 32px; border-radius: 10px; border: 3px solid rgba(255,255,255,.45); padding: 3px; position: relative; }
.bat::before { content: ''; display: block; height: 100%; width: 100%; background: #fff; border-radius: 5px; }
.bat::after { content: ''; position: absolute; right: -9px; top: 9px; width: 4px; height: 12px; background: rgba(255,255,255,.45); border-radius: 0 3px 3px 0; }
.wifi { width: 46px; height: 34px; background: radial-gradient(circle at 50% 100%, #fff 6px, transparent 7px),
        radial-gradient(circle at 50% 100%, transparent 14px, #fff 15px, #fff 21px, transparent 22px),
        radial-gradient(circle at 50% 100%, transparent 27px, #fff 28px, #fff 34px, transparent 35px);
        clip-path: polygon(0 0, 100% 0, 50% 100%); }
#home { position: absolute; left: 0; right: 0; top: 150px; bottom: 0; display: flex; flex-direction: column; align-items: center; }
#home .logo { margin-top: 520px; font: 700 210px YSD; color: #fff; letter-spacing: -6px; }
#home .logo span { color: #fc3f1d; }
#home .hbar { margin-top: 70px; width: 880px; height: 150px; border-radius: 75px; background: #1c1b1f; border: 4px solid #fc3f1d;
              display: flex; align-items: center; padding: 0 16px; font-size: 46px; color: #8e8e93; }
#home .hbar .ya { margin-right: 34px; }
#home .tiles { margin-top: 90px; display: flex; gap: 46px; }
#home .tiles div { width: 150px; text-align: center; font-size: 30px; color: #8e8e93; }
#home .tiles div::before { content: ''; display: block; width: 130px; height: 130px; margin: 0 auto 16px; border-radius: 40px; background: #1f1e22; }
#inp { position: absolute; left: 0; right: 0; top: 150px; bottom: 0; display: none; background: #0a0a0a; }
#inp .ih { display: flex; align-items: flex-start; padding: 36px 30px 40px 30px; gap: 22px; background: #161518; }
#inp .back { width: 56px; height: 96px; flex: none; position: relative; }
#inp .back::before { content: ''; position: absolute; left: 6px; top: 46px; width: 46px; height: 5px; border-radius: 3px; background: #fff; }
#inp .back::after { content: ''; position: absolute; left: 9px; top: 35px; width: 24px; height: 24px; border-left: 5px solid #fff; border-bottom: 5px solid #fff; border-radius: 2px; transform: rotate(45deg); }
#inp .field { flex: 1; font-size: 40px; line-height: 46px; color: #fff; padding-top: 25px; word-break: break-word; }
#inp .field .cur { display: inline-block; width: 4px; height: 46px; background: #446ebc; vertical-align: -10px; margin-left: 2px; border-radius: 2px; }
#inp .field .ph { color: #8e8e93; }
#inp .clr { width: 54px; height: 54px; border-radius: 50%; background: #5a595e; flex: none; margin-top: 21px; position: relative; }
#inp .clr::before, #inp .clr::after { content: ''; position: absolute; left: 25px; top: 13px; width: 4px; height: 28px; background: #161518; }
#inp .clr::before { transform: rotate(45deg); } #inp .clr::after { transform: rotate(-45deg); }
#inp .go { flex: none; height: 96px; padding: 0 38px; border-radius: 28px; background: #201f22; color: #e6e6ea; font-size: 42px; font-weight: 400;
           display: flex; align-items: center; transition: none; }
#inp .go.on { background: #fc3f1d; transform: scale(.94); }
#inp .sug { margin: 30px 30px 0; background: #161518; border-radius: 36px; padding: 34px 36px 34px 110px; position: relative; display: none; }
#inp .sug::before { content: ''; position: absolute; left: 36px; top: 46px; width: 36px; height: 36px; border-radius: 50%; border: 5px solid #8e8e93; }
#inp .sug .s1 { font-size: 40px; line-height: 52px; color: #fff; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
#inp .sug .s2 { font-size: 34px; color: #8e8e93; margin-top: 8px; }
#kb { position: absolute; left: 0; right: 0; bottom: 0; height: 720px; background: #2c2c2e; padding: 26px 8px 0; }
#kb .row { display: flex; justify-content: center; gap: 10px; margin-bottom: 26px; }
#kb .k { width: 78px; height: 118px; border-radius: 14px; background: #6b6b6e; color: #fff; font-size: 54px; display: flex; align-items: center;
         justify-content: center; position: relative; box-shadow: 0 3px 0 #111; }
#kb .k.sp { background: #47474a; }
#kb .k.on { background: #9a9a9e; }
#kb .k.on::after { content: attr(data-c); position: absolute; bottom: 70px; left: 50%; transform: translateX(-50%); width: 130px; height: 170px;
                   border-radius: 24px; background: #8a8a8e; font-size: 84px; display: flex; align-items: flex-start; justify-content: center; padding-top: 20px;
                   box-shadow: 0 6px 18px rgba(0,0,0,.5); }
#sbar { position: absolute; left: 52px; right: 52px; top: 178px; height: 124px; border-radius: 62px; background: #2f2e33;
        display: none; align-items: center; justify-content: center; font-size: 44px; color: #fff; overflow: hidden; }
#sbar .aa { position: absolute; left: 44px; color: #c9c9cd; font-size: 40px; } #sbar .rl { position: absolute; right: 44px; color: #c9c9cd; font-size: 52px; }
#sbar .pr { position: absolute; left: 0; bottom: 0; height: 7px; background: #0a84ff; }
#serp { position: absolute; left: 0; right: 0; top: 150px; bottom: 0; display: none; }
.prep { display: inline-flex; align-items: center; gap: 18px; margin-top: 34px; background: #262529; border-radius: 40px; padding: 16px 30px;
        font-size: 36px; color: #c9c9cd; }
.prep i { width: 30px; height: 30px; border-radius: 50%; border: 5px solid #8e8e93; border-top-color: #fc3f1d; display: block; }
.ans { max-height: 1240px; }
.ans ol { counter-reset: n; margin-top: 26px; } .ans ol li { list-style: none; padding-left: 52px; position: relative; margin-top: 18px; counter-increment: n; }
.ans ol li::before { content: counter(n) '.'; position: absolute; left: 0; color: #fff; font-weight: 500; }
"""


def kb_html() -> str:
    def row(chars, pre="", post=""):
        return '<div class="row">' + pre + "".join(f'<div class="k" data-c="{c}">{c}</div>' for c in chars) + post + "</div>"
    return ('<div id="kb">' + row(KB_ROWS[0]) + row(KB_ROWS[1])
            + row(KB_ROWS[2], '<div class="k sp" style="width:118px">⇧</div>', '<div class="k sp" style="width:118px">⌫</div>')
            + '<div class="row"><div class="k sp" style="width:190px;font-size:42px">123</div><div class="k sp" style="width:110px;font-size:42px">🌐</div>'
              '<div class="k" data-c=" " style="width:410px;font-size:40px">Пробел</div>'
              '<div class="k sp" style="width:190px;font-size:40px;background:#fc3f1d">Найти</div></div>'
            '<div style="position:absolute;left:50%;bottom:22px;width:300px;height:12px;margin-left:-150px;border-radius:6px;background:#fff"></div></div>')


PAGE = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body style="position:relative">
<div class="status"><span>09:41</span><span class="ic"><span class="sig"><i style="height:12px"></i><i style="height:18px"></i>
<i style="height:25px"></i><i style="height:32px"></i></span><span class="wifi"></span><span class="bat"></span></span></div>
<div id="home"><div class="logo"><span>Я</span>ндекс</div><div class="hbar"><div class="ya">Я</div>Найдётся всё</div>
<div class="tiles"><div>Алиса AI</div><div>Картинки</div><div>Карты</div><div>Погода</div></div></div>
<div id="inp"><div class="ih"><div class="back"></div><div class="field"></div><div class="clr"></div><div class="go">Найти</div></div>
<div class="sug"><div class="s1"></div><div class="s2">Разобраться вместе с Алисой AI</div></div>{kb_html()}</div>
<div id="serp"></div><div id="sbar"><span class="aa">аА</span>ya.ru<span class="rl">↻</span><div class="pr"></div></div>
</body></html>"""

JS = r"""
window.esc = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;');
const FAV = ["#2f6fe4", "#16a34a", "#e11d48", "#9333ea", "#ea580c", "#0891b2"];
window.show = id => { document.body.style.background = ''; ['home','inp','serp'].forEach(x => document.getElementById(x).style.display = x === id ? 'block' : 'none'); const s = document.getElementById('sbar'); if (s) s.style.display = 'none'; };
window.stHome = () => { show('home'); document.getElementById('home').style.display = 'flex'; document.getElementById('sbar').style.display = 'none'; };
window.stSafari = p => { show(p < 1 ? 'none' : 'home'); if (p >= 1) document.getElementById('home').style.display = 'flex';
  const s = document.getElementById('sbar'); s.style.display = 'flex'; s.querySelector('.pr').style.width = (p < 1 ? p * 100 : 0) + '%'; };
window.stInput = (t, key, go) => {
  show('inp'); document.body.style.background = '#161518';
  document.querySelector('#inp .field').innerHTML = t ? esc(t) + '<span class="cur"></span>' : '<span class="cur"></span><span class="ph">Найдётся всё</span>';
  const sg = document.querySelector('#inp .sug'); sg.style.display = t.length > 2 ? 'block' : 'none';
  document.querySelector('#inp .s1').textContent = t;
  document.querySelectorAll('#kb .k').forEach(k => k.classList.toggle('on', key !== null && k.dataset.c === key));
  document.querySelector('#inp .go').classList.toggle('on', !!go);
};
const head = q => `<div class="head"><div class="bar"><div class="ya">Я</div><div class="q">${esc(q)}</div><div class="x"></div>
<div class="sep"></div><div class="av"></div></div><div class="tabs"><span>Алиса AI</span><span class="on">Поиск</span><span>Картинки</span>
<span>Видео</span><span>Карты</span></div></div>`;
window.stLoading = q => { show('serp'); document.getElementById('serp').innerHTML = head(q) +
  `<div class="card"><div class="ttl"><span>Быстрый ответ ИИ</span><span class="dots"></span></div><div class="prep"><i></i>Готовлю ответ…</div></div>`; };
const trunc = (h, n) => { // первые n слов html (только <b>), теги закрываем
  const tok = h.match(/<\/?b>|\s+|[^\s<]+/g) || []; let out = '', w = 0, open = false;
  for (const t of tok) { if (t === '<b>') { open = true; out += t; continue; } if (t === '</b>') { open = false; out += t; continue; }
    if (/^\s+$/.test(t)) { out += ' '; continue; } if (w >= n) break; out += t; w++; }
  return [out + (open ? '</b>' : ''), w]; };
window.words = a => a.blocks.reduce((s, b) => s + (b.h.replace(/<[^>]+>/g, '').match(/\S+/g) || []).length, 0);
window.stAnswer = (a, n, full) => {
  show('serp'); let body = '', lst = null, left = n;
  for (const b of a.blocks) {
    if (left <= 0) break;
    const [h, w] = trunc(b.h, left); left -= w;
    const kind = b.t === 'ol' ? 'ol' : (b.t === 'li' ? 'ul' : null);
    if (kind !== lst) { body += (lst ? `</${lst}>` : '') + (kind ? `<${kind}>` : ''); lst = kind; }
    body += kind ? `<li>${h}</li>` : (b.t === 'h' ? `<p><b>${h}</b></p>` : `<p>${h}</p>`);
  }
  body += lst ? `</${lst}>` : '';
  const src = (a.chipsUse || []).slice(0, 3);
  const chips = full ? src.map((s, i) => `<div class="chip"><div class="fav" style="background:${FAV[i % 6]}">${esc(s[0].toUpperCase())}</div>${esc(s)}</div>`).join('') : '';
  const o = full && a.orgUse ? `<div class="res"><div class="t">${esc(a.orgUse.t)}</div><div class="u">${esc(a.orgUse.u)}</div><div class="s">${esc(a.orgUse.s)}</div></div>` : '';
  document.getElementById('serp').innerHTML = head(a.q) + `<div class="card"><div class="ttl"><span>Быстрый ответ ИИ</span><span class="dots"></span></div>
    <div class="ans" style="${full ? '' : 'max-height:none'}">${body}</div><div class="chips">${chips}</div>${full ? '<div class="more"></div>' : ''}</div>${o}`;
  if (full) { const an = document.querySelector('.ans'), m = document.querySelector('.more'); m.style.top = (an.offsetTop + an.offsetHeight - 44) + 'px'; }
  else { const an = document.querySelector('.ans'); if (an.scrollHeight > 1240) { an.style.maxHeight = '1240px'; } }
};
"""

BAD_SRC = ("pinterest", "tiktok", "youtube", "rutube", "vk.com", "otvet.mail", "pikabu", "market", "ozon", "wildberries", "avito", "bank", "mokka",
           "edadeal", "promokod", "aliexpress", ".kz")


def prep(a: dict) -> dict:
    """Чистим: источники из сносок ответа (без магазинов/банков/.kz), ссылка из выдачи без соцсетей и рекламы."""
    seen, chips = set(), []
    for b in a["blocks"]:
        for c in b.get("chips", []) + []:
            if c not in seen and not any(x in c.lower() for x in BAD_SRC):
                seen.add(c); chips.append(c)
    for c in a.get("src", []):
        if c not in seen and not any(x in c.lower() for x in BAD_SRC):
            seen.add(c); chips.append(c)
    org = next((o for o in a.get("org", []) if not any(x in o["u"].lower() for x in BAD_SRC) and o["t"][:1].isupper()), None)
    return dict(a, chipsUse=chips[:3], orgUse=org)


def typing_plan(q: str, seconds: float = 3.2, fps: int = 30, seed: int = 0) -> list[int]:
    """Сколько символов набрано на каждом кадре: живой ритм (паузы на пробелах), всего ~seconds."""
    import random
    rnd = random.Random(seed)
    gaps = [(2.2 if c == " " else 1.0) * rnd.uniform(0.7, 1.3) for c in q]
    k = seconds * fps / sum(gaps)
    t, marks = 0.0, []
    for g in gaps:
        t += g * k
        marks.append(t)
    n = int(round(marks[-1])) + 1
    return [sum(1 for m in marks if m <= f) for f in range(n)]


class Phone:
    def __init__(self):
        from playwright.sync_api import sync_playwright
        self._p = sync_playwright().start()
        self.b = self._p.chromium.launch(channel="msedge")
        self.pg = self.b.new_page(viewport={"width": SW, "height": SH}, device_scale_factor=1)
        self.pg.set_content(PAGE, wait_until="load")
        self.pg.add_script_tag(content=JS)
        self.pg.evaluate("document.fonts.ready")

    def shot(self, js: str, arg=None) -> bytes:
        self.pg.evaluate(js, arg) if arg is not None else self.pg.evaluate(js)
        return self.pg.screenshot(type="png")

    def states(self, a: dict, typing_s: float = 3.2, stream_steps: int = 14, seed: int = 0) -> dict:
        """Все кадры для одного вопроса: {'home': png, 'input': [png по числу символов], 'find': png, 'loading': png,
        'stream': [png], 'full': png, 'plan': [символов на кадр]}."""
        a = prep(a)
        q = a["q"]
        out = {"home": self.shot("() => stHome()"), "input": [], "plan": typing_plan(q, typing_s, seed=seed),
               "safari_load": self.shot("() => stSafari(0.45)"), "safari_home": self.shot("() => stSafari(1)")}
        for i in range(len(q) + 1):
            key = q[i - 1].lower() if i else None
            out["input"].append(self.shot("([t, k]) => stInput(t, k, false)", [q[:i], key]))
        out["find"] = self.shot("([t]) => stInput(t, null, true)", [q])
        out["loading"] = self.shot("([q]) => stLoading(q)", [q])
        total = self.pg.evaluate("(a) => words(a)", a)
        out["stream"] = [self.shot("([a, n]) => stAnswer(a, n, false)", [a, max(1, round(total * (k + 1) / stream_steps))])
                         for k in range(stream_steps)]
        out["full"] = self.shot("([a]) => stAnswer(a, 99999, true)", [a])
        return out

    def close(self):
        self.b.close()
        self._p.stop()


if __name__ == "__main__":
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    od = Path(sys.argv[3]); od.mkdir(parents=True, exist_ok=True)
    import time
    t = time.time()
    ph = Phone()
    st = ph.states(a)
    ph.close()
    for k in ("home", "find", "loading", "full"):
        (od / f"{k}.png").write_bytes(st[k])
    for i, b in enumerate(st["input"]):
        (od / f"input_{i:03d}.png").write_bytes(b)
    for i, b in enumerate(st["stream"]):
        (od / f"stream_{i:02d}.png").write_bytes(b)
    print(len(st["input"]), "input,", len(st["stream"]), "stream,", f"{time.time() - t:.1f} s")
