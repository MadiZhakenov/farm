"""«Чужой телефон» — русский нейтральный контент, карусели TT 3:4 (1080×1440).

Слайд 1 — экран блокировки (обои + часы + уведомления) с хуком сверху; дальше экраны приложений
(заметки, переписка, поиск, экранное время, будильники, звонки) карточками на размытых обоях.
Всё рисует Chrome (HTML/CSS → chrome_carousel/shoot.mjs): своих картинок кроме обоев и котов-стикеров нет.

  python build_ru_phone.py --only 1,2,3 --out output/_work/ru_phone/test     # тесты
  python build_ru_phone.py --out output/ru_neutral_phone_1_TT_50             # партия
Файлы: sort_<слайд>_<карусель>_1.jpg. Безопасная рамка (core/safe_zones): текст x 180–900, y 6–78 %.
"""
import argparse
import hashlib
import html
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import importlib
from ru_phone_stories import STORIES as _S0
STORIES = list(_S0)
for _p in "abcde":                                  # остальные 45 историй — ru_phone_stories_<a..e>.py
    try:
        STORIES += importlib.import_module(f"ru_phone_stories_{_p}").STORIES
    except ModuleNotFoundError:
        pass

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work" / "ru_phone"
W, H = 1080, 1440
SAFE = (180, 86, 900, 1123)          # 3:4: x 180–900, y 6–78 %
EMO_DIRS = [ROOT / "assets" / "emoji_apple_160", ROOT / "assets" / "emoji_apple_64"]
URL = lambda p: Path(p).resolve().as_uri()

# ---------- эмодзи → картинки Apple ----------
EMO: dict[tuple, Path] = {}
for d in reversed(EMO_DIRS):                      # 160 перекрывает 64
    for p in d.glob("*.png"):
        EMO[tuple(int(x, 16) for x in p.stem.split("-"))] = p


def is_emo(cp: int) -> bool:
    return cp >= 0x1F000 or 0x2600 <= cp <= 0x27BF or cp in (0x2B50, 0x2B06, 0x231A, 0x23F0, 0x2B55)


def rich(s: str) -> str:
    """Текст → HTML: экранирование, эмодзи-картинки, ~~зачёркнутый~~, переносы."""
    out, i, cps = [], 0, [ord(c) for c in s]
    while i < len(cps):
        cp = cps[i]
        if is_emo(cp):
            for n in (4, 3, 2, 1):
                seq = tuple(cps[i:i + n])
                key = seq if seq in EMO else (tuple(c for c in seq if c != 0xFE0F) if tuple(c for c in seq if c != 0xFE0F) in EMO
                                              else (seq + (0xFE0F,) if seq + (0xFE0F,) in EMO else None))
                if key:
                    out.append(f'<img class="e" src="{URL(EMO[key])}">')
                    i += n
                    while i < len(cps) and cps[i] in (0xFE0F, 0x200D):
                        i += 1
                    break
            else:
                raise SystemExit(f"нет картинки эмодзи {chr(cp)!r} U+{cp:X} в «{s}»")
            continue
        if cp in (0xFE0F, 0x200D):
            i += 1
            continue
        out.append(html.escape(chr(cp)))
        i += 1
    t = "".join(out).replace("\n", "<br>")
    return re.sub(r"~~(.+?)~~", r"<s>\1</s>", t)


# ---------- обои и стикеры ----------
DL = ROOT / "downloads"
WALLS = {
    "xmas": [DL / "xmas_costumes/dl1/x01.jpg", DL / "xmas_costumes/dl2/x13.jpg", DL / "xmas_costumes/dl2/x09.jpg",
             DL / "xmas_costumes/dl2/x05.jpg", DL / "xmas_costumes/dl2/x16.jpg", DL / "xmas_costumes/dl2/x18.jpg"],
    "selfie": [DL / "xmas_costumes/dl2/x07.jpg", DL / "thanksgiving_outfits/dl2/x01.jpg", DL / "thanksgiving_outfits/pose/010.jpg",
               DL / "thanksgiving_outfits/pose/017.jpg", DL / "thanksgiving_outfits/dl2/x11.jpg"],
    "sunset": [DL / "2372/flow/s4_add5c7f0.jpg", DL / "2372/flow/s4_c93b6053.jpg", DL / "2372/flow/s3_4bbe960e.jpg",
               DL / "2372/zip_1536/Arriving_at_Ubud_villa_08f1f610.jpg"],
    "cat": sorted((DL / "drops_beats/memes/chill").glob("*.jpg")),
}
STK = {m: sorted((DL / "drops_beats/memes" / m).glob("*.jpg")) for m in ("crying", "shocked", "sweating", "chill", "challenge")}

