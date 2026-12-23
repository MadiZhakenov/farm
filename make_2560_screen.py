#!/usr/bin/env python3
"""POST-2560 · слайд 7 — скрин переводчика для Flow (1179×2556, как скриншот iPhone).

Экран собран заново по замерам НАСТОЯЩЕГО интерфейса приложения (shot_4 из App Store): фон, карточки, кнопки языков —
по его размерам и цветам; значки (связь/батарея, шестерёнка, заголовок, ⇄, ×, звук, копировать) — вырезаны из
настоящего экрана; клавиатура — все ряды одним стилем. (Юзер 23.12: «фейк скрин»; потом — «клава разных цветов
и размеров, зазоры над клавой» → всё рисуем одним проходом, без латок поверх.)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "downloads" / "translator_app" / "shot_4.png"
OUT = ROOT / "output" / "_work" / "2560" / "v2" / "flow_upload_real" / "7_screen.png"
INTER = ROOT / "fonts" / "inter"

X0, Y0, SW = 182, 550, 876            # экран телефона в shot_4
W, H = 1179, 2556
K = W / SW
BG, CARD, PILL, KB = (246, 247, 251), (255, 255, 255), (246, 247, 251), (242, 242, 242)
NAVY, BLUE, BLACK = (17, 24, 50), (60, 95, 247), (0, 0, 0)
IN_TXT = "je ne veux plus te voir partir."
CLOCK = "11:07"
OUT_TXT = ["I don't want to watch you leave", "anymore."]


def s(v: float) -> int:
    return round(v * K)


def F(px: float, w: str = "Regular") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(INTER / f"Inter-{w}.ttf"), round(px * K))


def main() -> None:
    src = Image.open(SRC).convert("RGB")

    def icon(x0, y0, x1, y1):                       # вырезка из настоящего экрана → в масштаб скрина
        im = src.crop((X0 + x0, Y0 + y0, X0 + x1, Y0 + y1))
        return im.resize((s(x1 - x0), s(y1 - y0)), Image.LANCZOS), (s(x0), s(y0))

    im = Image.new("RGB", (W, H), BG)
    # карточки с лёгкой тенью
    sh = Image.new("L", (W, H), 0)
    ds = ImageDraw.Draw(sh)
    for box in ((36, 250, 840, 778), (36, 792, 840, 1230)):
        ds.rounded_rectangle([s(v) for v in (box[0], box[1] + 2, box[2], box[3] + 2)], s(40), fill=16)
    sh = sh.filter(ImageFilter.GaussianBlur(s(6)))
    im.paste(Image.new("RGB", (W, H), (150, 155, 175)), (0, 0), sh)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([s(v) for v in (36, 250, 840, 778)], s(40), fill=CARD)
    d.rounded_rectangle([s(v) for v in (36, 792, 840, 1230)], s(40), fill=CARD)
    d.line([(s(36), s(395)), (s(840), s(395))], fill=(242, 243, 246), width=max(1, s(2)))
    for x0 in (63, 480):
        d.rounded_rectangle([s(v) for v in (x0, 278, x0 + 335, 368)], s(30), fill=PILL)
    # настоящие значки
    for box in ((620, 40, 815, 85),                 # связь, wi-fi, батарея
                (30, 110, 140, 222),                # шестерёнка в круге
                (300, 140, 580, 195),               # «AI Translator»
                (412, 300, 464, 346),               # ⇄
                (752, 436, 806, 490),               # ×
                (66, 688, 134, 748),                # звук (ввод)
                (66, 1078, 134, 1138),              # звук (перевод)
                (750, 1078, 812, 1138)):            # копировать
        p, xy = icon(*box)
        im.paste(p, xy)
    d.text((s(158), s(61)), CLOCK, font=F(40, "SemiBold"), fill=BLACK, anchor="mm")
    for cx, t in ((230, "French"), (647, "English")):
        d.text((s(cx), s(323)), t, font=F(35, "Medium"), fill=NAVY, anchor="mm")
    f = F(44)
    d.text((s(73), s(482)), IN_TXT, font=f, fill=NAVY, anchor="ls")
    cx = s(73) + d.textlength(IN_TXT, font=f) + s(3)
    d.rectangle((cx, s(444), cx + s(3), s(491)), fill=BLUE)
    for k, ln in enumerate(OUT_TXT):
        d.text((s(73), s(877 + 58 * k)), ln, font=f, fill=NAVY, anchor="ls")

    # ---- клавиатура: панель, подсказки, 4 ряда одним стилем
    d.rounded_rectangle((0, s(1169), W, H + s(60)), s(36), fill=KB)
    sf = F(36)
    for cx, t in ((145, "\u201cThe\u201d"), (438, "the"), (731, "to")):
        d.text((s(cx), s(1264)), t, font=sf, fill=BLACK, anchor="ms")
    for x in (292, 585):
        d.line([(s(x), s(1228)), (s(x), s(1278))], fill=(226, 226, 229), width=max(1, s(2)))
    kf = F(51)
    pitch, kw = 86.6, 72

    def key(x0, x1, y0, label="", font=kf, baseline=True):
        d.rounded_rectangle([s(x0), s(y0) + 2, s(x1), s(y0 + 92) + 2], s(12), fill=(205, 205, 209))
        d.rounded_rectangle([s(x0), s(y0), s(x1), s(y0 + 92)], s(12), fill=CARD)
        cx, cy = s((x0 + x1) / 2), s(y0 + 46)
        if label:
            if baseline:                                   # буквы — на одной линии, как на iOS
                d.text((cx, s(y0 + 60)), label, font=font, fill=BLACK, anchor="ms")
            else:
                d.text((cx, cy), label, font=font, fill=BLACK, anchor="mm")
        return cx, cy

    rows = [(1308, 14, "qwertyuiop"), (1430, 14 + pitch / 2, "asdfghjkl")]
    for y0, xs, letters in rows:
        for k, ch in enumerate(letters):
            key(xs + k * pitch, xs + k * pitch + kw, y0, ch)
    y3, y4 = 1552, 1674
    sx, sy = key(14, 114, y3)                                      # shift
    a = K
    d.polygon([(sx, sy - 24 * a), (sx - 25 * a, sy + 2 * a), (sx - 11 * a, sy + 2 * a), (sx - 11 * a, sy + 22 * a),
               (sx + 11 * a, sy + 22 * a), (sx + 11 * a, sy + 2 * a), (sx + 25 * a, sy + 2 * a)],
              outline=BLACK, width=max(2, s(2.6)))
    for k, ch in enumerate("zxcvbnm"):
        x = 14 + 1.5 * pitch + k * pitch
        key(x, x + kw, y3, ch)
    bx, by = key(762, 862, y3)                                     # delete
    d.polygon([(bx - 30 * a, by), (bx - 14 * a, by - 20 * a), (bx + 28 * a, by - 20 * a), (bx + 28 * a, by + 20 * a),
               (bx - 14 * a, by + 20 * a)], outline=BLACK, width=max(2, s(2.6)))
    d.line((bx - 1 * a, by - 9 * a, bx + 17 * a, by + 9 * a), fill=BLACK, width=max(2, s(2.6)))
    d.line((bx + 17 * a, by - 9 * a, bx - 1 * a, by + 9 * a), fill=BLACK, width=max(2, s(2.6)))
    key(14, 107, y4, "123", F(36), baseline=False)
    ex, ey = key(121, 214, y4)                                     # эмодзи
    d.ellipse((ex - 22 * a, ey - 22 * a, ex + 22 * a, ey + 22 * a), outline=BLACK, width=max(2, s(2.6)))
    d.ellipse((ex - 10 * a, ey - 9 * a, ex - 5 * a, ey - 3 * a), fill=BLACK)
    d.ellipse((ex + 5 * a, ey - 9 * a, ex + 10 * a, ey - 3 * a), fill=BLACK)
    d.arc((ex - 12 * a, ey - 6 * a, ex + 12 * a, ey + 13 * a), 20, 160, fill=BLACK, width=max(2, s(2.6)))
    key(228, 640, y4, "space", F(36), baseline=False)
    key(654, 862, y4, "return", F(36), baseline=False)
    g = (90, 90, 95)
    gx, gy = s(60), s(1838)                                        # глобус
    d.ellipse((gx - 24 * a, gy - 24 * a, gx + 24 * a, gy + 24 * a), outline=g, width=max(2, s(2.6)))
    d.ellipse((gx - 11 * a, gy - 24 * a, gx + 11 * a, gy + 24 * a), outline=g, width=max(2, s(2.6)))
    d.line((gx - 24 * a, gy, gx + 24 * a, gy), fill=g, width=max(2, s(2.6)))
    mx, my = s(816), s(1838)                                       # микрофон
    d.rounded_rectangle((mx - 9 * a, my - 26 * a, mx + 9 * a, my + 6 * a), 9 * a, outline=g, width=max(2, s(2.6)))
    d.arc((mx - 18 * a, my - 14 * a, mx + 18 * a, my + 18 * a), 0, 180, fill=g, width=max(2, s(2.6)))
    d.line((mx, my + 18 * a, mx, my + 28 * a), fill=g, width=max(2, s(2.6)))
    d.rounded_rectangle((W / 2 - s(100), H - s(24), W / 2 + s(100), H - s(17)), s(4), fill=BLACK)
    im.save(OUT)
    im.resize((590, 1279), Image.LANCZOS).save(OUT.with_name("7_screen_preview.jpg"), quality=90)
    print(OUT, im.size)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2:                      # make_2560_screen.py <out.png> <часы>
        OUT, CLOCK = Path(sys.argv[1]).resolve(), sys.argv[2]
    main()
