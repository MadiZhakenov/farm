#!/usr/bin/env python3
"""POST-2702 «Ферма» (30.12): 20 копий рилсов @noahprofitphones + 10 текстволлов, все IG (30 рилсов ссылкой на Drive).
ТЗ: «Копия. Пытаемся передать масштаб» — рефы DbtH7_nNRF0 (1,2 млн: стена телефонов отдаляется), DgkL244oY4i («Be realistic…
Me:»), DfvJoLDNwTU (GTA6 streamers) + удачные из профиля; текстволл — реф DhiYr-ANqRS: вирусная история, в конце — «ты дочитал».
Съёмка — наша IMG_4130_30.mp4. Масштаб: экран монитора привязан по кадрам (output/_work/2702/track.py, ошибка ~0,2 px), на него
ставится наша же стена телефонов (phone_wall.html) с другим числом колонок; «ночь» — комнату освещает только экран.
  python build_2702_farm.py test [имя …]     → output/_work/2702/test
  python build_2702_farm.py frame <имя> <сек> → один кадр в qa/"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "2702"
SRC = ROOT / "downloads" / "2678_shoot" / "IMG_4130_30.mp4"
REF = ROOT / "downloads" / "2702_ref"
OUT = ROOT / "output" / "2702_farm_IG_30"
VF = str(ROOT / "fonts/TikTokSans/TikTokSans-v4.000/fonts/variable/TikTokSans[opsz,slnt,wdth,wght].ttf")
# текстура стены (2560×1376) → координаты эталона track.py: плюс полоска заголовков сверху и поля по бокам
A = np.array([[1606.8 / 2560, 0, -3.4], [0, 874.5 / 1376, -14.5], [0, 0, 1]])
ROW = {24: 198.64, 30: 158.979, 38: 125.499, 48: 99.375, 60: 79.503}                        # высота ряда телефонов в картинке стены, px
COLS = [4, 5, 6, 8, 10, 12, 15, 19, 24, 30, 38, 48, 60]

END = ["You read this till the end.", "That’s roughly how we build content."]
STORY = {
    "closet": "My neighbor knocked at 3 a.m. and asked me to turn the music down. I live alone. I don’t own a speaker. She said it had been "
              "playing every night for a week. The same song. I asked which one. She hummed it. It was the song from my mother’s funeral. "
              "I went back in and put my ear to the wall. Nothing. Then the closet light turned on. Inside was a phone I had never seen. "
              "One video on it. Eleven seconds. It was me, asleep. Filmed from the closet. The date on it was tomorrow. You read this till "
              "the end. One question opens before the last one closes, so your thumb never moves. That’s roughly how we build content.",
    "phone40": "I bought a used phone for $40. The seller forgot to wipe it. One contact was saved. “Don’t answer.” It called me that night. "
               "I let it ring. It called again. On the ninth call I picked up. A little girl asked if her dad was done with work. I said "
               "wrong number. She said no, you’re using his phone. I drove back to the seller’s house. It had been empty since 2019. The "
               "neighbor said a man and his daughter used to live there. Then the phone rang again. The screen said “Home.” You read this "
               "till the end. Every line gave you a reason to read the next one. That’s the whole trick. That’s roughly how we build content.",
    "badge": "I got fired on a Friday by a man who never learned my name. He called me “the phone guy.” I packed one box. On my way out I gave "
             "the cleaner my badge and told her one sentence. On Monday the whole office was locked out. 300 people in the parking lot. He "
             "called me 14 times. I answered the fifteenth. He said name your price. I said I don’t want money. Ask the cleaner what I told "
             "her. He put her on speaker. The whole company was listening. She smiled and said… You just read 100 words to hear one sentence. "
             "That’s an open loop. Your brain can’t leave it alone. That’s roughly how we build content.",
    "taxi": "The taxi driver asked if I was sure about the address. I said yes. He asked again. I showed him my phone. He turned the radio off "
            "and said he used to live there. Same floor. Same door. He asked if the kitchen light still flickers. It does. He asked if I ever "
            "hear the phone at night. I don’t own a landline. We stopped outside. He wouldn’t take my money. He gave me a key with a note taped "
            "to it. “If it rings, don’t say your name.” I laughed. I went upstairs. I locked the door. Then something inside the wall started "
            "ringing. You read this till the end. We never told you who was calling. That’s why you’re still here. That’s roughly how we build content.",
    "elevator": "My building has 12 floors. Last night the elevator stopped at 13. The doors opened to a hallway that looked like mine. Same "
                "carpet. Same crack in the wall. My name was on the door. My key fit. Inside, someone was cooking. She said you’re late and didn’t "
                "turn around. The table was set for two. There was a photo of us on the fridge. We looked happy. I have never met her. I ran back "
                "and pressed 4. This morning I found a note in my coat. “Dinner’s at seven. Don’t be late again.” You read this till the end. "
                "Nothing was explained, and you stayed anyway. That’s the job. That’s roughly how we build content.",
    "tip": "A man left me a $2,000 tip on a $14 coffee. I ran after him. He said keep it, just don’t open the café tomorrow. I asked why. He "
           "looked at the clock and left. My boss laughed. We opened at 7. At 7:10 he called me to the back table. The same $14 coffee was "
           "standing there. Still hot. Nobody had ordered it. Under the cup was yesterday’s receipt. Same time. Same table. But the name on it "
           "was mine. On the back, in my handwriting, it said “You should have listened.” You read this till the end. Every answer came with a "
           "new question. That’s what keeps people watching. That’s roughly how we build content.",
    "photo25": "I found my third grade photo online. 24 kids in my class. I counted 25. The extra boy was standing right behind me with his hand "
               "on my shoulder. Nobody remembered him. Not my mom. Not my teacher. I posted it in the class group. One by one, they all left the "
               "chat. Only one person replied. “Delete it. That’s how he finds people.” I closed my laptop. Then I opened the photo one more time. "
               "24 kids. The spot behind me was empty. My phone buzzed. New follower. No posts. Just a profile picture. Third grade. You read this "
               "till the end. You counted the kids too, didn’t you? That’s roughly how we build content.",
    "button": "The job paid $9,000 a week. The ad had one line. “Must be good at waiting.” They put me in an empty room with a red button and a "
              "sign. Do not press. On day five a woman walked in crying. She said thank you for not pressing it. On day nine a man offered me a "
              "million dollars to press it. I said no. He smiled and wrote something down. On day thirty they gave me the money and opened a door. "
              "Behind it was another room. Another person. And a button with my name on it. You read this till the end. You still want to know what "
              "the button does. So does everyone else. That’s roughly how we build content.",
    "letter": "A letter came with no stamp. It was dated 2031. My own handwriting. It said don’t take the 8:40 train on Thursday. I put it in a "
              "drawer and forgot about it. On Thursday I missed the 8:40 because my shoelace snapped. Nothing happened to the train. It arrived on "
              "time. I felt stupid. Then I got home. My door was open. Everything was in its place except the drawer. The letter was gone. A new "
              "one was lying there. The ink was still wet. “Good. Now don’t answer the door.” And then someone knocked. You read this till the end. "
              "A good story doesn’t stop, it opens the next door. That’s roughly how we build content.",
    "dog": "Our dog went missing in 2016. We put up posters. We cried. We moved on. Last week he was sitting at our old front door. Same collar. "
           "Same scar on his ear. He hadn’t aged a day. The new owners called us and we drove all night. He jumped on me like it was yesterday. The "
           "vet scanned his chip and went quiet. He said the dog is right, the chip is right, but look at the last visit. It was that morning. In a "
           "clinic that burned down in 2016. My daughter asked who took care of him. The dog looked at the door. You read this till the end. You "
           "came for the dog and stayed for the question. That’s roughly how we build content.",
}

# имя: окно съёмки, «ночь», экран (None — как снято; zoom — отъезд стены; cols — плотная стена с прокруткой), текст, звук рефа
CLIPS = {
    # 30.12 юзер: «Мб моник вообще не трогать, не накладывать ничего на моник?» — экран везде как снят (screen=None); trk — только граница света
    "a_scroll": dict(t0=64.4, t1=71.6, night=1, screen=None, trk=None, ref="DbtH7_nNRF0",
                     text=["POV: you post 10’000", "reels a day"], ty=0.13),
    "b_realistic": dict(t0=16.6, t1=23.0, night=1, screen=None, trk="14.0_23.6fix", ref="DgkL244oY4i",
                        text=["“Be realistic, you can’t", "post 10,000 Reels a day”", "", "Me:"], ty=0.30),
    "c_gta6": dict(t0=1.3, t1=8.1, night=1, screen=None, trk=None, ref="DfvJoLDNwTU",
                   text=["I’m ready to clip the", "biggest GTA6 streamers"], ty=0.30),
    "d_competition": dict(t0=36.0, t1=43.6, night=1, screen=None, trk="31.8_50.0", ref="DbtH7_nNRF0",
                          text=["Your competition is posting", "100,000 videos a day"], ty=0.13),
    "w_closet": dict(t0=17.6, t1=24.2, night=1, screen=None, trk=None, ref="DhiYr-ANqRS", wall="closet"),
    "w_phone40": dict(t0=90.2, t1=96.8, night=1, screen=None, trk=None, ref="DhiYr-ANqRS", wall="phone40"),
    "w_badge": dict(t0=10.4, t1=17.2, night=1, screen=None, trk=None, ref="DhiYr-ANqRS", wall="badge"),
}

# Партия 30 (юзер 30.12: «Гуд - я проверил тестовые. Делай»): 20 копий + 10 текстволлов; у каждого своё окно съёмки
A_, B_, C_ = "DbtH7_nNRF0", "DgkL244oY4i", "DfvJoLDNwTU"
_COPY = [                                                    # начало, длина, звук рефа, y текста, строки
    ("a_scroll",), ("b_realistic",), ("c_gta6",), ("d_competition",),
    (4.4, 6.6, B_, .30, "“Just post 3 times a week”", "", "Me:"),
    (7.4, 7.2, C_, .13, "What a media distribution", "system looks like inside"),
    (20.4, 6.6, A_, .13, "How 10,000 reels a day", "actually get posted"),
    (31.7, 6.8, C_, .13, "The end of social media", "as you know it"),
    (33.9, 7.0, A_, .13, "The future of advertising", "a business"),
    (39.8, 6.8, C_, .13, "POV: Marketing is getting", "replaced by AI 2027"),
    (41.6, 6.6, B_, .13, "POV: the algorithm said", "“post more”"),
    (46.0, 6.6, B_, .30, "“You can’t run 100 phones", "from one desk”", "", "Me:"),
    (60.6, 6.6, A_, .13, "POV: one idea,", "10,000 reels by tonight"),
    (73.6, 6.6, C_, .13, "POV: your client asked for", "“a couple of videos”"),
    (77.2, 6.8, A_, .13, "POV: GTA6 just dropped", "and every clip is already up"),
    (80.4, 6.6, C_, .13, "1 brand. 1 day.", "10,000 reels."),
    (86.0, 6.6, A_, .30, "POV: you stopped waiting", "for one video to go viral"),
    (93.4, 6.8, C_, .13, "Everyone asks how brands", "are suddenly everywhere"),
    (96.6, 6.6, B_, .30, "“We’ll just hire", "another editor”", "", "Me:"),
    (108.6, 6.6, B_, .13, "Your competitor", "posts once a day.", "We don’t."),
]
_WALL = [("w_closet",), ("w_phone40",), ("w_badge",), (13.6, "taxi"), (57.9, "elevator"), (43.0, "tip"), (88.2, "photo25"), (104.5, "button"), (8.8, "letter"), (38.2, "dog")]
BATCH: dict[str, str] = {}                                   # имя сборки → имя файла в сдаче
for _i, _r in enumerate(_COPY, 1):
    if len(_r) > 1:
        CLIPS[f"copy_{_i:02d}"] = dict(t0=_r[0], t1=_r[0] + _r[1], night=1, screen=None, trk=None, ref=_r[2], ty=_r[3], text=list(_r[4:]))
    BATCH[_r[0] if len(_r) == 1 else f"copy_{_i:02d}"] = f"2702_farm_copy_{_i:02d}.mp4"
for _i, _r in enumerate(_WALL, 1):
    if len(_r) > 1:
        CLIPS[f"wall_{_i:02d}"] = dict(t0=_r[0], t1=_r[0] + 6.6, night=1, screen=None, trk=None, ref="DhiYr-ANqRS", wall=_r[1])
    BATCH[_r[0] if len(_r) == 1 else f"wall_{_i:02d}"] = f"2702_farm_textwall_{_i:02d}.mp4"


def font(px: int, wght: int = 700, wdth: int = 100) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(VF, px)
    ax = {a["name"].decode() if isinstance(a["name"], bytes) else a["name"]: a for a in f.get_variation_axes()}
    val = {"Weight": wght, "Width": wdth, "Slant": 0, "Optical Size": min(36, max(12, px))}
    f.set_variation_by_axes([val.get(n, a["default"]) for n, a in ax.items()])
    return f


def shadowed(draw_fn, blur: float, alpha: int) -> np.ndarray:
    sh, tx = Image.new("RGBA", (W, H)), Image.new("RGBA", (W, H))
    draw_fn(ImageDraw.Draw(sh), (0, 0, 0, alpha), 3)
    draw_fn(ImageDraw.Draw(tx), (255, 255, 255, 255), 0)
    return np.array(Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), tx))


def caption(lines: list[str], ty: float, px: int = 58) -> np.ndarray:
    f, lh = font(px, 700), round(px * 1.2)
    y0 = round(ty * H)
    assert max(f.getlength(s) for s in lines) <= 800 and y0 >= 200 and y0 + lh * len(lines) <= 1540, "рамка"

    def d(dr, col, sw):
        for i, s in enumerate(lines):
            dr.text((W / 2, y0 + i * lh), s, font=f, fill=col, anchor="ma", stroke_width=sw, stroke_fill=col)
    return shadowed(d, 6, 190)


def textwall(txt: str) -> np.ndarray:
    """Как в рефе: узкий шрифт, строки по центру, блок x 160–920, y ≈ 330–1540."""
    for px in range(60, 40, -1):
        f, lh = font(px, 500, 75), round(px * 1.30)
        lines, cur = [], ""
        for w in txt.split():
            if f.getlength((cur + " " + w).strip()) <= 770:
                cur = (cur + " " + w).strip()
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if lh * len(lines) <= 1230:
            break
    y0 = round(1540 - lh * len(lines) - (1230 - lh * len(lines)) / 2)
    assert y0 >= 200, "рамка"

    def d(dr, col, sw):
        for i, s in enumerate(lines):
            dr.text((W / 2, y0 + i * lh), s, font=f, fill=col, anchor="ma", stroke_width=sw, stroke_fill=col)
    return shadowed(d, 5, 200)


_tex: dict = {}


def dev():
    import torch
    return torch, torch.device("cuda")


def texture(c: int, on: float):
    """Стена с c колонками, заранее уменьшенная под размер на кадре (без ряби); on — ширина экрана на кадре, px. Линейный свет, на видеокарте."""
    torch, d = dev()
    k = round(min(1.0, max(0.12, on * 1.25 / 2560)), 2)
    if (c, k) not in _tex:
        if c not in _tex:
            _tex[c] = cv2.imread(str(WORK / "walls" / f"w{c:02d}.png"))
        im = cv2.resize(_tex[c], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        _tex[(c, k)] = (torch.from_numpy(im).to(d).permute(2, 0, 1).float() / 255, im.shape[1] / 2560)
    return _tex[(c, k)]


def gauss(x, s: float, pad: str = "replicate"):
    torch, d = dev()
    r = max(1, math.ceil(s * 2.6))
    g = torch.exp(-torch.arange(-r, r + 1, device=d).float() ** 2 / (2 * s * s))
    g = (g / g.sum()).view(1, 1, 1, -1)
    n = x.shape[0]
    F = torch.nn.functional
    y = F.conv2d(F.pad(x[:, None], (r, r, 0, 0), mode=pad), g)
    return F.conv2d(F.pad(y, (0, 0, r, r), mode=pad), g.transpose(2, 3)).view(n, *x.shape[1:])


def screen_mask(q: np.ndarray):
    """Экран по цвету (для кадров без привязки): фиолетовый; синий айфон и коробка ORICO не берутся. Считается в 1/4 размера."""
    torch, d = dev()
    b, g, r = [q[..., k].astype(np.int16) for k in range(3)]
    m = ((b > 110) & (b - g > 70) & (r > g - 12)).astype(np.uint8)
    m = cv2.morphologyEx(np.pad(m, 16), cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))[16:-16, 16:-16]   # поля — чтобы у края кадра не цепляло стену
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    big = np.zeros((H, W), np.uint8)
    if n > 1 and st[1:, 4].max() > 150:                      # экран — выпуклый четырёхугольник: оболочка пятна даёт ровный край без «волны» у иконок
        big_ = [k for k in range(1, n) if st[k, 4] > max(60, .04 * st[1:, 4].max())]   # ряды стены могут распасться на куски — берём все
        ys, xs = np.nonzero(np.isin(lab, big_))
        hull = cv2.convexHull(np.stack([xs, ys], 1).astype(np.int32)).reshape(-1, 2).astype(np.float32)
        hull = np.where(hull <= 3, -4, hull)                 # тёмная полоска между рядами у края кадра — экран всё равно продолжается
        hull[:, 0] = np.where(hull[:, 0] >= W // 4 - 1, W // 4 + 4, hull[:, 0])
        hull = (hull + .5) * 4
        cv2.fillConvexPoly(big, np.round(hull * 16).astype(np.int32), 255, cv2.LINE_AA, 4)
    big = cv2.GaussianBlur(big, (0, 0), 2.0).astype(np.float32) / 255
    return torch.from_numpy(big).to(d)


_grid: list = []
_light: dict = {}


def warp(tx, M: np.ndarray):
    """Текстура tx [3,h,w] по матрице M (px текстуры → px кадра) → [3,H,W] и маска [H,W] с мягким краем."""
    torch, d = dev()
    if not _grid:
        y, x = torch.meshgrid(torch.arange(H, device=d).float(), torch.arange(W, device=d).float(), indexing="ij")
        _grid.append(torch.stack([x, y, torch.ones_like(x)], -1))
    h, w = tx.shape[1:]
    p = _grid[0] @ torch.from_numpy(np.linalg.inv(M).T.astype(np.float32)).to(d)
    s = torch.sign(p[..., 2:]).where(p[..., 2:] != 0, torch.ones_like(p[..., 2:]))
    front = (p[..., 2] * float(np.sign((np.linalg.inv(M) @ (M @ np.array([w / 2, h / 2, 1.0])))[2]))) > 0
    q = p[..., :2] / (p[..., 2:].abs().clamp_min(1e-6) * s)
    g = torch.stack([(q[..., 0] + .5) / w * 2 - 1, (q[..., 1] + .5) / h * 2 - 1], -1)
    out = torch.nn.functional.grid_sample(tx[None], g[None], mode="bilinear", padding_mode="border", align_corners=False)[0]
    px = torch.minimum(torch.minimum(q[..., 0] + .5, w - .5 - q[..., 0]), torch.minimum(q[..., 1] + .5, h - .5 - q[..., 1]))
    return out, ((px / 2.0 + .5).clamp(0, 1) * front)


def stab(f0: int, nf: int, Z: float) -> np.ndarray:
    """Стабилизация (юзер 30.12: «моник трясётся»): самый плавный путь камеры (минимум рывка), который ещё не выходит за запас кадра при зуме Z.
    → матрицы 3×3: кадр съёмки → готовый кадр. Путь — output/_work/2702/stab.py (где виден монитор — по нему)."""
    P = np.load(WORK / "track" / "path.npy")[f0:f0 + nf]
    rot, sc = 0.012, 0.015
    box = np.array([W * (Z - 1) / 2 - H / 2 * rot - W / 2 * sc, H * (Z - 1) / 2 - W / 2 * rot - H / 2 * sc, rot, sc]) * np.array([.97, .97, 1, 1])
    D1, D2, D3 = [np.diff(np.eye(nf), k, axis=0) for k in (1, 2, 3)]
    Q = 40 * D3.T @ D3 + 6 * D2.T @ D2 + 0.002 * D1.T @ D1
    out = np.zeros_like(P)
    for k in range(4):                                      # ADMM: min xᵀQx, |x − путь| ≤ запас
        y, b = P[:, k] / box[k], 1.0
        rho = 0.02
        K = np.linalg.inv(Q + rho * np.eye(nf))
        z, u = y.copy(), np.zeros(nf)
        for _ in range(6000):
            x = K @ (rho * (z - u))
            z = np.clip(x + u, y - b, y + b)
            u += x - z
        out[:, k] = (z - y) * box[k]
    M = np.zeros((nf, 3, 3))
    for i, (dx, dy, a, l) in enumerate(out):
        s = Z * math.exp(l)
        co, si = s * math.cos(a), s * math.sin(a)
        M[i] = [[co, -si, W / 2 + dx - co * W / 2 + si * H / 2], [si, co, H / 2 + dy - si * W / 2 - co * H / 2], [0, 0, 1]]
    c = np.array([[0, 0, 1], [W, 0, 1], [W, H, 1], [0, H, 1.0]]).T
    q = np.linalg.inv(M) @ c
    q = q[:, :2] / q[:, 2:]
    assert q[:, 0].min() > -2 and q[:, 0].max() < W + 2 and q[:, 1].min() > -2 and q[:, 1].max() < H + 2, ("край кадра", q.min((0, 2)), q.max((0, 2)))
    return M


def compose(im: np.ndarray, c: dict, t: float, Hm: np.ndarray | None, S: np.ndarray):
    """im — кадр BGR uint8; S — стабилизация (кадр съёмки → готовый кадр); t — секунды от начала ролика → линейный кадр [3,H,W] на видеокарте."""
    torch, d = dev()
    F = torch.nn.functional
    y = torch.arange(H, device=d).float()[:, None].expand(H, W)
    x = torch.arange(W, device=d).float()[None].expand(H, W)
    I = np.linalg.inv(S)
    g = torch.stack([(I[0, 0] * x + I[0, 1] * y + I[0, 2] + .5) / W * 2 - 1, (I[1, 0] * x + I[1, 1] * y + I[1, 2] + .5) / H * 2 - 1], -1)
    f = F.grid_sample((torch.from_numpy(im.copy()).to(d).permute(2, 0, 1).float() / 255)[None], g[None], mode="bicubic", padding_mode="border", align_corners=False)[0].clamp(0, 1)
    small = None if Hm is not None or not c["night"] else \
        (F.avg_pool2d(f[None], 4)[0] * 255).byte().permute(1, 2, 0).cpu().numpy()
    f = f ** 2.2
    Hm = None if Hm is None else S @ Hm
    m = None
    if c["screen"] and Hm is not None:
        kind = c["screen"][0]
        q = cv2.perspectiveTransform(np.float32([[[1100, 430], [1600, 430]]]), Hm)[0]
        on = float(np.linalg.norm(q[1] - q[0])) * 3.2
        shift = 0.0
        if kind == "zoom":                                   # как «−» в браузере: ступеньками, всё быстрее
            _, a, b = c["screen"]
            u = min(1.0, max(0.0, (t - a) / (b - a)))
            col = COLS[min(len(COLS) - 1, math.ceil(u * (len(COLS) - 1)))]
        else:                                                # плотная стена медленно едет вниз
            _, col, sp = c["screen"]
            shift = sp * t
        tx, k = texture(col, on)
        row = 2560 / (col * 1.035 + .035) * 2.0              # высота ряда — проверена по w38/w30 (rowstep)
        row = ROW.get(col, row)
        if shift:                                            # прокрутка: сдвиг с точностью до доли пикселя, хвост — следующий ряд
            s = (shift % row) * k
            n = math.ceil(row * k) + 1
            tx = torch.cat([tx, tx[:, tx.shape[1] - n:]], 1)
            Kt = np.array([[1 / k, 0, 0], [0, 1 / k, -s / k], [0, 0, 1]])
            top = np.array([[1 / k, 0, 0], [0, 1 / k, 0], [0, 0, 1]])
            scr, _ = warp(tx, Hm @ A @ Kt)
            _, m = warp(texture(col, on)[0], Hm @ A @ top)
        else:
            scr, m = warp(tx, Hm @ A @ np.array([[1 / k, 0, 0], [0, 1 / k, 0], [0, 0, 1]]))
        sat = ((scr.amax(0) - scr.amin(0)) * 1.4).clamp(0, 1)
        tint = torch.tensor([1.15, 0.85, 0.62 if c["night"] else 0.45], device=d).view(3, 1, 1)   # камера видит фиолетовый синее
        s = scr ** 2.2
        s = s * (1 - sat + sat * tint) * 0.96 + 0.012         # лёгкая засветка матового экрана
        f = f * (1 - m) + s * m
    if not c["night"]:
        return f
    if m is None and Hm is not None:                          # граница настоящего экрана, сам экран не меняем
        _, m = warp(torch.ones((3, 874, 1607), device=d), Hm @ np.array([[1, 0, -3.4], [0, 1, -14.5], [0, 0, 1.0]]))
    if m is None:
        m = screen_mask(small)
    E = f * m
    sm = F.avg_pool2d(E[None], 8)[0]
    up = lambda x: F.interpolate(x[None], size=(H, W), mode="bicubic", align_corners=False)[0]
    # свет считаем от среднего цвета экрана рядом, а не от строки у края кадра: иначе иконка/чёрная полоска на краю мигала светом по стене
    mm = F.avg_pool2d((m if m.dim() == 3 else m[None])[:1][None], 8)[0]
    lt = mm * gauss(sm, 12, "constant") / gauss(mm, 12, "constant").clamp_min(1e-3)
    lo = gauss(lt, 22) * 0.75 + gauss(lt, 62) * 1.5
    if t > 0 and "L" in _light:                               # свет широкий и мягкий: сглаживание по времени не видно, а скачок на 1 кадр убирает
        lo = _light["L"] * .72 + lo * .28
    _light["L"] = lo
    L = up(lo)
    L = (L * 0.72 + L.mean(0, keepdim=True) * 0.55).clamp_min(0)                  # свет экрана на стене не чисто синий
    amb = torch.tensor([0.062, 0.048, 0.043], device=d).view(3, 1, 1) * (0.55 + 0.75 * torch.linspace(0, 1, H, device=d).view(1, H, 1))
    v = float((m.mean() / 0.10).clamp(0, 1))
    if t > 0 and "v" in _light:                               # свет сбоку меняется не быстрее 0,05 за кадр — без вспышек
        v = min(_light["v"] + .05, max(_light["v"] - .05, v))
    _light["v"] = v                                        # экран ушёл из кадра — его свет сбоку остаётся
    v = 1 - v * v * (3 - 2 * v)
    side = torch.tensor([0.250, 0.100, 0.152], device=d).view(3, 1, 1) * torch.linspace(1.3, 0.75, W, device=d).view(1, 1, W) * (0.45 + 0.85 * torch.linspace(0, 1, H, device=d).view(1, H, 1))
    return f * (amb + L + side * v) * (1 - m) + E * 1.05 + up(gauss(sm, 3)) * 0.10


def finish(f, ov, seed: int) -> np.ndarray:
    """ov — (rgb*a [3,H,W], 1-a) на видеокарте; → BGR uint8."""
    torch, d = dev()
    g = torch.Generator(device=d).manual_seed(seed)
    n = torch.nn.functional.interpolate(torch.randn((1, 1, H // 2, W // 2), device=d, generator=g), size=(H, W), mode="bilinear", align_corners=False)[0]
    o = f.clamp(0, 1) ** (1 / 2.2) * 255 + n * 1.6
    return (o * ov[1] + ov[0]).clamp(0, 255).round().byte().permute(1, 2, 0).contiguous().cpu().numpy()


def load_H(c: dict) -> dict[int, np.ndarray]:
    if not c["trk"]:
        return {}
    z = np.load(WORK / "track" / f"H_{c['trk']}.npz")
    return {round(t * FPS): h for t, h in zip(z["t"], z["H"])}


def read(f0: int, n: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, (f0 - .5) / FPS):.4f}", "-i", str(SRC), "-frames:v", str(n), "-fps_mode", "passthrough",
                          "-vf", "scale=in_color_matrix=bt709:out_color_matrix=bt709", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def overlay(c: dict):
    torch, d = dev()
    o = torch.from_numpy(textwall(STORY[c["wall"]]) if c.get("wall") else caption(c["text"], c["ty"])).to(d).permute(2, 0, 1).float()
    a = o[3:] / 255
    return o[:3].flip(0) * a, 1 - a


def lufs(p: Path, dur: float) -> float:
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-t", f"{dur:.3f}", "-i", str(p), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float([x.split()[1] for x in e.splitlines() if x.strip().startswith("I:")][-1])


def gain(p: Path, dur: float) -> float:
    """Ровная поправка до −14 LUFS по замеру: loudnorm за один проход на 6 секундах промахивался до −10,5."""
    return -14.0 - lufs(p, dur)


def build(names: list[str], dst: Path) -> None:
    import time
    from core import gpu_ffmpeg as G
    dst.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(2)
    for n in names:
        c, t0 = CLIPS[n], time.time()
        nf, f0, Hs, ov = round((c["t1"] - c["t0"]) * FPS), round(c["t0"] * FPS), load_H(c), overlay(c)
        ST = stab(f0, nf, c.get("Z", 1.14))
        dur, o = nf / FPS, dst / f"2702_{n}.mp4"
        rd = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(0, (f0 - .5) / FPS):.4f}", "-i", str(SRC), "-frames:v", str(nf), "-fps_mode", "passthrough",
                               "-vf", "scale=in_color_matrix=bt709:out_color_matrix=bt709", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(REF / f"{c['ref']}.mp4"),
                              "-filter_complex", "[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[v];"
                              f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={dur - .25:.3f}:d=0.25,volume={gain(REF / (c['ref'] + '.mp4'), dur):.2f}dB,alimiter=limit=0.84:level=0,aresample=44100[a]",
                              "-map", "[v]", "-map", "[a]", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{dur:.3f}", *G.CLEAN, str(o)], stdin=subprocess.PIPE)
        for i in range(nf):
            fr = np.frombuffer(rd.stdout.read(W * H * 3), np.uint8).reshape(H, W, 3)
            p.stdin.write(finish(compose(fr, c, i / FPS, Hs.get(f0 + i), ST[i]), ov, f0 + i).tobytes())
        p.stdin.close()
        rd.stdout.close()
        if p.wait():
            raise RuntimeError(n)
        rd.wait()
        for k in [k for k in _tex if isinstance(k, tuple)]:
            _tex.pop(k)
        print(o.name, dur, f"{time.time() - t0:.0f} с", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "frame":
        (WORK / "qa").mkdir(exist_ok=True)
        tiles = []
        for a in sys.argv[2:]:
            n, t = a.split("@")
            c, t = CLIPS[n], float(t)
            i = round((c["t0"] + t) * FPS)
            ST = stab(round(c["t0"] * FPS), round((c["t1"] - c["t0"]) * FPS), c.get("Z", 1.14))
            o = finish(compose(read(i, 1)[0], c, t, load_H(c).get(i), ST[round(t * FPS)]), overlay(c), 1)
            tiles.append(cv2.resize(o, (540, 960), interpolation=cv2.INTER_AREA))
        cv2.imwrite(str(WORK / "qa" / "frames.jpg"), np.hstack(tiles), [1, 92])
    elif sys.argv[1] == "batch":                             # batch k n — часть k из n
        import shutil
        k, n = int(sys.argv[2]), int(sys.argv[3])
        raw = WORK / "raw"
        raw.mkdir(exist_ok=True)
        OUT.mkdir(parents=True, exist_ok=True)
        todo = [x for x in BATCH if not (OUT / BATCH[x]).exists()][k::n]
        for x in todo:
            build([x], raw)
            shutil.move(raw / f"2702_{x}.mp4", OUT / BATCH[x])
    else:
        build(sys.argv[2:] or list(CLIPS), WORK / "test")
