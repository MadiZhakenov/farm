#!/usr/bin/env python3
"""1818 v3: стирание надписей ПОТОКОМ по кадрам куска — без наложения отдельных клипов (там был сдвиг ~4 кадра из-за start_time 0.16 исходника).
Кусок (ep, a, b) декодируется ровно как в сборщике (-ss a -t d, fps 30, 1080×1920) → кадры в окне маски чистятся LaMa → сразу в кодировщик →
downloads/1818/clean/<key>_<ep>_<a>_piece.mp4 (BT.709). Сборщик берёт этот файл вместо исходника."""
import json, subprocess, sys, warnings
from pathlib import Path
import cv2, numpy as np
from PIL import Image
warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import lama_clean_1818 as L  # маски, текст-маска, пути
W, H, FPS = L.W, L.H, L.FPS


def run(keys):
    from simple_lama_inpainting import SimpleLama
    lama = SimpleLama()
    for key in keys:
        ms = L.series_masks(key)
        for ep, a, b in L.piece_list(key):
            mine = [m for m in ms if m[0] == ep and m[2] > a and m[1] < b]
            if not mine:
                continue
            dst = L.OUT / f"{key}_{ep}_{a:.2f}_piece.mp4"
            src = ROOT / "downloads/1818" / key / f"{ep}.mp4"
            dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src), "-vf",
                                    f"fps={FPS},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
            enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                                    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "14",
                                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(dst)], stdin=subprocess.PIPE)
            n, fsz = 0, W * H * 3
            while True:
                raw = dec.stdout.read(fsz)
                if len(raw) < fsz:
                    break
                fr = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
                t = a + n / FPS
                for (_ep, t0, t1, fx0, fy0, fx1, fy1) in mine:
                    if t0 <= t < t1:
                        box = (int(fx0 * W) // 2 * 2, int(fy0 * H) // 2 * 2, int(fx1 * W) // 2 * 2, int(fy1 * H) // 2 * 2)
                        pad = 40
                        cx0, cy0, cx1, cy1 = max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad)
                        k = (key, round(t0, 2))
                        full_t0 = round(t0, 2)
                        m = L.text_mask(fr, box, k in L.FULL_BOX, L.SENS.get(k, (18, 13)), L.WHITE.get(k))[cy0:cy1, cx0:cx1]
                        if m.any():
                            crop = fr[cy0:cy1, cx0:cx1]
                            res = np.asarray(lama(Image.fromarray(crop), Image.fromarray(m)))[: cy1 - cy0, : cx1 - cx0]
                            mf = cv2.GaussianBlur(cv2.dilate(m, np.ones((7, 7), np.uint8)), (0, 0), 5).astype(np.float32)[..., None] / 255.0
                            fr = fr.copy()
                            fr[cy0:cy1, cx0:cx1] = (crop * (1 - mf) + res * mf).astype(np.uint8)
                enc.stdin.write(fr.tobytes())
                n += 1
            enc.stdin.close(); enc.wait(); dec.wait()
            print("кусок", dst.name, n, "кадров", flush=True)


if __name__ == "__main__":
    run(sys.argv[1:] or ["wrong_twin", "bully_daddy", "wrong_brother", "dragon_king", "alpha_stepbrother"])