# ---------- значки ----------
SVG = {
    "msg": '<svg viewBox="0 0 24 24"><path fill="#fff" d="M12 3.5c-5 0-9 3.3-9 7.4 0 2.4 1.4 4.5 3.5 5.9-.2 1.3-.9 2.5-1.9 3.4 2 0 3.8-.7 5.1-1.8.7.1 1.5.2 2.3.2 5 0 9-3.3 9-7.4S17 3.5 12 3.5z"/></svg>',
    "clock": '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" fill="none" stroke="#fff" stroke-width="2.2"/><path d="M12 7v5.3l3.4 2" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg>',
    "bell": '<svg viewBox="0 0 24 24"><path fill="#fff" d="M12 3a6 6 0 0 0-6 6v4.2L4.3 16.5h15.4L18 13.2V9a6 6 0 0 0-6-6zm-2.4 15a2.4 2.4 0 0 0 4.8 0z"/></svg>',
    "heart": '<svg viewBox="0 0 24 24"><path fill="#ff2d55" d="M12 20.5s-8-4.9-8-10.6A4.4 4.4 0 0 1 12 7.3a4.4 4.4 0 0 1 8 2.6c0 5.7-8 10.6-8 10.6z"/></svg>',
    "phone": '<svg viewBox="0 0 24 24"><path fill="#fff" d="M6.6 3.5l2.6-.4 1.6 4.2-2 1.6a11 11 0 0 0 6.3 6.3l1.6-2 4.2 1.6-.4 2.6c-.2 1-1 1.6-2 1.6A15.6 15.6 0 0 1 5 5.5c0-1 .6-1.8 1.6-2z"/></svg>',
    "photo": '<svg viewBox="0 0 24 24"><g transform="translate(12 12)">' + "".join(
        f'<ellipse rx="3.2" ry="6" cy="-5" fill="{c}" opacity=".9" transform="rotate({a})"/>'
        for a, c in zip(range(0, 360, 45), ["#f9c11a", "#f68b1f", "#ec4141", "#d23d8f", "#8a4fd3", "#3b82f6", "#22b8cf", "#5dbb46"])) + "</g></svg>",
}
ICON_BG = {"msg": "#34c759", "clock": "#ff9500", "bell": "#ff3b30", "heart": "#fff", "phone": "#34c759", "photo": "#fff"}
SB_ICONS = ('<svg class="notext" width="34" height="22" viewBox="0 0 34 22"><g fill="#fff">'
            '<rect x="0" y="14" width="6" height="8" rx="1.5"/><rect x="9" y="10" width="6" height="12" rx="1.5"/>'
            '<rect x="18" y="5" width="6" height="17" rx="1.5"/><rect x="27" y="0" width="6" height="22" rx="1.5"/></g></svg>'
            '<svg width="30" height="22" viewBox="0 0 30 22"><path fill="#fff" d="M15 21.5l4.6-5.3a7 7 0 0 0-9.2 0zM15 4a17 17 0 0 0-14 6.3l3 3.2a13 13 0 0 1 22 0l3-3.2A17 17 0 0 0 15 4z"/></svg>'
            '<svg width="52" height="24" viewBox="0 0 52 24"><rect x="1" y="1" width="44" height="22" rx="6.5" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="2"/>'
            '<rect x="4" y="4" width="{bat}" height="16" rx="4" fill="#fff"/><path d="M48 8.5v7a3.5 3.5 0 0 0 0-7z" fill="#fff" fill-opacity=".5"/></svg>')


def icon(k: str, size: int) -> str:
    if k in SVG:
        return f'<div class="ic notext" style="width:{size}px;height:{size}px;background:{ICON_BG[k]}">{SVG[k]}</div>'
    return f'<div class="ic notext" style="width:{size}px;height:{size}px;background:#ffd60a">{rich(k)}</div>'


