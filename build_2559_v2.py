#!/usr/bin/env python3
"""POST-2559 переводчик · v2 (23.12): «карусель от лица эксперта» на своих кадрах Flow — 4 поездки (девушка + город).

Юзер: «надо по факту делать уникально, много вариаций, но по-умному» + «генерация для меня долгий процесс» → минимум
прогонов Flow (output/_work/2559/v2/PROMPTS_2559_v2.md: 4 × (лицо + H1/H2 + P1–P9)), а разнообразие — сборкой:
- одна карусель = одна поездка (одна девушка, один город, один вайб);
- заголовки: 24 из v1 (11 из ТЗ + свои) + свои с городом; приложения — общие + местные (Naver Map, KakaoT, BiTaksi…),
  переводчик всегда в середине (настоящая страница App Store, светлая/тёмная, разная обрезка), строки — про язык города;
- 3 раскладки (сверху / снизу / иконка сверху + строки снизу) × 2 стиля текста (обводка / мягкая тень);
- план всего набора до сборки: у любых двух каруселей не больше 2 общих фото, каждое фото — равномерно.

Кадры: output/_work/2559/v2/frames/<T1..T4>/<H1|H2|P1..P9>/*.jpg (раскладка выгрузок Flow — sort_frames.py).

  python build_2559_v2.py test            # 2 карусели (разные поездки) + 1 ролик → output/_work/2559/test
  python build_2559_v2.py car [N]         # → output/2559_translator_carousel_v2_300
  python build_2559_v2.py vid [N]         # → output/2559_translator_YT_v2_200 (ролики из каруселей 1..N)
"""
from __future__ import annotations

import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2559_translator as V1  # noqa: E402
import build_2560_translator as B60  # noqa: E402  (второй стиль текста — мягкая тень)
import build_essenherb as E  # noqa: E402
from core.carousel_gpu import Slides  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

WORK = ROOT / "output" / "_work" / "2559"
V2 = WORK / "v2"
FR = Path(os.environ.get("F2559_FRAMES", V2 / "frames"))          # переопределение — для пробного прогона
TEST = Path(os.environ.get("F2559_TEST", WORK / "test"))
OUT_CAR = ROOT / "output" / "2559_translator_carousel_v2_300"
OUT_VID = ROOT / "output" / "2559_translator_YT_v2_200"

# ---------------------------------------------------------------- поездки
TRIPS = {
    "T1": dict(city="tokyo", lang="japanese",
               apps=["google_maps", "japan_transit", "uber", "airalo", "booking", "flighty", "getyourguide"]),
    "T2": dict(city="seoul", lang="korean",
               apps=["naver_map", "kakao_t", "airalo", "booking", "flighty", "getyourguide", "hostelworld"]),
    "T3": dict(city="istanbul", lang="turkish",
               apps=["google_maps", "bitaksi", "uber", "airalo", "booking", "flighty", "whatsapp", "getyourguide"]),
    "T4": dict(city="lisbon", lang="portuguese",
               apps=["google_maps", "citymapper", "bolt", "uber", "airalo", "booking", "hostelworld", "flighty",
                     "whatsapp", "getyourguide"]),
}
# сцена → для каких фонов подходит (слоты как в v1: city/phone/train/airport/hotel/food)
SLOT = {"airport": ["P1", "P2"], "phone": ["P2", "P6"], "city": ["P3", "P7", "P9"], "train": ["P5", "P8"],
        "hotel": ["P6"], "food": ["P4", "P9"]}
COVER = ["H1", "H2"]
CLOSE_SC = ["H1", "H2", "FACE", "P7", "P1"]

# местные приложения: (подпись, [строки], [слоты]) — иконки в downloads/translator_app/other_apps/<ключ>.png
LOCAL = {
    "naver_map": ("naver map", [["google maps barely works in korea.", "naver map has every bus, exit and café"],
                                ["which subway exit, which bus stop,", "even which car to board"]], ["city", "train"]),
    "kakao_t": ("kakao t", [["taxis in seoul run on kakao t.", "type the address, zero korean needed"],
                            ["the price shows before the car comes.", "no awkward meter talk"]], ["city"]),
    "japan_transit": ("japan travel by navitime", [["tells me the line, the platform", "and which car stops by the exit"],
                                                ["tokyo has 13 metro lines.", "this app picks the right one for me"]],
                      ["train"]),
    "bitaksi": ("bitaksi", [["yellow taxis by app, price on the screen,", "no \"my meter is broken\" story"]], ["city"]),
}
GROUP_ADD = {"naver_map": "map", "kakao_t": "ride", "japan_transit": "route", "bitaksi": "ride"}
APPS = {**V1.APPS, **LOCAL}
GROUP = {**V1.GROUP, **GROUP_ADD}

