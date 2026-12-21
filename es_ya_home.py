"""Яндекс «ES YA»: главная ya.ru и строка состояния iPhone — пиксели из исходника (кадр 15,6 с), как на референсе.

Новогодняя главная (гирлянда, игрушка, «Создайте свою игрушку!», погода, «Найдётся всё») и настоящие значки iOS
(время, сеть, Wi-Fi, батарея) берутся из записи экрана в исходном ролике — не перерисовываются.
  - home_png()      — экран главной 964×2088 (островок убран: его рисует корпус Device);
  - fix_status(arr) — строку состояния любого нашего экрана заменяет на настоящую (значки как у Apple);
  - avatar()        — аватар-пёс из шапки главной (для шапки выдачи).
"""
from __future__ import annotations

import io
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "downloads/es_ya/src.mp4"
CACHE = ROOT / "output/_work/es_ya/fix"
T_HOME = 15.6
X0, Y0, SRC_W = 58, 913, 966          # экран телефона в кадре исходника
SW, SH = 964, 2088                     # наш экран
BG = (22, 21, 24)                      # фон главной в исходнике
STATUS_H = 150


@lru_cache(1)
def _frame() -> np.ndarray:
    p = CACHE / f"src_{T_HOME}.png"
    if not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(T_HOME), "-i", str(SRC), "-frames:v", "1", str(p)], check=True)
    return np.asarray(Image.open(p).convert("RGB"))


@lru_cache(1)
def _screen() -> np.ndarray:
    """Экран из исходника в наших координатах (ширина 964), от верхнего края до низа кадра."""
    fr = _frame()
    crop = Image.fromarray(fr[Y0:1920, X0:X0 + SRC_W])
    k = SW / SRC_W
    return np.asarray(crop.resize((SW, int(round(crop.height * k))), Image.LANCZOS)).copy()


def _glyphs(region: tuple[int, int, int, int]) -> tuple[np.ndarray, int, int]:
    """Белые значки строки состояния как альфа (фон исходника вычитается); region — в координатах нашего экрана."""
    s = _screen().astype(np.float32)
    x0, y0, x1, y1 = region
    lum = s[y0:y1, x0:x1].mean(axis=2)
    a = np.clip((lum - 24) / (250 - 24), 0, 1)
    return a, x0, y0


@lru_cache(1)
def status_layers():
    """(альфа, x, y) для времени и значков справа (сеть, Wi-Fi, батарея)."""
    return [_glyphs((60, 20, 330, 130)), _glyphs((640, 20, 940, 130))]


@lru_cache(1)
def home_png() -> bytes:
    scr = _screen()
    out = np.empty((SH, SW, 3), np.uint8)
    out[:] = BG
    h = min(SH, scr.shape[0])
    out[:h] = scr[:h]
    # островок рисует корпус — в картинке экрана закрашиваем фоном
    isl = out[20:140, 300:664]
    dark = isl.astype(int).sum(axis=2) < 40
    isl[dark] = BG
    # низ кадра исходника (после строки поиска) — пусто, ровный фон
    out[1000:] = BG
    # скруглённые углы экрана исходника (чёрная рамка) — фоном, углы рисует корпус Device
    corner = out[:150].astype(int).sum(axis=2) < 25
    corner[:, 160:804] = False
    out[:150][corner] = BG
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, "PNG")
    return buf.getvalue()


AV_SRC = (862, 230, 46)                # круг аватара-пса на главной (центр x, y, радиус) в наших координатах
AV_DST = (856, 233, 55)                # круг аватара в шапке выдачи (es_ya_screen .av)


@lru_cache(1)
def avatar() -> tuple[np.ndarray, np.ndarray]:
    """Аватар-пёс с главной под размер шапки выдачи: (RGB, альфа круга)."""
    cx, cy, r = AV_SRC
    k = 1.0                            # берём круг целиком, без тёмной обводки
    crop = Image.fromarray(_screen()[cy - r:cy + r, cx - r:cx + r])
    d = 2 * AV_DST[2]
    rgb = np.asarray(crop.resize((d, d), Image.LANCZOS)).astype(np.float32)
    yy, xx = np.mgrid[0:d, 0:d] + 0.5
    al = np.clip(AV_DST[2] - np.hypot(xx - d / 2, yy - d / 2) + 0.5, 0, 1).astype(np.float32)
    return rgb, al