# ---------- стиль ----------
FONTS = ROOT / "fonts"
CSS = f"""
@font-face{{font-family:I;src:url({URL(FONTS / 'inter_var/Inter-Variable.ttf')});font-weight:100 900}}
@font-face{{font-family:TT;src:url({URL(FONTS / 'TikTokSans-Bold.ttf')});font-weight:700}}
html,body{{margin:0;width:{W}px;height:{H}px;overflow:hidden;background:#000;font-family:I,sans-serif;color:#fff;
  -webkit-font-smoothing:antialiased}}
*{{box-sizing:border-box}}
.bg{{position:absolute;inset:-80px;background-size:cover;background-position:var(--bp,center)}}
.bg.blur{{filter:blur(42px) brightness(.5) saturate(1.3)}}
.shade{{position:absolute;inset:0}}
.grp{{position:absolute;left:0;width:{W}px;display:flex;flex-direction:column;align-items:center;transform-origin:50% 0}}
.cap{{width:720px;white-space:nowrap;text-align:center;font-weight:800;color:#fff;line-height:1.13;letter-spacing:-.01em}}
.cap.TT{{font-family:TT;font-weight:700}}
.cap.sh{{text-shadow:0 3px 14px rgba(0,0,0,.5),0 1px 3px rgba(0,0,0,.6)}}
.cap.st{{-webkit-text-stroke:var(--st) #000;paint-order:stroke fill;text-shadow:0 3px 10px rgba(0,0,0,.35)}}
img.e{{height:1.05em;width:auto;vertical-align:-.17em;margin:0 .03em}}
.ic{{border-radius:22%;display:flex;align-items:center;justify-content:center;flex:none;overflow:hidden}}
.ic svg{{width:66%;height:66%}} .ic img.e{{height:64%;vertical-align:0;margin:0}}
/* экран блокировки */
.date{{font-weight:600;font-size:36px;margin-top:30px;opacity:.95;text-shadow:0 1px 8px rgba(0,0,0,.3)}}
.clock{{font-weight:620;font-size:178px;line-height:1;letter-spacing:-.02em;margin-top:2px;text-shadow:0 2px 18px rgba(0,0,0,.25)}}
.nts{{width:720px;margin-top:34px;display:flex;flex-direction:column;gap:14px}}
.nt{{display:flex;gap:20px;align-items:flex-start;padding:22px 24px;border-radius:34px;
  background:rgba(38,38,40,.62);backdrop-filter:blur(28px) saturate(1.7);-webkit-backdrop-filter:blur(28px) saturate(1.7)}}
.nt .tx{{flex:1;min-width:0}} .nt .r1{{display:flex;justify-content:space-between;align-items:baseline;gap:12px}}
.nt b{{font-size:29px;font-weight:650}} .nt i{{font-style:normal;font-size:23px;opacity:.6;white-space:nowrap}}
.nt .m{{font-size:29px;line-height:1.25;margin-top:4px;opacity:.95}}
/* карточка-скриншот */
.card{{width:760px;border-radius:var(--rad);overflow:hidden;box-shadow:0 30px 80px rgba(0,0,0,.55),0 0 0 1px rgba(255,255,255,.06);
  background:var(--cbg,#000)}}
.sb{{height:62px;display:flex;align-items:center;justify-content:space-between;padding:6px 40px 0 64px;font-weight:620;font-size:28px}}
.sb .ri{{display:flex;gap:9px;align-items:center}}
.pad{{padding:10px 34px 34px}}
.hdr{{display:flex;justify-content:space-between;align-items:center;font-size:31px;color:var(--acc);padding:6px 0 8px}}
.big{{font-size:52px;font-weight:750;letter-spacing:-.01em;margin:6px 0 14px}}
.gray{{color:#8e8e93}}
.sep{{height:1px;background:#2c2c2e}}
/* заметки */
.nd{{text-align:center;color:#8e8e93;font-size:23px;margin:4px 0 14px}}
.nt1{{font-size:44px;font-weight:750;line-height:1.15;margin-bottom:18px}} .nt1 s{{color:#8e8e93;font-weight:600}}
.li{{display:flex;gap:20px;align-items:flex-start;font-size:34px;line-height:1.3;padding:9px 0}}
.ck{{width:38px;height:38px;border-radius:50%;border:2.5px solid #5b5b60;flex:none;margin-top:3px;display:flex;align-items:center;justify-content:center}}
.ck.on{{background:var(--acc);border-color:var(--acc)}} .li.on .t{{color:#8e8e93}}
.dash{{width:10px;height:10px;border-radius:50%;background:#e5e5ea;flex:none;margin-top:17px}}
/* чат */
.msgs{{display:flex;flex-direction:column;padding:8px 22px 22px;gap:6px}}
.b{{max-width:80%;padding:13px 22px;border-radius:32px;font-size:31px;line-height:1.25;position:relative}}
.b.in{{align-self:flex-start;background:var(--bin)}} .b.out{{align-self:flex-end;background:var(--bout)}}
.b .who{{display:block;font-size:24px;font-weight:650;margin-bottom:3px}}
.b .tm{{float:right;font-size:20px;margin:14px -6px -8px 14px;opacity:.6}}
.day{{align-self:center;font-size:22px;font-weight:600;color:#c7c7cc;padding:6px 18px;border-radius:20px;background:var(--dayb,transparent);margin:6px 0}}
.stk{{width:220px;border-radius:26px;display:block}} .stkw{{max-width:none;padding:0;background:none!important}}
.gap{{height:10px}}
.rd{{align-self:flex-end;font-size:21px;color:#8e8e93;margin:-2px 6px 0}}
.ih{{display:flex;flex-direction:column;align-items:center;padding:4px 0 16px;background:var(--hbg);position:relative}}
.ih .bk{{position:absolute;left:30px;top:30px;color:var(--acc);font-size:44px;font-weight:300}}
.av{{border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:650;color:#fff;flex:none}}
.ih .nm{{font-size:24px;margin-top:8px}}
.th{{display:flex;align-items:center;gap:20px;padding:10px 30px 18px;background:var(--hbg)}}
.th .nm{{font-size:31px;font-weight:650}} .th .st{{font-size:24px;color:#8ea4b8}}
/* поиск */
.sbar{{display:flex;align-items:center;gap:14px;background:#1c1c1e;border-radius:24px;height:78px;padding:0 24px;font-size:33px;margin:8px 0 26px}}
.caret{{display:inline-block;width:3px;height:38px;background:var(--acc);vertical-align:-8px;margin-left:2px}}
.sr{{display:flex;gap:20px;align-items:center;font-size:32px;line-height:1.25;padding:17px 0;border-bottom:1px solid #2c2c2e}}
.sr svg{{flex:none}}
/* экранное время */
.bars{{display:flex;gap:22px;align-items:flex-end;height:170px;margin:18px 0 8px;padding-right:6px}}
.bars div{{flex:1;display:flex;flex-direction:column-reverse;border-radius:6px;overflow:hidden}}
.dl{{display:flex;gap:22px;font-size:20px;color:#8e8e93;padding-right:6px}} .dl span{{flex:1;text-align:center}}
.ar{{display:flex;gap:20px;align-items:center;padding:15px 0}}
.ar .nmx{{flex:1;min-width:0}} .ar .n1{{font-size:30px;line-height:1.2}} .ar .pb{{height:7px;border-radius:4px;background:#0a84ff;margin-top:9px}}
.ar .tt{{font-size:27px;color:#8e8e93;white-space:nowrap}}
/* будильники, звонки */
.al{{display:flex;align-items:center;justify-content:space-between;padding:14px 0 16px;border-bottom:1px solid #2c2c2e}}
.al .tm{{font-size:84px;font-weight:300;letter-spacing:-.02em;line-height:1}} .al .lb{{font-size:27px;margin-top:6px}}
.al.off .tm,.al.off .lb{{color:#8e8e93}}
.tg{{width:98px;height:60px;border-radius:30px;background:#34c759;position:relative;flex:none}}
.tg:after{{content:"";position:absolute;top:4px;right:4px;width:52px;height:52px;border-radius:50%;background:#fff}}
.tg.off{{background:#39393d}} .tg.off:after{{right:auto;left:4px}}
.cl{{display:flex;align-items:center;gap:18px;padding:17px 0;border-bottom:1px solid #2c2c2e}}
.cl .nmx{{flex:1;min-width:0}} .cl .n1{{font-size:33px;font-weight:600}} .cl .n1.red{{color:#ff453a}}
.cl .n2{{font-size:24px;color:#8e8e93;margin-top:3px}} .cl .tt{{font-size:26px;color:#8e8e93}}
.seg{{display:flex;background:#1c1c1e;border-radius:16px;padding:4px;margin:4px 0 18px;font-size:25px;font-weight:600}}
.seg span{{flex:1;text-align:center;padding:9px 0;border-radius:12px}} .seg span.on{{background:#636366}}
"""

