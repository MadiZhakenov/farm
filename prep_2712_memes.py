#!/usr/bin/env python3
"""2712: мемы creatorset (зелёный фон) → полосы «мем в офисе» 1080×750 и наклейки 1080×1100 с белым контуром.
  python prep_2712_memes.py [мем …]
Наклейка — одно видео 2160×1100: слева цвет, справа маска (h264 вместо PNG: читается в разы быстрее)."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import core.qos  # noqa: F401
import cv2
import numpy as np

import build_2712_kolibri as K

CS = K.ROOT / "downloads" / "2712" / "cs"
SZ = {"scream": (864, 1080), "stare": (1080, 1080), "bdog": (1080, 1080), "monkey": (1080, 1080), "crunch": (864, 1080), "scuba": (606, 1080),
      "tired": (1080, 1080), "evil": (1174, 1080), "clap": (720, 1300), "goat": (1920, 1080)}
# полоса: масштаб, верх (None — по габаритам зверя), край; наклейка: масштаб
FIT = {"scream": (.74, -28), "stare": (.78, -92), "crunch": (.78, -60), "monkey": (1.0, -230), "evil": (.92, 0), "tired": (.92, -110)}
ST = {"scream": .95, "stare": 1.02, "crunch": .98, "monkey": 1.0, "evil": .92, "tired": 1.0}
BGS = {"office1": 3.2, "office2": 4.0, "office3": 3.2, "desk4": 7.0, "desk5": 6.0, "desk6": 7.0}
NMAX = 246


def load(m: str):
    if m in ("cat", "kit"):
        f, a, _ = K.meme(m)
        return f[:NMAX], a[:NMAX]
    w, h = SZ[m]
    f = K.frames(CS / f"{m}.mp4", w, h, "rgb24", 3)[:NMAX]
    out, al = np.empty_like(f), np.empty(f.shape[:3], np.uint8)
    k3 = np.ones((3, 3), np.uint8)
    lo, wd, ad = (6.0, 34, 0) if m == "evil" else (24.0, 70, 6)      # светлая шерсть ловит зелёный отсвет — режем строже
    lut = np.clip(255 - (np.arange(256) - lo) * 255 / wd, 0, 255).astype(np.uint8)     # насколько зелёный выше красного и синего → маска
    for i, x in enumerate(f):
        c0, g, c2 = cv2.split(x)
        o = cv2.max(c0, c2)
        al[i] = cv2.GaussianBlur(cv2.erode(cv2.LUT(cv2.subtract(g, o), lut), k3), (3, 3), 0)
        out[i] = cv2.merge([c0, cv2.min(g, cv2.add(o, ad)), c2])
    return out, al


def nv(p, w, h):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "30", "-i", "-", *K.NVQ, str(p)], stdin=subprocess.PIPE)


def place(m, al, hh, sticker):
    """Масштаб, центр x, верх на холсте 1080×hh."""
    H, W = al.shape[1:]
    if sticker and m in ST:                               # зверь обрезан снизу — низ кадра = низ экрана
        s = ST[m]
        return s, (W * s / 2 if m == "tired" else 540), hh - H * s + 2
    if m in FIT and not sticker:
        s, top = FIT[m]
        return s, (W * s / 2 if m == "tired" else 540), top
    u = (al[::5] > 128).any(0)
    ys, xs = np.where(u.any(1))[0], np.where(u.any(0))[0]
    y0, y1, x0, x1 = ys[0], ys[-1], xs[0], xs[-1]
    s = min((hh * (.80 if sticker else .92)) / (y1 - y0), (900 if sticker else 1000) / (x1 - x0), 2.0)
    cut = y1 >= H - 3
    bottom = hh + 2 if cut else hh - (330 if sticker else 12)          # целый зверь стоит выше подписи приложения
    if sticker and not cut:
        s = min(s, (hh - 330) / (y1 - y0))
    if m == "kit":                                        # второй котёнок входит из-за края записи — край записи = край экрана
        return s, 1083 - (x1 - W / 2) * s, bottom - y1 * s
    return s, 540 - ((x0 + x1) / 2 - W / 2) * s, bottom - y1 * s


def one(m: str) -> str:
    fg, al = load(m)
    s, cx, top = place(m, al, 750, False)
    H, W = al.shape[1:]

    def warp(sc, x, y, hh):
        M = np.float32([[sc, 0, x - W * sc / 2], [0, sc, y]])
        for f, a in zip(fg, al):
            yield (cv2.warpAffine(f, M, (1080, hh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), cv2.warpAffine(a, M, (1080, hh), flags=cv2.INTER_LINEAR))

    def mix(c, a, bg):
        k = a.astype(np.float32) / 255
        return cv2.blendLinear(c, bg, k, 1 - k)
    bgs = [cv2.GaussianBlur(cv2.cvtColor(cv2.imread(str(K.WK / "bg" / f"{b}.jpg")), cv2.COLOR_BGR2RGB), (0, 0), sg) for b, sg in BGS.items()]
    ps = [nv(K.PAN / f"{m}_{b}.mp4", 1080, 750) for b in BGS]
    for c, a in warp(s, cx, top, 750):                    # зверь масштабируется один раз на все шесть фонов
        for p, bg in zip(ps, bgs):
            p.stdin.write(mix(c, a, bg).tobytes())
    s2, cx, top = place(m, al, 1100, True)
    q = nv(K.PAN / f"{m}_st.mp4", 2160, 1100)
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
    white = np.full((1100, 1080, 3), 255, np.uint8)
    for c, a in warp(s2, cx, top, 1100):
        o = cv2.max(cv2.GaussianBlur(cv2.dilate(a, el), (5, 5), 0), a)
        q.stdin.write(np.hstack([mix(c, a, white), cv2.merge([o, o, o])]).tobytes())
    for p in [*ps, q]:
        p.stdin.close()
    assert all([p.wait() == 0 for p in [*ps, q]])
    wav = K.PAN / f"{m}.wav"
    src = {"cat": K.MEM / "cat.wav", "kit": K.MEM / "kittens.wav"}.get(m, CS / f"{m}.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-ar", "44100", "-ac", "2", str(wav)], check=True)
    return f"{m}: {len(fg)} кадров, полоса ×{s:.2f}, наклейка ×{s2:.2f}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with ThreadPoolExecutor(int(sys.argv.pop(1)) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1) as ex:
        for r in ex.map(one, sys.argv[1:] or [*SZ, "cat", "kit"]):
            print(r, flush=True)