TITLES_CITY = [
    ["apps that got me through {city}", "without speaking a word of {lang}"],
    ["my phone setup for {city}", "when i can't read a single sign"],
    ["first solo trip to {city}?", "download these on the plane"],
    ["what's on my phone", "for a week alone in {city}"],
    ["{city} solo, zero {lang}.", "these apps did the talking"],
]
TR_LINES = [["point the camera at a {lang} menu", "and it's in english right on the screen"],
            ["ticket machine fully in {lang}?", "camera on it. done before the line sighs"],
            ["i talk, it answers in {lang}.", "taxi drivers, hosts, pharmacists"],
            ["works offline too.", "airport wifi can't humble me anymore"],
            ["voice for conversations, camera for signs.", "it's the app i open the most in {city}"],
            ["no more dinner roulette in {city}.", "i finally know what i'm ordering"]]
LAYOUTS = ["top", "bottom", "split"]
STYLES = ["outline", "soft"]


def frames() -> dict[str, dict[str, list[str]]]:
    out = {}
    for tk in TRIPS:
        out[tk] = {sc: sorted(str(p) for p in (FR / tk / sc).glob("*.jpg")) for sc in COVER + [f"P{i}" for i in range(1, 10)]}
        # кадры, где видно её лицо (самолёт/такси/кофе вышли с ней) — тоже кандидаты в обложку
        fl = FR / "faces.txt"
        extra = [str(FR / ln.strip()) for ln in fl.read_text(encoding="utf-8").splitlines()
                 if ln.strip().startswith(tk + "/")] if fl.exists() else []
        out[tk]["FACE"] = [p for p in extra if Path(p).exists()]
    return out


def noemo(s: str) -> str:
    return "".join(ch for ch in s if ord(ch) < 0x2190 or ch in "’“”—").replace("\ufe0f", "").strip()


def fill(lines: list[str], trip: dict) -> list[str]:
    return [ln.replace("{city}", trip["city"]).replace("{lang}", trip["lang"]) for ln in lines]