FIT = """<script>
window.__fit = () => {
  for (const c of document.querySelectorAll('.cap')) { let fs = parseFloat(c.style.fontSize);
    while (c.scrollWidth > 720 && fs > 36) { fs -= 2; c.style.fontSize = fs + 'px'; c.style.setProperty('--st', (2 * Math.round(fs * .055)) + 'px'); } }
  const g = document.querySelector('.grp'); const [y0, y1] = [%d, %d];
  const h = g.getBoundingClientRect().height; const s = Math.min(1, (y1 - y0) / h);
  window.__scale = s;
  g.style.transform = `scale(${s})`; g.style.top = (y0 + ((y1 - y0) - h * s) / 2) + 'px';
};
</script>""" % (SAFE[1] + 10, SAFE[3] - 4)


def page(body: str, theme: dict) -> str:
    vars_ = ";".join(f"--{k}:{v}" for k, v in theme["vars"].items())
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style>{FIT}</head>'
            f'<body style="{vars_}">{body}</body></html>')


def balance(text: str, maxlen: int = 26) -> str:
    """Длинная строка без переносов → 2–3 строки по смыслу (после запятой/точки, иначе ровно по длине)."""
    if "\n" in text or len(text) <= maxlen:
        return text
    w = text.split(" ")
    k = 2 if len(text) <= 2 * maxlen else 3
    best = None
    import itertools
    for cut in itertools.combinations(range(1, len(w)), k - 1):
        parts = [" ".join(w[i:j]) for i, j in zip((0,) + cut, cut + (len(w),))]
        score = max(map(len, parts)) - sum(6 for q in parts[:-1] if q[-1] in ",.:…»")
        if best is None or score < best[0]:
            best = (score, parts)
    return "\n".join(best[1])


