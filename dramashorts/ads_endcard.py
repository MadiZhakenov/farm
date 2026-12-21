"""End card: series cover centered, then the three lines, inside the 9:16 safe frame."""
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
SAFE = (140, 200, 940, 1540)  # x0, y0, x1, y1
FONT_LIGHT = r"C:\Windows\Fonts\calibril.ttf"
FONT_TITLE = r"C:\Windows\Fonts\georgiai.ttf"
FONT_BRAND = r"C:\Windows\Fonts\segoeuil.ttf"
CREAM = (236, 226, 210)
WHITE = (255, 252, 248)
MUTED = (198, 182, 164)


def fit_font(path: str, text: str, max_w: int, size: int) -> ImageFont.FreeTypeFont:
    while size > 26:
        font = ImageFont.truetype(path, size)
        if font.getlength(text) <= max_w:
            return font
        size -= 1
    return ImageFont.truetype(path, size)


def spaced_width(font, text: str, tracking: int) -> float:
    return sum(font.getlength(ch) for ch in text) + tracking * max(0, len(text) - 1)


def draw_spaced(draw, text, font, y, fill, tracking, canvas_w):
    total = spaced_width(font, text, tracking)
    x = (canvas_w - total) / 2
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += font.getlength(ch) + tracking
    return total


def rounded_mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=255)
    return mask


def make_card(cover_path: Path, title: str, out_path: Path) -> None:
    cover = Image.open(cover_path).convert("RGB")
    cw, ch = cover.size
    scale = max(W / cw, H / ch)
    bg = cover.resize((int(cw * scale) + 2, int(ch * scale) + 2), Image.Resampling.LANCZOS)
    left = (bg.width - W) // 2
    top = (bg.height - H) // 2
    bg = bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(46))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (8, 6, 8)), 0.80)

    poster_w = 700
    poster_h = round(poster_w * ch / cw)
    poster = cover.resize((poster_w, poster_h), Image.Resampling.LANCZOS)
    radius = 28
    mask = rounded_mask((poster_w, poster_h), radius)

    eyebrow = "KEEP WATCHING"
    font_eye = ImageFont.truetype(FONT_LIGHT, 30)
    font_title = fit_font(FONT_TITLE, title, 760, 62)
    font_brand = ImageFont.truetype(FONT_BRAND, 34)
    eye_h = 36
    title_h = 74
    brand_h = 42
    stack = eye_h + 26 + poster_h + 40 + title_h + 6 + brand_h
    y0 = SAFE[1] + (SAFE[3] - SAFE[1] - stack) // 2

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    px = (W - poster_w) // 2
    py = y0 + eye_h + 26
    sd.rounded_rectangle((px, py + 16, px + poster_w, py + poster_h + 28), radius, fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    frame = bg.convert("RGBA")
    frame.alpha_composite(shadow)

    framed = Image.new("RGBA", (poster_w, poster_h), (0, 0, 0, 0))
    framed.paste(poster, (0, 0))
    border = Image.new("RGBA", (poster_w, poster_h), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (1, 1, poster_w - 2, poster_h - 2), radius, outline=(255, 244, 228, 90), width=2
    )
    framed.alpha_composite(border)
    framed.putalpha(mask)
    frame.alpha_composite(framed, (px, py))

    card = frame.convert("RGB")
    draw = ImageDraw.Draw(card)
    eye_y = y0
    draw_spaced(draw, eyebrow, font_eye, eye_y, CREAM, 7, W)
    # short rules beside the eyebrow, still inside the safe x
    eye_w = spaced_width(font_eye, eyebrow, 7)
    rule_y = eye_y + 16
    gap = 18
    left_end = (W - eye_w) / 2 - gap
    right_start = (W + eye_w) / 2 + gap
    draw.line((left_end - 72, rule_y, left_end, rule_y), fill=CREAM, width=1)
    draw.line((right_start, rule_y, right_start + 72, rule_y), fill=CREAM, width=1)

    title_y = py + poster_h + 40
    tw = font_title.getlength(title)
    draw.text(((W - tw) / 2, title_y), title, font=font_title, fill=WHITE)
    brand = "on Dramifly"
    bw = font_brand.getlength(brand)
    brand_y = title_y + title_h + 6
    draw.text(((W - bw) / 2, brand_y), brand, font=font_brand, fill=MUTED)

    # Text and the poster have to sit inside the reel safe frame.
    boxes = [
        (px, py, px + poster_w, py + poster_h),
        ((W - eye_w) / 2 - 72, eye_y, (W + eye_w) / 2 + 72, eye_y + eye_h),
        ((W - tw) / 2, title_y, (W + tw) / 2, title_y + title_h),
        ((W - bw) / 2, brand_y, (W + bw) / 2, brand_y + brand_h),
    ]
    for x0, top_b, x1, bot in boxes:
        if x0 < SAFE[0] or top_b < SAFE[1] or x1 > SAFE[2] or bot > SAFE[3]:
            raise SystemExit(f"outside safe frame: {(x0, top_b, x1, bot)}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_path, quality=95)
    print("card", out_path, "poster", poster_w, poster_h, "title", round(tw))


if __name__ == "__main__":
    root = ADS / "_fit"
    ads = ADS
    make_card(root / "cover_slam.jpg", "Slam Dunked", ads / "card_slam.jpg")
    make_card(root / "cover_tide.jpg", "Tide of Forbidden Touch", ads / "card_tide.jpg")