# ---------------------------------------------------------------- план
def plan(n: int, seed: int = 25592) -> list[dict]:
    """Весь набор сразу: поездки по кругу; у двух каруселей одной поездки ≤ 2 общих фото; фото — по наименьшему счёту."""
    fr = frames()
    rng = random.Random(seed)
    use: dict[str, int] = {}
    sets: dict[str, list[set]] = {tk: [] for tk in TRIPS}
    seen_keys: set = set()
    titles = V1.TITLES + TITLES_CITY
    out = []

    def pick(tk, scenes, taken):
        c = [p for sc in scenes for p in fr[tk].get(sc, []) if p not in taken]
        if not c:
            c = [p for sc in fr[tk] for p in fr[tk][sc] if p not in taken and sc not in COVER + ["FACE"]]
        m = min(use.get(p, 0) for p in c)
        ch = rng.choice([p for p in c if use.get(p, 0) <= m])
        taken.add(ch)
        return ch

    # каруселей на поездку — по числу кадров (у кого кадров больше, тому и каруселей больше), вперемешку
    size = {tk: len({p for v in fr[tk].values() for p in v}) for tk in TRIPS}
    size = {tk: s for tk, s in size.items() if s >= 9 and tk in os.environ.get("F2559_TRIPS", "T2")}      # одна героиня (юзер 23.12): Корея
    tot = sum(size.values())
    quota = {tk: round(n * s / tot) for tk, s in size.items()}
    quota[max(size, key=size.get)] += n - sum(quota.values())
    seq = [tk for tk in size for _ in range(quota[tk])]
    rng.shuffle(seq)
    print("каруселей по поездкам:", quota, "кадров:", size, flush=True)
    for i in range(n):
        tk = seq[i]
        trip = TRIPS[tk]
        best = None
        for attempt in range(400):
            five = rng.random() < 0.4
            k = 4 if five else 3
            names, groups = [], set()
            for a in rng.sample(trip["apps"], len(trip["apps"])):
                if GROUP[a] in groups:
                    continue
                names.append(a); groups.add(GROUP[a])
                if len(names) == k:
                    break
            tpos = rng.choice([1, 2]) if not five else rng.choice([2, 2, 1])
            title = rng.choice(titles)
            key = (tk, tuple(names), tpos, tuple(title))
            if key in seen_keys:
                continue
            taken: set = set()
            ph = {"cover": pick(tk, COVER + ["FACE"], taken)}
            for a in names:                               # иконка + строки не ложатся на её лицо/руки — лица только на обложке/финале
                ph[a] = pick(tk, [sc for s in APPS[a][2] for sc in SLOT[s]], taken | set(fr[tk]["FACE"]) | {
                    p for sc in COVER for p in fr[tk].get(sc, [])})
                taken.add(ph[a])
            # слайд переводчика: карточка стора по центру — фон без её лица (иначе карточка режет лицо)
            ph["tr"] = pick(tk, SLOT["food"] + SLOT["city"] + SLOT["train"], taken | set(fr[tk]["FACE"]))
            taken.add(ph["tr"])
            if not five:
                ph["close"] = pick(tk, CLOSE_SC, taken)
            sh = max((len(taken & s) for s in sets[tk]), default=0)
            if best is None or sh < best[0]:
                best = (sh, five, names, tpos, title, ph, taken, key)
            if sh <= 2:
                break
        sh, five, names, tpos, title, ph, taken, key = best
        seen_keys.add(key)
        sets[tk].append(taken)
        for p in taken:
            use[p] = use.get(p, 0) + 1
        order = names[:tpos] + ["translator"] + names[tpos:]
        title = fill([t.replace("{n}", str(len(order))) for t in title], trip)
        lay, style = rng.choice(LAYOUTS), STYLES[i % 2]
        if style == "soft":                                   # у мягкого стиля нет эмодзи-шрифта → без эмодзи
            title = [noemo(x) for x in title]
        sub = rng.choice(V1.SUBS)
        slides = [{"kind": "cover", "photo": ph["cover"], "lines": title, "sub": noemo(sub) if style == "soft" else sub,
                   "cy": rng.uniform(0.3, 0.5)}]
        for j, a in enumerate(order, 1):
            if a == "translator":
                slides.append({"kind": "tr", "photo": ph["tr"], "label": f"{j}. {rng.choice(V1.TR_LABEL)}",
                               "lines": fill(rng.choice(TR_LINES), trip), "theme": rng.choice(["light", "dark"]),
                               "crop": rng.choice([1340, 1460, 1560]), "cy": rng.uniform(0.4, 0.6)})
            else:
                lab, lines, _ = APPS[a]
                slides.append({"kind": "app", "app": a, "photo": ph[a], "label": f"{j}. {lab}",
                               "lines": rng.choice(lines), "cy": rng.uniform(0.35, 0.6)})
        if not five:
            cl = rng.choice(V1.CLOSE)
            slides.append({"kind": "close", "photo": ph["close"], "lines": [noemo(x) for x in cl] if style == "soft" else cl,
                           "cy": rng.uniform(0.35, 0.6)})
        out.append({"i": i + 1, "trip": tk, "slides": slides, "seed": rng.randrange(1 << 30), "shared": sh,
                    "layout": lay, "style": style, "icon_px": rng.choice([132, 144, 156]),
                    "top_jit": rng.randint(-14, 14)})
    return out


# ---------------------------------------------------------------- сборка: раскладки поверх v1
def shade_bottom(S: Slides, t, h: int, k: float) -> None:
    import torch
    g = torch.linspace(0, k, h, device=S.dev)[None, :, None]
    t[:, S.H - h:, :] *= (1 - g)


