#!/usr/bin/env python3
"""1818: стереть вшитые надписи в кусках исходников ИИ-закраской (LaMa, как в textwall_stylist/1346) вместо размытия.
Для каждой маски сериала (ep, t0, t1, x0, y0, x1, y1 — доли кадра) → маленькое видео «чистой» области 1080×1920 / 30 к/с
в downloads/1818/clean/<key>_<ep>_<t0>.mp4 + .json (положение). Сборщик кладёт его поверх на время маски.
Маска пикселей — яркие мелкие детали надписи внутри рамки (не вся рамка), чтобы не размазывать лица.
  python lama_clean_1818.py [серия …]"""
import json, subprocess, sys, warnings
from pathlib import Path
import cv2, numpy as np
from PIL import Image
warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30
OUT = ROOT / "downloads" / "1818" / "clean"; OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))


def series_masks(key):
    if key == "wrong_twin":
        import build_1818_dramifly as B
        return B.SERIES["masks"]
    return json.loads((ROOT / "output/_work/1818/series" / f"{key}.json").read_text(encoding="utf-8")).get("masks", [])


FULL_BOX = set()
WHITE = {("wrong_twin", 4.30): "pos"}                          # белая светящаяся подпись на сером: маска по яркости
SENS = {}                       # светящиеся подписи: порог контраста, раздутие маски   # светящиеся/полупрозрачные подписи: маска по всей рамке


def text_mask(fr, box, full=False, sens=(18, 13), white=None):
    x0, y0, x1, y1 = box
    if full:
        z = np.zeros(fr.shape[:2], np.uint8); z[y0:y1, x0:x1] = 255
        return z
    g = cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY).astype(np.float32)
    if white:                                            # светлая (бело-голубая) подпись: только ПОЛОЖИТЕЛЬНЫЙ контраст к фону + голубой оттенок
        r, gg, b = [fr[..., i].astype(np.int16) for i in range(3)]
        gr = (r + gg + b) // 3
        pos = (g - cv2.GaussianBlur(g, (0, 0), 9)) > 11
        blue = ((b - r) > 7) & (gr > 150)
        z = np.zeros(fr.shape[:2], np.uint8)
        z[y0:y1, x0:x1] = ((pos | blue | (gr > 238)).astype(np.uint8) * 255)[y0:y1, x0:x1]
        return cv2.dilate(z, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    bl = cv2.GaussianBlur(g, (0, 0), 14)
    m = (np.abs(g - bl) > sens[0]).astype(np.uint8) * 255                       # надпись контрастна к локальному фону (светлая и тёмная кромка)
    z = np.zeros_like(m); z[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    z = cv2.dilate(z, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (sens[1], sens[1])))
    return z


def main(keys):
    from simple_lama_inpainting import SimpleLama
    lama = SimpleLama()
    for key in keys:
        for ep, t0, t1, fx0, fy0, fx1, fy1 in series_masks(key):
            src = ROOT / "downloads/1818" / key / f"{ep}.mp4"
            tag = f"{key}_{ep}_{t0:.2f}"
            dst = OUT / f"{tag}.mp4"
            if dst.exists():
                continue
            box = (int(fx0 * W) // 2 * 2, int(fy0 * H) // 2 * 2, int(fx1 * W) // 2 * 2, int(fy1 * H) // 2 * 2)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", str(src), "-vf",
                                  f"fps={FPS},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            frs = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
            pad = 40
            cx0, cy0, cx1, cy1 = max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad)
            outs = []
            for fr in frs:
                m = text_mask(fr, box, (key, round(t0, 2)) in FULL_BOX, SENS.get((key, round(t0, 2)), (18, 13)), WHITE.get((key, round(t0, 2))))[cy0:cy1, cx0:cx1]
                crop = fr[cy0:cy1, cx0:cx1]
                res = np.asarray(lama(Image.fromarray(crop), Image.fromarray(m)))[: cy1 - cy0, : cx1 - cx0]
                mf = cv2.GaussianBlur(cv2.dilate(m, np.ones((7, 7), np.uint8)), (0, 0), 5).astype(np.float32)[..., None] / 255.0   # только по маске + мягкий край: без прямоугольного шва
                outs.append((crop * (1 - mf) + res * mf).astype(np.uint8))
            arr = np.stack(outs)
            h, w = arr.shape[1] // 2 * 2, arr.shape[2] // 2 * 2
            p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
                                  "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(dst)], stdin=subprocess.PIPE)
            p.communicate(arr[:, :h, :w].tobytes())
            dst.with_suffix(".json").write_text(json.dumps(dict(x=cx0, y=cy0, w=w, h=h, t0=t0, t1=t1, ep=ep)), encoding="utf-8")
            print(tag, len(frs), "кадров", flush=True)


def piece_list(key):
    if key == "wrong_twin":
        import build_1818_dramifly as B
        return [tuple(x) for x in B.SERIES["hot"] + B.SERIES["main"]]
    d = json.loads((ROOT / "output/_work/1818/series" / f"{key}.json").read_text(encoding="utf-8"))
    return [tuple(x) for x in d.get("hot", []) + d["main"]]


def compose(keys):
    """Куски с масками → готовые куски 1080×1920/30 к/с с наложенной чистой областью: <key>_<ep>_<a>_piece.mp4"""
    for key in keys:
        ms = series_masks(key)
        for ep, a, b in piece_list(key):
            mine = [m for m in ms if m[0] == ep and m[2] > a and m[1] < b]
            if not mine:
                continue
            dst = OUT / f"{key}_{ep}_{a:.2f}_piece.mp4"
            ins = ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(ROOT / "downloads/1818" / key / f"{ep}.mp4")]
            fc, cur, k = [f"[0:v]fps={FPS},scale={W}:{H},setsar=1,setpts=PTS-STARTPTS[b0];"], "b0", 1
            for m in mine:
                cl = OUT / f"{key}_{ep}_{m[1]:.2f}.mp4"
                if not cl.exists():
                    continue
                meta = json.loads(cl.with_suffix(".json").read_text(encoding="utf-8"))
                lo, hi = max(m[1], a), min(m[2], b)
                ins += ["-ss", f"{max(0.0, a - m[1]):.3f}", "-t", f"{hi - lo:.3f}", "-i", str(cl)]
                fc.append(f"[{k}:v]scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=tv:out_range=tv,format=yuv420p,setpts=PTS-STARTPTS+{lo - a:.3f}/TB[o{k}];[{cur}][o{k}]overlay={meta['x']}:{meta['y']}:eof_action=pass:"
                          f"enable='between(t,{lo - a:.3f},{hi - a:.3f})'[b{k}];")
                cur, k = f"b{k}", k + 1
            fc.append(f"[{cur}]null[v]")
            subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", "".join(fc), "-map", "[v]", "-an", "-r", str(FPS),
                            "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "15", "-pix_fmt", "yuv420p", str(dst)], check=True)
            print("кусок", dst.name, flush=True)


if __name__ == "__main__":
    ks = sys.argv[1:] or ["wrong_twin", "bully_daddy", "wrong_brother", "dragon_king", "alpha_stepbrother"]
    main(ks)
    compose(ks)
