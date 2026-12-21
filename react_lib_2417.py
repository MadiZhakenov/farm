"""POST-2417: разметка реакций креаторов по лицу (MediaPipe FaceLandmarker, 10 к/с).

Для каждого ролика — по кадрам: лицо (рамка), улыбка, открытый рот, брови вверх, широко открытые глаза, взгляд вниз,
наклон головы; по окнам 1 с — «говорит» (рот ходит ритмично). Итог — output/_work/2417/react/<имя>.json.

  python react_lib_2417.py analyze downloads/2417_react/tt downloads/2417_react/pin …   (процессы параллельно)
  python react_lib_2417.py sheet                                                        (лист с метками)
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/2417/react"
MODEL = ROOT / "models/face_landmarker.task"
FPS_A = 10
AW = 360                                   # ширина кадра для разметки
BS = ["mouthSmileLeft", "mouthSmileRight", "jawOpen", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
      "eyeWideLeft", "eyeWideRight", "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
      "eyeLookUpLeft", "eyeLookUpRight", "mouthFunnel", "mouthPucker", "mouthPressLeft", "mouthPressRight"]


def probe(p: Path) -> tuple[int, int, float, float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate:stream_side_data=rotation:format=duration", "-of", "json", str(p)],
                       capture_output=True, text=True)
    j = json.loads(r.stdout)
    s = j["streams"][0]
    w, h = s["width"], s["height"]
    rot = 0
    for sd in s.get("side_data_list", []) or []:
        rot = int(sd.get("rotation", 0) or 0)
    if abs(rot) == 90:
        w, h = h, w
    a, b = s["r_frame_rate"].split("/")
    return w, h, float(a) / float(b), float(j["format"]["duration"])


def analyze_one(path: str) -> str:
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    p = Path(path)
    dest = OUT / f"{p.stem}.json"
    if dest.exists():
        return f"{p.name}: есть"
    w, h, fps, dur = probe(p)
    ah = int(round(AW * h / w / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", f"fps={FPS_A},scale={AW}:{ah}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, ah, AW, 3)
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(MODEL)),
                                        running_mode=vision.RunningMode.VIDEO, num_faces=2,
                                        output_face_blendshapes=True, output_facial_transformation_matrixes=True)
    rows = []
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for i, im in enumerate(fr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(im)),
                                      int(i * 1000 / FPS_A))
            if not res.face_landmarks:
                rows.append(None)
                continue
            # самое крупное лицо
            k = max(range(len(res.face_landmarks)), key=lambda j: (max(q.x for q in res.face_landmarks[j]) -
                                                                  min(q.x for q in res.face_landmarks[j])))
            pts = np.array([(q.x, q.y) for q in res.face_landmarks[k]], np.float32)
            bs = {c.category_name: c.score for c in res.face_blendshapes[k]}
            m = np.array(res.facial_transformation_matrixes[k])
            pitch = float(np.degrees(np.arcsin(-m[1, 2])))
            yaw = float(np.degrees(np.arctan2(m[0, 2], m[2, 2])))
            x0, y0 = pts.min(0)
            x1, y1 = pts.max(0)
            rows.append({"b": [round(float(v), 4) for v in (x0, y0, x1, y1)], "n": len(res.face_landmarks),
                         "p": round(pitch, 1), "y": round(yaw, 1), **{c: round(bs.get(c, 0.0), 3) for c in BS}})
    j = {"src": str(p.resolve().relative_to(ROOT)).replace("\\", "/"), "w": w, "h": h, "fps": fps, "dur": dur, "afps": FPS_A, "f": rows}
    dest.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    ok = sum(r is not None for r in rows)
    return f"{p.name}: {len(rows)} кадров, лицо в {ok}"


def features(j: dict) -> dict[str, np.ndarray]:
    """Ряды по кадрам разметки (NaN — нет лица) + производные: smile, surprise, talk, calm, size, cx, cy."""
    f = j["f"]
    n = len(f)
    g = lambda key: np.array([r[key] if r else np.nan for r in f], np.float32)  # noqa: E731
    smile = (g("mouthSmileLeft") + g("mouthSmileRight")) / 2
    jaw = g("jawOpen")
    brow = np.maximum(g("browInnerUp"), (g("browOuterUpLeft") + g("browOuterUpRight")) / 2)
    wide = (g("eyeWideLeft") + g("eyeWideRight")) / 2
    blink = (g("eyeBlinkLeft") + g("eyeBlinkRight")) / 2
    down = (g("eyeLookDownLeft") + g("eyeLookDownRight")) / 2
    b = np.array([r["b"] if r else [np.nan] * 4 for r in f], np.float32)
    size = b[:, 2] - b[:, 0]
    cx, cy = (b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2
    # «говорит»: рот ходит туда-сюда в окне 1 с (размах и число смен направления)
    talk = np.zeros(n, np.float32)
    jj = np.nan_to_num(jaw)
    for i in range(n):
        a, z = max(0, i - 5), min(n, i + 6)
        s = jj[a:z]
        d = np.diff(s)
        flips = np.sum(np.abs(np.diff(np.sign(d[np.abs(d) > 0.02])))) / 2 if len(d) > 2 else 0
        talk[i] = (s.max() - s.min()) * min(flips, 6) / 3
    surprise = np.clip(brow * 0.6 + wide * 0.8 + np.clip(jaw - 0.15, 0, 1) * 0.6 - smile * 0.3, 0, 1)
    move = np.zeros(n, np.float32)
    move[1:] = np.hypot(np.diff(np.nan_to_num(cx)), np.diff(np.nan_to_num(cy))) / np.maximum(np.nan_to_num(size[1:], nan=1), 0.05)
    calm = (1 - np.clip(smile * 2, 0, 1)) * (1 - np.clip(surprise * 2, 0, 1)) * (1 - np.clip(talk * 6, 0, 1))
    face = ~np.isnan(size)
    return {"smile": np.nan_to_num(smile), "jaw": jj, "brow": np.nan_to_num(brow), "wide": np.nan_to_num(wide),
            "blink": np.nan_to_num(blink), "down": np.nan_to_num(down), "talk": talk, "surprise": np.nan_to_num(surprise),
            "calm": np.nan_to_num(calm), "size": np.nan_to_num(size), "cx": np.nan_to_num(cx), "cy": np.nan_to_num(cy),
            "move": move, "face": face, "pitch": np.nan_to_num(g("p")), "yaw": np.nan_to_num(g("y")),
            "nfaces": np.array([r["n"] if r else 0 for r in f], np.int8)}


def sheet(names: list[str] | None = None) -> Path:
    """Лист: по ролику строка — 8 кадров + полоски улыбки/удивления/речи под ними."""
    from PIL import Image, ImageDraw
    js = sorted(OUT.glob("*.json"))
    if names:
        js = [p for p in js if p.stem in names]
    tw, th = 120, 213
    rows = []
    for jp in js:
        j = json.loads(jp.read_text(encoding="utf-8"))
        F = features(j)
        n = len(j["f"])
        src = ROOT / j["src"]
        row = Image.new("RGB", (tw * 8 + 260, th + 46), "white")
        dr = ImageDraw.Draw(row)
        dr.text((4, 4), f"{jp.stem[:34]}\n{j['dur']:.0f}s {j['w']}x{j['h']}\nface {F['face'].mean():.0%}\n"
                        f"talk {np.mean(F['talk'] > 0.08):.0%}\nsmile {np.mean(F['smile'] > 0.45):.0%}\n"
                        f"surp {np.mean(F['surprise'] > 0.35):.0%}\nfaces2 {np.mean(F['nfaces'] > 1):.0%}", fill="black")
        for k in range(8):
            t = (k + 0.5) / 8 * j["dur"]
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf",
                                  f"scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            if len(raw) == tw * th * 3:
                row.paste(Image.frombytes("RGB", (tw, th), raw), (260 + k * tw, 0))
        # полоски по времени
        for r_, (key, col) in enumerate([("smile", (240, 160, 0)), ("surprise", (0, 120, 255)), ("talk", (220, 0, 0))]):
            v = F[key]
            for x in range(tw * 8):
                i = int(x / (tw * 8) * n)
                a = float(np.clip(v[i] * (2 if key != "talk" else 8), 0, 1))
                if a > 0.15:
                    dr.line([(260 + x, th + 4 + r_ * 14), (260 + x, th + 4 + r_ * 14 + 11)],
                            fill=tuple(int(255 - (255 - c) * a) for c in col))
        rows.append(row)
    im = Image.new("RGB", (rows[0].width, sum(r.height for r in rows)), "white")
    y = 0
    for r in rows:
        im.paste(r, (0, y))
        y += r.height
    out = ROOT / "output/_work/2417/sheet/react_lib.jpg"
    im.save(out, quality=80)
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "analyze":
        files = [p for d in sys.argv[2:] for p in sorted(Path(d).iterdir()) if p.suffix.lower() in (".mp4", ".mov")]
        with ProcessPoolExecutor(6) as ex:
            for s in ex.map(analyze_one, [str(p) for p in files]):
                print(s, flush=True)
    elif sys.argv[1] == "sheet":
        print(sheet(sys.argv[2:] or None))