def render(S: Slides, car: dict, fmt: str) -> list:
    """Как v1.render, но раскладка карусели: top — всё сверху (v1); bottom — блок у нижней границы рамки;
    split — иконка и название сверху, строки снизу. Слайд переводчика — всегда страница App Store по центру."""
    if car["layout"] == "top":
        return V1._render_v1(S, car, fmt)
    import random as _r
    rng = _r.Random(car["seed"])
    W, H = S.W, S.H
    y0 = (104 if fmt == "34" else 250) + car["top_jit"]
    ybot = round(H * 0.78) if fmt == "34" else 1536
    k = 1.0 if fmt == "34" else 1.12
    res = []
    for j, s in enumerate(car["slides"]):
        if s["kind"] in ("cover", "close", "tr"):          # обложка/финал/переводчик — как в v1
            res.append(V1._render_v1(S, {**car, "slides": [s], "seed": car["seed"] + 31 * j}, fmt)[0])
            continue
        t = S.photo(Path(s["photo"]), cy=s["cy"], rng=rng, zoom=(1.0, 1.12))
        if car["layout"] == "bottom":
            shade_bottom(S, t, int(H * 0.5), 0.36)
            ipx = round(car["icon_px"] * k)
            ic = V1.icon_layer(s["app"], ipx)
            lab_h, lin_h = round(60 * k * 1.3), round(44 * k * 1.3) * len(s["lines"])
            top = ybot - (ipx + 22 + lab_h + 22 + lin_h) - 8
            V1.paste(S, t, ic, W // 2 - ic.width // 2, top - 24)
            b = S.text(t, [s["label"]], round(60 * k), W // 2, top + ipx + 22)
            S.text(t, s["lines"], round(44 * k), W // 2, b[3] + 22)
        else:  # split
            V1.shade_top(S, t, int(H * 0.36), 0.30)
            shade_bottom(S, t, int(H * 0.34), 0.34)
            ipx = round(car["icon_px"] * k)
            ic = V1.icon_layer(s["app"], ipx)
            V1.paste(S, t, ic, W // 2 - ic.width // 2, y0 - 24)
            S.text(t, [s["label"]], round(60 * k), W // 2, y0 + ipx + 22)
            lin_h = round(46 * k * 1.3) * len(s["lines"])
            S.text(t, s["lines"], round(46 * k), W // 2, ybot - lin_h - 10)
        res.append(t)
    return res


_S: dict = {}


def slides_for(fmt: str, style: str) -> Slides:
    key = (fmt, style)
    if key not in _S:
        tl = E.text_layer if style == "outline" else B60.text_layer_factory("soft")
        if fmt == "34":
            _S[key] = Slides(W=1080, H=1440, text_layer=tl, add_shadow=add_shadow)
        else:
            _S[key] = Slides(W=1080, H=1920, text_layer=tl, add_shadow=add_shadow, safe=(144, 936, 204, 0.80))
    return _S[key]


def build_cars(cars: list[dict], out: Path, threads: int = 6) -> None:
    out.mkdir(parents=True, exist_ok=True)

    def one(c):
        if all((out / f"sort_{k}_{c['i']}_1.jpg").exists() for k in range(1, 7)):
            return
        S = slides_for("34", c["style"])
        for k, t in enumerate(render(S, c, "34"), 1):
            V1.save_ok(S, t, out / f"sort_{k}_{c['i']}_1.jpg", quality=94, grain=1.2, seed=c["seed"] + k)
    with ThreadPoolExecutor(threads) as ex:
        for n, _ in enumerate(ex.map(one, cars), 1):
            V1.prog("2559 v2 · карусели 3:4", n, len(cars))
            if n % 25 == 0:
                print(f"  карусели {n}/{len(cars)}", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    # v1-функции работают с нашими приложениями и нашим render
    V1.APPS, V1.GROUP = APPS, GROUP
    V1._render_v1 = V1.render
    V1.render = render
    V1.slides_obj = lambda fmt: slides_for(fmt, "outline")
    cars = plan(300)
    (V2 / "plan.json").write_text(json.dumps(cars, ensure_ascii=False, indent=0), encoding="utf-8")
    sh = [c["shared"] for c in cars]
    print(f"план: 300 каруселей, общих фото у пары max {max(sh)}, ", flush=True)
    if mode == "test":
        d = TEST
        d.mkdir(parents=True, exist_ok=True)
        pick = [next(c for c in cars if c["layout"] == lay) for lay in LAYOUTS]      # по карусели на раскладку
        for k, c in enumerate(pick, 1):
            c["i"] = k
        build_cars(pick, d, threads=3)
        vc = dict(next(c for c in cars if c not in pick), i=4)
        vids = V1.build_vids([vc], d, threads=1)
        print("проверка роликов:", V1.check_vids(vids) or "ок")
    elif mode == "car":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 300
        build_cars(cars[:n], OUT_CAR)
    elif mode == "vid":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
        V1.build_vids(cars[:n], OUT_VID, threads=5)
        bad = V1.check_vids(sorted(OUT_VID.glob("*.mp4")))
        print("брак:", bad or "нет", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