def cap_html(text: str, th: dict, size: int) -> str:
    text = balance(text)
    cls = f'cap {th["capfont"]} {th["capstyle"]}'
    st = 2 * round(size * 0.055)
    return f'<div class="{cls}" style="font-size:{size}px;--st:{st}px">{rich(text)}</div>'


def status_bar(t: str, r: random.Random) -> str:
    return f'<div class="sb"><span>{t}</span><span class="ri">{SB_ICONS.replace("{bat}", str(r.randint(9, 38)))}</span></div>'


def avatar(name: str, size: int, r: random.Random) -> str:
    g = r.choice([("#f2994a", "#eb5757"), ("#56ccf2", "#2f80ed"), ("#6fcf97", "#219653"), ("#bb6bd9", "#7b2ff7"),
                  ("#f78ca0", "#f9748f"), ("#a8a8ad", "#6d6d72")])
    letter = next((c for c in name if c.isalpha()), "•").upper()
    return (f'<div class="av" style="width:{size}px;height:{size}px;font-size:{int(size * .44)}px;'
            f'background:linear-gradient(180deg,{g[0]},{g[1]})">{letter}</div>')


# ---------- экраны ----------
def scr_notes(d, th, r):
    hdr = (f'<div class="hdr"><span>‹ Заметки</span><span style="display:flex;gap:26px">'
           f'<svg width="30" height="34" viewBox="0 0 30 34"><path d="M15 2v20M8 9l7-7 7 7M4 15v15h22V15" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
           f'<svg width="34" height="34" viewBox="0 0 34 34"><circle cx="17" cy="17" r="15" fill="none" stroke="currentColor" stroke-width="2.4"/><g fill="currentColor"><circle cx="10" cy="17" r="2.3"/><circle cx="17" cy="17" r="2.3"/><circle cx="24" cy="17" r="2.3"/></g></svg>'
           f'<b style="font-weight:650">Готово</b></span></div>')
    rows = []
    for k, t in d["items"]:
        if k == "-":
            rows.append(f'<div class="li"><div class="dash"></div><div class="t">{rich(t)}</div></div>')
        else:
            on = k == "x"
            chk = ('<svg width="22" height="22" viewBox="0 0 22 22"><path d="M4 11.5l4.5 4.5L18 6.5" fill="none" stroke="#000" '
                   'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>') if on else ""
            rows.append(f'<div class="li{" on" if on else ""}"><div class="ck{" on" if on else ""}">{chk}</div><div class="t">{rich(t)}</div></div>')
    return (f'<div class="card" style="--cbg:#1c1c1e">{status_bar(th["sbt"], r)}<div class="pad">{hdr}'
            f'<div class="nd">{rich(d["date"])}</div><div class="nt1">{rich(d["title"])}</div>{"".join(rows)}</div></div>')


