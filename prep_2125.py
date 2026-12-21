"""2125 Bandle (ПК + ноутбук, заявки claims_prep; ноутбук: --reverse): одноразовые 1080p 30 к/с копии исходников.
gameplay (888×1920 HEVC ~57 к/с, VFR) → 1080×2336 h264 30 к/с, звук игры как есть (copy);
лица: HLG (Alex, айфон) → tonemap hable npl=120 (правило HLG) → 1080×1920; 4K (Marinna) → h264_cuvid resize 1080×1920."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (на ноутбуке включает перевод cuvid/nvenc → Quick Sync)
from core.farm_node import HOST, Claims  # noqa: E402

D = ROOT / "downloads" / "2125"
OUT = D / "proxy"
TM = "zscale=t=linear:npl=120,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"


def probe(p: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,width,height,color_transfer:stream_side_data=rotation", "-of", "json", str(p)],
                       capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]
    rot = next((sd.get("rotation", 0) for sd in s.get("side_data_list", []) if "rotation" in sd), 0)
    return dict(codec=s["codec_name"], w=s["width"], h=s["height"], tr=s.get("color_transfer", ""), rot=rot)


CL = Claims(ROOT / "output" / "_work" / "2125" / "claims_prep")


def job(src: Path, dst: Path, kind: str) -> str:
    key = f"{dst.parent.name}_{dst.stem}"
    if dst.exists() or not CL.take(key):
        return f"пропуск {dst.name}"
    try:
        msg = _job(src, dst, kind)
    except Exception as e:  # noqa: BLE001
        msg = f"ОШИБКА {src.name}: {e}"
    if msg.startswith("ОШИБКА"):
        CL.drop(key)
    else:
        CL.done(key)
    return f"{HOST}: {msg}"


def _job(src: Path, dst: Path, kind: str) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    pr = probe(src)
    tmp = dst.with_name(f"{dst.stem}.{HOST}.part.mp4")
    enc = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19", "-g", "30", "-bf", "0"]
    if kind == "game":
        cmd = ["ffmpeg", "-v", "error", "-y", "-c:v", "hevc_cuvid", "-resize", "1080x2336", "-i", str(src),
               "-vf", "fps=30,format=yuv420p", *enc, "-c:a", "copy", str(tmp)]
    elif pr["tr"] == "arib-std-b67":                       # HLG → SDR (ffmpeg сам поворачивает по rotation)
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src),
               "-vf", f"{TM},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
               *enc, "-c:a", "aac", "-b:a", "192k", str(tmp)]
    else:
        portrait = pr["h"] > pr["w"] and abs(pr["rot"]) not in (90, 270)
        rs = "1080x1920" if portrait else "1920x1080"
        cmd = ["ffmpeg", "-v", "error", "-y", "-c:v", f"{pr['codec']}_cuvid", "-resize", rs, "-i", str(src),
               "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
               *enc, "-c:a", "aac", "-b:a", "192k", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        return f"ОШИБКА {src.name}: {r.stderr[-300:]}"
    tmp.replace(dst)
    return f"ok {dst.relative_to(OUT)}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    jobs = []
    for f in sorted((D / "gameplay").rglob("*.MP4")):
        jobs.append((f, OUT / "game" / (f.stem.replace(" ", "") + ".mp4"), "game"))
    for f in sorted((D / "creator1").rglob("*.mov")) + sorted((D / "creator1").rglob("*.MOV")):
        jobs.append((f, OUT / "alex" / (f.stem.split("__")[-1] + "_" + f.stem.split("__")[0][:40] + ".mp4"), "face"))
    for f in sorted((D / "creator2").rglob("*.MOV")):
        jobs.append((f, OUT / "marinna" / (f.parent.name.replace(" ", "") + "_" + f.stem.replace(" ", "_") + ".mp4"), "face"))
    if "--reverse" in sys.argv:
        jobs = jobs[::-1]
    n = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 6
    with ThreadPoolExecutor(n) as ex:
        for msg in ex.map(lambda j: job(*j), jobs):
            print(msg, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