def fix_status(arr: np.ndarray) -> np.ndarray:
    """Строка состояния нашего экрана → фон + настоящие значки iOS из исходника."""
    out = arr.copy()
    bg = out[STATUS_H // 2, 12].astype(np.float32)
    out[:STATUS_H] = bg.astype(np.uint8)
    for a, x, y in status_layers():
        h, w = a.shape
        reg = out[y:y + h, x:x + w].astype(np.float32)
        out[y:y + h, x:x + w] = (reg * (1 - a[..., None]) + 255 * a[..., None]).astype(np.uint8)
    return out


def fix_screen(arr: np.ndarray) -> np.ndarray:
    """Строка состояния как у Apple; в шапке выдачи — аватар-пёс, как в исходнике."""
    out = fix_status(arr)
    cx, cy, r = AV_DST
    px = out[cy - 14, cx].astype(int)              # голова силуэта-заглушки .av (#7d7c82)
    if abs(px[0] - 125) < 6 and abs(px[1] - 124) < 6 and abs(px[2] - 130) < 6:
        rgb, al = avatar()
        reg = out[cy - r:cy + r, cx - r:cx + r].astype(np.float32)
        out[cy - r:cy + r, cx - r:cx + r] = (reg * (1 - al[..., None]) + rgb * al[..., None]).astype(np.uint8)
    return out


# ---------- Safari: набор «ya.ru» (11,75–14,88) — настоящая запись из исходника, мусор убран ----------
SAF_BOX = (137, 65, 962, 1852)          # экран телефона в кадре исходника 12,3–14,4 с (клавиатура: x 137–961, низ 1852)
SAF_T = {"saf0": 12.8, "saf1": 13.4, "saf2": 14.0}


def _src_frame(t: float) -> np.ndarray:
    p = CACHE / f"src_{t}.png"
    if not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(SRC), "-frames:v", "1", str(p)], check=True)
    x0, y0, x1, y1 = SAF_BOX
    return np.asarray(Image.open(p).convert("RGB"))[y0:y1, x0:x1].copy()


@lru_cache(1)
def safari_pngs() -> dict:
    """saf0 — пустая строка «Веб-поиск или имя сайта», saf1 — «ya.ru — Яндекс — быстрый поиск», saf2 — «ya.ru».
    Убрано: «Избранное/Кинопоиск», отчёт о трекерах, список для чтения, подсказки Google, история и вкладки."""
    c0, c1, c2 = (_src_frame(SAF_T[k]) for k in ("saf0", "saf1", "saf2"))
    s0 = c0.copy()
    s0[235:1043] = 0                      # под вкладками Safari и над строкой адреса — чёрный, как пустая страница
    s0[1140:] = c2[1140:]                 # клавиатура из чистого кадра (в 12,8 за ней просвечивал список и синее пятно)
    s0[1540:1645, 670:820] = c0[1540:1645, 670:820]   # но клавиша ввода серая — строка ещё пустая
    s1 = c1.copy(); s1[272:1036] = 0      # оставляем верхнюю подсказку «Яндекс — быстрый поиск в интернете · ya.ru»
    s1[1045:1100, 686:707] = 0            # буква списка между строкой адреса и крестиком
    s2 = c2.copy(); s2[272:1036] = 0
    out = {}
    for k, a in (("saf0", s0), ("saf1", s1), ("saf2", s2)):
        im = Image.fromarray(a).resize((SW, SH), Image.LANCZOS)
        b = io.BytesIO(); im.save(b, "PNG")
        out[k] = b.getvalue()
    return out


SEQ_T0, SEQ_T1 = 12.72, 14.40            # живая запись набора в Safari (до 12,72 — анимация открытия, после 14,40 — уход)
# полосы списка подсказок, которые оставляем (y в кадре исходника, внутри SAF_BOX); остальное — мусор (Google, youtube,
# yatoro, yesasia, refund-afisha, ya.u, история «Как рассмешить…», sso, «Авторизация»)
SEQ_BANDS = [(12.90, []),                                         # стартовая: «Избранное · Кинопоиск», без отчёта и списка
             (13.02, [(364, 476)]),                                # «y»
             (13.22, [(364, 476), (610, 722), (724, 836)]),        # y · yandex · yandex почта
             (13.50, [(374, 486), (498, 610), (610, 722)]),        # ya Яндекс · yandex · yandex почта
             (13.94, [(702, 814), (816, 928)]),                    # ya. / ya.r · ya.ru почта
             (99.0, [(364, 476)])]                                 # ya.ru


def _field_geom(fin: np.ndarray) -> dict:
    """Строка адреса чистого кадра «ya.ru|»: буквы y a . r u, курсор, ряды поля."""
    reg = fin[1025:1120, 20:600].astype(int)
    white = reg.min(2) > 150
    rows = np.where(white.any(1))[0]
    cols = white[:, :300].any(0)
    runs, x = [], 0
    while x < 300:
        if cols[x]:
            a = x
            while x < 300 and cols[x]:
                x += 1
            runs.append((a, x))
        x += 1
    assert len(runs) == 5, runs                              # y a . r u
    cur = (reg[..., 2] - reg[..., 0] > 60) & (reg[..., 2] > 150)
    cr, cc = np.where(cur)
    y0 = min(rows.min(), cr.min()) - 3 + 1025
    y1 = max(rows.max(), cr.max()) + 4 + 1025
    return {"runs": [(a + 20, b + 20) for a, b in runs], "cur": (cc.min() + 20, cc.max() + 21), "y": (y0, y1)}