def scr_chat(d, th, r):
    tg = th["chat"] == "tg"
    if tg:
        head = (f'<div class="th"><svg width="30" height="30" viewBox="0 0 30 30"><path d="M18 5L8 15l10 10" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>'
                f'{avatar(d["name"], 74, r)}<div style="flex:1"><div class="nm">{rich(d["name"])}</div>'
                f'<div class="st">{rich(d["sub"])}</div></div>'
                f'<svg width="10" height="36" viewBox="0 0 10 36"><g fill="#fff"><circle cx="5" cy="6" r="3.5"/><circle cx="5" cy="18" r="3.5"/><circle cx="5" cy="30" r="3.5"/></g></svg></div>')
    else:
        head = (f'<div class="ih"><span class="bk">‹</span>{avatar(d["name"], 78, r)}'
                f'<div class="nm">{rich(d["name"])} <span class="gray">›</span></div></div>')
    names_col = ["#6ab3f3", "#f08a5d", "#7bc862", "#e57d9a", "#c58af9"]
    who_col: dict[str, str] = {}
    out, last_side = [], None
    msgs = d["msgs"]
    hh, mm = r.randint(9, 22), r.randint(0, 50)
    for i, m in enumerate(msgs):
        side = m[0]
        if side == "day":
            out.append(f'<div class="day">{rich(m[1])}</div>')
            last_side = None
            continue
        who, text = (m[1], m[2]) if len(m) == 3 else (None, m[1])
        if last_side and last_side != side:
            out.append('<div class="gap"></div>')
        mm += r.randint(0, 2)
        tm = f"{hh}:{mm % 60:02d}"
        tmark = (f'<span class="tm notext">{tm}{" ✓✓" if side == "out" else ""}</span>' if tg else "")
        whoh = ""
        if who and d.get("group") and side == "in" and (i == 0 or msgs[i - 1][0] != "in" or (len(msgs[i - 1]) == 3 and msgs[i - 1][1] != who)):
            c = who_col.setdefault(who, names_col[len(who_col) % len(names_col)]) if tg else "#8e8e93"
            whoh = f'<span class="who" style="color:{c}">{rich(who)}</span>'
        if text.startswith("@stk:"):
            pool = STK[text[5:]]
            img = pool[r.randrange(len(pool))]
            if whoh and not tg:
                out.append(f'<div class="b in" style="background:none;padding:0 0 0 24px;font-size:24px">{whoh}</div>')
            out.append(f'<div class="b {side} stkw"><img class="stk" src="{URL(img)}"></div>')
        elif text.startswith("@voice:"):
            bars = "".join(f'<i style="display:inline-block;width:5px;margin-right:4px;border-radius:3px;background:#fff;opacity:.85;height:{r.randint(8, 38)}px"></i>' for _ in range(26))
            out.append(f'<div class="b {side}" style="display:flex;align-items:center;gap:16px">'
                       f'<div style="width:58px;height:58px;border-radius:50%;background:#fff;display:flex;align-items:center;justify-content:center">'
                       f'<svg width="24" height="26" viewBox="0 0 24 26"><path d="M4 2l18 11L4 24z" fill="{th["vars"]["bout"]}"/></svg></div>'
                       f'<div style="display:flex;align-items:center;height:44px">{bars}</div><span style="font-size:24px">{text[7:]}</span></div>')
        else:
            out.append(f'<div class="b {side}">{whoh}{rich(text)}{tmark}</div>')
        last_side = side
    if not tg and msgs[-1][0] == "out":
        out.append('<div class="rd">Прочитано</div>')
    bg = th["vars"]["chatbg"]
    return (f'<div class="card" style="--cbg:{bg}">{status_bar(th["sbt"], r)}{head}'
            f'<div class="msgs">{"".join(out)}</div></div>')


def scr_search(d, th, r):
    mag = ('<svg width="32" height="32" viewBox="0 0 32 32"><circle cx="13.5" cy="13.5" r="9.5" fill="none" stroke="#8e8e93" stroke-width="3"/>'
           '<path d="M21 21l7 7" stroke="#8e8e93" stroke-width="3" stroke-linecap="round"/></svg>')
    clk = ('<svg width="30" height="30" viewBox="0 0 30 30"><circle cx="15" cy="15" r="12" fill="none" stroke="#8e8e93" stroke-width="2.4"/>'
           '<path d="M15 8.5V15l4.2 2.6" fill="none" stroke="#8e8e93" stroke-width="2.4" stroke-linecap="round"/></svg>')
    rows = "".join(f'<div class="sr">{clk}<span>{rich(q)}</span></div>' for q in d["rows"])
    return (f'<div class="card" style="--cbg:#000">{status_bar(th["sbt"], r)}<div class="pad">'
            f'<div class="sbar">{mag}<span>{rich(d["typed"])}<span class="caret"></span></span></div>'
            f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px">'
            f'<b style="font-size:34px;font-weight:700">Недавние</b><span style="font-size:28px;color:var(--acc)">Очистить</span></div>'
            f'{rows}</div></div>')


