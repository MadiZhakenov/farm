#!/usr/bin/env python3
"""Нейтральные карусели «жиза» (pt-BR), без продукта: фулл-микс слайдов из РАЗНЫХ проектов (JJ5 flow, dad_trucker flow).
5 слайдов 3:4 (1080×1440), на каждом слайде своя мысль-подпись; текст белый + мягкая тень внутри безопасной рамки.
  python build_neutral_car.py            → 6 пробных в output/_work/neutral_car/test (+ лист)"""
import random, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.safe_zones import check_box, text_rect
from core.text_shadow import add_shadow
W, H = 1080, 1440
J = ROOT / "downloads/junes_journey_5/flow"; D = ROOT / "downloads/dad_trucker"
FONT_B, FONT_S = ROOT / "fonts/TikTokSans-Bold.ttf", ROOT / "fonts/instrument/InstrumentSerif-Regular.ttf"
def imgs(p): return sorted(x for x in Path(p).glob("*.jp*g") if not x.name.startswith("_"))
SC = {  # сцена → фото (4 варианта у JJ5; у dad — отдельные кадры)
 "knit": imgs(J/"P01"), "tea_new": imgs(J/"P02"), "tomato": imgs(J/"P03"), "cross": imgs(J/"P04"), "bed_coffee": imgs(J/"P05"),
 "win_tea": imgs(J/"P06"), "tote": imgs(J/"P07"), "dough": imgs(J/"P08"), "peony": imgs(J/"P09"), "read": imgs(J/"P10"),
 "herbs": imgs(J/"P11"), "bread": imgs(J/"P12"), "market": imgs(J/"P13"), "nursery": imgs(J/"P14"), "balcony": imgs(J/"P15"),
 "truck_cab": [D/"flow76/00_Man_driving_semi_truck_cab_a74aeb92.jpg"], "truck_walk": [D/"flow76/01_Man_walking_toward_semi_truck_0d22a8ac.jpg"],
 "shoes": [D/"flow76/05_Woman_removing_high_heels_9aed55da.jpg"], "sweater": [D/"flow76/04_Woman_picking_up_cream_sweater_b3fc77cf.jpg"],
}
CARS = [
 ("5 coisas pequenas que melhoram\nmeu dia", "bed_coffee", [("tea_new", "usar a xícara bonita sem motivo nenhum"), ("tomato", "ver o tomateiro dar tomate"), ("read", "ler 10 páginas antes de dormir"), ("bread", "pão quentinho saindo do forno")]),
 ("meu domingo perfeito\nnão tem plano", "peony", [("tote", "feira de manhã, sem pressa"), ("dough", "fazer o pão do zero"), ("cross", "palavras cruzadas com café"), ("bed_coffee", "dormir cedo, sem culpa")]),
 ("hobbies que me salvaram\nesse ano", "knit", [("knit", "tricotar errando 12 vezes"), ("herbs", "cuidar de ervas na janela"), ("market", "conhecer a feira do bairro"), ("peony", "caminhar no parque ver as flores")]),
 ("o que eu faço no lugar\nde rolar o celular", "read", [("win_tea", "tomar chá olhando a janela"), ("nursery", "olhar planta nova"), ("truck_cab", "dirigir sem destino, só com café"), ("balcony", "tomar café na varanda")]),
 ("pequenos rituais\nda manhã", "win_tea", [("balcony", "café na varanda"), ("tomato", "regar as plantas"), ("shoes", "tirar o salto e respirar"), ("sweater", "separar o casaco bom")]),
 ("coisas que ninguém avisa\nsobre crescer", "truck_walk", [("tea_new", "uma xícara nova te deixa feliz"), ("dough", "pão de casa vira orgulho"), ("peony", "uma flor muda o seu dia"), ("read", "dormir cedo é luxo")]),
]
def cover(p):
    im = Image.open(p).convert("RGB"); r = max(W/im.width, H/im.height)
    im = im.resize((round(im.width*r), round(im.height*r)), Image.LANCZOS)
    x, y = (im.width-W)//2, (im.height-H)//2
    return im.crop((x, y, x+W, y+H))
def wrap(t, font, maxw):
    out = []
    for para in t.split("\n"):
        cur = ""
        for w in para.split():
            c = (cur+" "+w).strip()
            if cur and font.getlength(c) > maxw: out.append(cur); cur = w
            else: cur = c
        out.append(cur)
    return out
def text_slide(base, text, big, cy):
    x0, y0, x1, y1 = text_rect(W, H); maxw = x1 - x0
    px = 80 if big else 66
    while True:
        f = ImageFont.truetype(str(FONT_B), px); lines = wrap(text, f, maxw)
        if max(f.getlength(l) for l in lines) <= maxw and len(lines)*px*1.22 <= (y1-y0)*0.55: break
        px -= 2
    step = round(px*1.22); top = int(cy - len(lines)*step/2); top = max(y0+6, min(top, y1 - len(lines)*step - 6))
    lay = Image.new("RGBA", (W, H), (0,0,0,0)); d = ImageDraw.Draw(lay)
    for i, l in enumerate(lines): d.text(((W-f.getlength(l))/2, top+i*step), l, font=f, fill=(255,255,255,255))
    bb = lay.getbbox(); bad = check_box(W, H, bb)
    assert not bad, (text, bad)
    lay = add_shadow(lay, blur=9, opacity=0.8, offset=(0, 4), grow=2, pad=0)
    out = base.convert("RGBA"); out.alpha_composite(Image.new("RGBA", (W, H), (0,0,0,0)))
    dark = Image.new("RGBA", (W, H), (0,0,0,70)); out.alpha_composite(dark)
    out.alpha_composite(lay); return out.convert("RGB")
def build(i, car, out: Path, rng):
    title, cs, items = car
    slides = [text_slide(cover(rng.choice(SC[cs])), title, True, 700)]
    for k, (sc, cap) in enumerate(items, 2):
        slides.append(text_slide(cover(rng.choice(SC[sc])), cap, False, 930))
    for k, s in enumerate(slides, 1): s.save(out / f"sort_{k}_{i}_1.jpg", quality=92, subsampling=0)
    return slides
if __name__ == "__main__":
    out = ROOT / "output/_work/neutral_car/test"; out.mkdir(parents=True, exist_ok=True); rng = random.Random(5)
    sheet = Image.new("RGB", (5*270, len(CARS)*360), (20,20,20))
    for i, car in enumerate(CARS, 1):
        for k, s in enumerate(build(i, car, out, rng)): sheet.paste(s.resize((270, 360)), (k*270, (i-1)*360))
    sheet.save(out / "_sheet.jpg", quality=85); print("ok", len(CARS))
