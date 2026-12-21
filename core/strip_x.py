"""Trade Alpha: убрать плечо «10×» со скринов приложения (Карина 15.12: «без иксов в скринах и тексте»).

- серые плашки «40×» рядом с тикером → закрашиваем фоном строки;
- синие «↗ Long 10×» → плашка укорачивается до «↗ Long» (левая часть + родной правый край).
  python core/strip_x.py <in.png> <out.png>
"""
from __future__ import annotations

import sys

import numpy as np
from PIL import Image
from scipy import ndimage


def _pills(a: np.ndarray, color: np.ndarray, tol: int, wmin: float, wmax: float, hmin: float, hmax: float):
    m = (np.abs(a.astype(np.int16) - color).max(2) <= tol)
    m = ndimage.binary_closing(m, iterations=2)
    lab, n = ndimage.label(m)
    out = []
    for sl in ndimage.find_objects(lab):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if hmin <= h <= hmax and wmin <= w <= wmax and 1.3 < w / h < 6:
            out.append((sl[1].start, sl[0].start, sl[1].stop, sl[0].stop))
    return out


def strip(im: Image.Image) -> tuple[Image.Image, int]:
    a = np.array(im.convert("RGB"))
    H, W = a.shape[:2]
    s = W / 1177                                            # размеры плашек — по ширине скрина
    dark = a[:, :, :].mean() < 110
    n = 0
    # 1) серые «40×» у тикера: цвет плашки чуть светлее/темнее фона
    greys = [[43, 43, 43], [37, 37, 31]] if dark else [[236, 236, 236]]
    boxes = {b for g in greys for b in _pills(a, np.array(g), 7, 55 * s, 115 * s, 34 * s, 56 * s)}
    for x0, y0, x1, y1 in sorted(boxes):
        bg = a[(y0 + y1) // 2, min(W - 1, x1 + int(6 * s))].copy()
        a[y0 - 2:y1 + 2, x0 - 2:x1 + 2] = bg
        n += 1
    # 2) синие «↗ Long 10×»: оставляем «↗ Long»
    blue = np.array([31, 103, 247])
    for x0, y0, x1, y1 in _pills(a, blue, 40, 150 * s, 330 * s, 30 * s, 60 * s):
        reg = a[y0:y1, x0:x1].astype(np.int16)
        txt = (np.abs(reg - blue).max(2) > 60).any(0)          # колонки с буквами
        cols = np.where(txt)[0]
        if len(cols) < 4:
            continue
        words, start, prev = [], cols[0], cols[0]
        for c in cols[1:]:
            if c - prev > 9 * s:
                words.append((start, prev))
                start = c
            prev = c
        words.append((start, prev))
        if len(words) < 3:
            continue
        cut = x0 + words[-2][1] + int(14 * s)                 # конец «Long» + поле
        cap = int((y1 - y0) / 2) + 2                           # родной скруглённый правый край
        bgc = a[(y0 + y1) // 2, min(W - 1, x1 + int(8 * s))].copy()
        right = a[y0 - 2:y1 + 2, x1 - cap:x1 + 2].copy()
        a[y0 - 2:y1 + 2, cut:x1 + 2] = bgc
        a[y0 - 2:y1 + 2, cut:cut + right.shape[1]] = right
        n += 1
    return Image.fromarray(a), n


if __name__ == "__main__":
    out, k = strip(Image.open(sys.argv[1]))
    out.save(sys.argv[2])
    print(k, "плашек убрано")