def scr_screen(d, th, r):
    days = ["П", "В", "С", "Ч", "П", "С", "В"]
    hs = [r.uniform(.35, .75) for _ in range(6)] + [1.0]
    r.shuffle(hs)
    bars = ""
    for h in hs:
        a, b = r.uniform(.4, .6), r.uniform(.15, .3)
        bars += (f'<div style="height:{int(170 * h)}px"><i style="flex:{a};background:#0a84ff"></i>'
                 f'<i style="flex:{b};background:#64d2ff"></i><i style="flex:{1 - a - b};background:#ff9f0a"></i></div>')
    mx = max(_mins(t) for _, _, t in d["rows"]) or 1
    rows = "".join(
        f'<div class="ar"><div class="ic" style="width:66px;height:66px;background:#2c2c2e">{rich(e)}</div>'
        f'<div class="nmx"><div class="n1">{rich(n)}</div><div class="pb" style="width:{max(2, int(100 * _mins(t) / mx))}%"></div></div>'
        f'<div class="tt">{rich(t)}</div></div>' for e, n, t in d["rows"])
    return (f'<div class="card" style="--cbg:#000">{status_bar(th["sbt"], r)}<div class="pad">'
            f'<div class="hdr"><span>‹ Настройки</span></div><div class="big" style="font-size:46px">Экранное время</div>'
            f'<div class="seg"><span class="on">Неделя</span><span>День</span></div>'
            f'<div class="gray" style="font-size:25px">Среднее за день</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-end"><div style="font-size:66px;font-weight:700;letter-spacing:-.01em">{rich(d["avg"])}</div>'
            f'<div class="gray" style="font-size:23px;margin-bottom:12px">{rich(d["delta"])}</div></div>'
            f'<div class="bars">{bars.replace("<i ", "<i class=notext ")}</div><div class="dl">{"".join(f"<span>{x}</span>" for x in days)}</div>'
            f'<div class="gray" style="font-size:23px;font-weight:600;margin:24px 0 4px;letter-spacing:.04em">БОЛЬШЕ ВСЕГО</div>{rows}</div></div>')


def _mins(t: str) -> int:
    h = re.search(r"(\d+)\s*ч", t)
    m = re.search(r"(\d+)\s*мин", t)
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def scr_alarms(d, th, r):
    rows = "".join(
        f'<div class="al{"" if on else " off"}"><div><div class="tm">{t}</div><div class="lb">{rich(lb)}</div></div>'
        f'<div class="tg{"" if on else " off"}"></div></div>' for t, lb, on in d["rows"])
    return (f'<div class="card" style="--cbg:#000">{status_bar(th["sbt"], r)}<div class="pad">'
            f'<div class="hdr" style="color:#ff9f0a"><span>Изменить</span><span style="font-size:48px;font-weight:300">+</span></div>'
            f'<div class="big">Будильник</div>{rows}</div></div>')


def scr_calls(d, th, r):
    info = ('<svg width="40" height="40" viewBox="0 0 40 40"><circle cx="20" cy="20" r="17" fill="none" stroke="#0a84ff" stroke-width="2.6"/>'
            '<path d="M20 18v10" stroke="#0a84ff" stroke-width="3" stroke-linecap="round"/><circle cx="20" cy="12.5" r="2.2" fill="#0a84ff"/></svg>')
    rows = "".join(
        f'<div class="cl"><div class="nmx"><div class="n1{" red" if miss else ""}">{rich(n)}</div><div class="n2">{rich(k)}</div></div>'
        f'<div class="tt">{t}</div>{info}</div>' for n, k, t, miss in d["rows"])
    return (f'<div class="card" style="--cbg:#000">{status_bar(th["sbt"], r)}<div class="pad">'
            f'<div class="hdr"><span></span><span>Изменить</span></div><div class="big">Недавние</div>'
            f'<div class="seg"><span class="on">Все</span><span>Пропущенные</span></div>{rows}</div></div>')


SCR = {"notes": scr_notes, "chat": scr_chat, "search": scr_search, "screen": scr_screen, "alarms": scr_alarms, "calls": scr_calls}


# ---------- слайды ----------
def lock_slide(st, th, r, wall):
    L = st["lock"]
    nts = "".join(
        f'<div class="nt">{icon(k, 62)}<div class="tx"><div class="r1"><b>{rich(who)}</b><i>{rich(when)}</i></div>'
        f'<div class="m">{rich(msg)}</div></div></div>' for k, who, msg, when in L["n"])
    nl = st["hook"].count("\n") + 1
    size = th["hook"] - (6 if nl >= 3 else 0)
    body = (f'<div class="bg" style="background-image:url({URL(wall)});--bp:{th["bp"]}"></div>'
            f'<div class="shade" style="background:linear-gradient(180deg,rgba(0,0,0,.5) 0%,rgba(0,0,0,.18) 38%,rgba(0,0,0,.12) 60%,rgba(0,0,0,.35) 100%)"></div>'
            f'<div class="grp">{cap_html(st["hook"], th, size)}<div class="date">{rich(L["date"])}</div>'
            f'<div class="clock">{L["time"]}</div><div class="nts">{nts}</div></div>')
    return page(body, th)