def _field_typed(out: np.ndarray, fr: np.ndarray, fin: np.ndarray, G: dict) -> None:
    """Набор без автодополнения: в строке адреса только набранные буквы + курсор (юзер 16.12: «ввод ya уже стоит»).
    Сколько набрано — по началу синей подсветки автодополнения в исходнике. Ниже строки — клавиатура чистого кадра
    (всплывающие клавиши обрезались строкой адреса — «кусок серого»)."""
    y0, y1 = G["y"]
    XR = 612
    src = fr[y0:y1, :XR].astype(int)
    hl = (src[..., 2] - src[..., 0] > 40) & (src[..., 2] > 90)
    xs = np.where(hl.sum(0) > 3)[0]
    if len(xs) == 0:
        return                                                  # подсветки нет — уже «ya.ru|»
    k = sum(1 for a, b in G["runs"] if b <= xs.min() + 3)       # букв набрано до подсветки
    x_a = G["runs"][0][0] - 3
    bg = fin[y0:y1, 400:401]                                    # фон поля по рядам
    reg = np.repeat(bg, XR - x_a, 1).copy()
    if k:
        xe = G["runs"][k - 1][1] + 1
        reg[:, :xe - x_a] = fin[y0:y1, x_a:xe]
        c0, c1 = G["cur"]
        nc0 = xe + (c0 - G["runs"][4][1] - 1)
        reg[:, nc0 - x_a:nc0 - x_a + (c1 - c0)] = fin[y0:y1, c0:c1]
    out[1040:] = fin[1040:]                                     # строка адреса с крестиками и клавиатура — чистые
    out[y0:y1, x_a:XR] = reg


def _seq_fix(fr: np.ndarray, t: float, kb: np.ndarray, fin: np.ndarray | None = None) -> np.ndarray:
    out = fr.copy()
    if t < SEQ_BANDS[0][0]:
        out[600:1043] = np.median(fr[585:598, 300:700].reshape(-1, 3), 0).astype(np.uint8)   # отчёт и «Список для чтения» — цветом фона страницы
        out[1140:] = kb                                            # клавиатура без просвечивающего списка
        out[1540:1645, 670:820] = fr[1540:1645, 670:820]           # клавиша ввода серая — строка пустая
        return out
    bands = next(b for tb, b in SEQ_BANDS if t < tb)
    out[272:1040] = 0
    y = 290
    for a, b in bands:
        out[y:y + b - a] = fr[a:b]
        y += b - a
    if t < 13.94:
        out[1045:1100, 686:707] = 0                                # буква списка между строкой адреса и крестиком
    if fin is not None:
        _field_typed(out, fr, fin, _field_geom(fin))
    return out


@lru_cache(1)
def safari_seq() -> tuple:
    """Кадры записи набора «ya.ru» в Safari 12,72–14,40 с (25 к/с), чистые, в размере нашего экрана: ((t, png), ...)."""
    import os, pickle
    pk = CACHE / "saf_seq_v2.pkl"
    if pk.exists():
        return pickle.loads(pk.read_bytes())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "12.2", "-t", "2.4", "-i", str(SRC), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 1920, 1080, 3)
    x0, y0, x1, y1 = SAF_BOX
    kb = _src_frame(SAF_T["saf2"])[1140:]
    fin = fr[int(round((14.28 - 12.2) * 25)), y0:y1, x0:x1]         # чистый «ya.ru|» — буквы и курсор для набора
    seq = []
    for i in range(len(fr)):
        t = round(12.2 + i / 25, 2)
        if SEQ_T0 - 1e-6 <= t <= SEQ_T1 + 1e-6:
            a = _seq_fix(fr[i, y0:y1, x0:x1], t, kb, fin)
            b = io.BytesIO(); Image.fromarray(a).resize((SW, SH), Image.LANCZOS).save(b, "PNG", compress_level=1)
            seq.append((t, b.getvalue()))
    seq = tuple(seq)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = pk.with_suffix(f".{os.getpid()}.tmp"); tmp.write_bytes(pickle.dumps(seq)); os.replace(tmp, pk)
    return seq


def seq_at(t: float) -> bytes:
    seq = safari_seq()
    i = int((min(max(t, SEQ_T0), SEQ_T1) - SEQ_T0) * 25 + 1e-6)
    return seq[min(i, len(seq) - 1)][1]


def is_raw(png: bytes) -> bool:
    """Экран целиком из исходника (строку состояния не трогаем)."""
    return png is home_png() or any(png is v for v in safari_pngs().values()) or any(png is v for _, v in safari_seq())


def patch_states(st: dict) -> dict:
    """Главная — новогодняя из исходника; набор «ya.ru» в Safari — чистая запись из исходника."""
    st = dict(st)
    st["home"] = home_png()
    st["safari_home"] = home_png()
    st.update(safari_pngs())
    return st


if __name__ == "__main__":
    out = CACHE / "home_new.png"
    out.write_bytes(home_png())
    a = np.asarray(Image.open(io.BytesIO(home_png())).convert("RGB"))
    print(out, a.shape)