def app_slide(kind, caption, d, th, r, wall):
    if th["bg2"] == "blur":
        bg = f'<div class="bg blur" style="background-image:url({URL(wall)})"></div>'
    else:
        a, b = th["grad"]
        bg = f'<div class="bg" style="background:radial-gradient(120% 90% at 20% 10%,{a},transparent 60%),radial-gradient(120% 90% at 90% 90%,{b},transparent 60%),#0b0b0f"></div>'
    body = f'{bg}<div class="grp">{cap_html(caption, th, th["cap"])}<div style="height:30px"></div>{SCR[kind](d, th, r)}</div>'
    return page(body, th)


def make_theme(r: random.Random) -> dict:
    chat = r.choice(["tg", "imsg"])
    tg_out = r.choice(["#2b5278", "#3d5f8f", "#4a5fa8", "#2f6f6a"])
    v = dict(
        acc=r.choice(["#e8b23a", "#f5b70a", "#ffcc00"]) if True else "",
        rad=f"{r.choice([40, 44, 48, 52])}px",
        bin="#182533" if chat == "tg" else "#262629",
        bout=tg_out if chat == "tg" else "#0b84fe",
        chatbg=(r.choice(["#0e1621", "#0f1a24", "#16141f"]) if chat == "tg" else "#000"),
        hbg="#17212b" if chat == "tg" else "#121214",
        dayb="rgba(255,255,255,.08)" if chat == "tg" else "transparent",
    )
    return dict(
        chat=chat, vars=v,
        capfont=r.choice(["TT", "I"]), capstyle=r.choice(["sh", "sh", "st"]),
        hook=r.choice([66, 68, 70]), cap=r.choice([52, 54, 56]),
        bg2=r.choice(["blur", "blur", "grad"]),
        grad=r.choice([("#3a1c71", "#d76d77"), ("#0f2027", "#2c5364"), ("#42275a", "#734b6d"), ("#1d4350", "#a43931"),
                       ("#232526", "#414345"), ("#141e30", "#243b55"), ("#3c1053", "#ad5389")]),
        bp=r.choice(["center", "center 30%", "center 60%"]),
        sbt=None,
    )


def build(only: list[int] | None, out: Path, seed: int, tabs: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    hdir = WORK / "html"
    hdir.mkdir(parents=True, exist_ok=True)
    jobs, meta = [], []
    for n, st in enumerate(STORIES, 1):
        if only and n not in only:
            continue
        r = random.Random(seed * 1000 + n)
        th = make_theme(r)
        wall = r.choice(WALLS[st["wall"]])
        h0, m0 = map(int, st["lock"]["time"].split(":"))
        slides = [("lock", lock_slide(st, th, r, wall))]
        for i, (kind, caption, d) in enumerate(st["slides"]):
            m0 += r.randint(1, 6)
            th["sbt"] = f"{(h0 + m0 // 60) % 24}:{m0 % 60:02d}"
            slides.append((kind, app_slide(kind, caption, d, th, r, wall)))
        for k, (kind, doc) in enumerate(slides, 1):
            hp = hdir / f"{n}_{k}.html"
            hp.write_text(doc, encoding="utf-8")
            jobs.append({"html": str(hp), "out": str((out / f"sort_{k}_{n}_1.jpg").resolve())})
        meta.append(dict(n=n, wall=str(wall), chat=th["chat"], slides=len(slides)))
    jp = WORK / "jobs.json"
    jp.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["node", str(ROOT / "chrome_carousel" / "shoot.mjs"), str(jp), str(tabs)], check=True)
    boxes = json.loads((WORK / "boxes.json").read_text(encoding="utf-8"))
    bad = []
    for f, b in boxes.items():
        x0, y0, x1, y1 = b["box"]
        if x0 < SAFE[0] - 2 or y0 < SAFE[1] - 2 or x1 > SAFE[2] + 2 or y1 > SAFE[3] + 2:
            bad.append((Path(f).name, b["box"]))
        if b["scale"] < 0.86:
            bad.append((Path(f).name, f"мелко: масштаб {b['scale']:.2f}"))
    (WORK / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"слайдов {len(jobs)}, вне рамки/мелко: {len(bad)}")
    for x in bad:
        print("  ", *x)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=str(WORK / "test"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--tabs", type=int, default=3)
    a = ap.parse_args()
    build([int(x) for x in a.only.split(",") if x] or None, Path(a.out), a.seed, a.tabs)
