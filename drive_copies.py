"""Копии роликов для Google Drive: коннектор не берёт файлы больше ~7,4 МБ (413) → тяжёлые ужимаем до ≤ 7,1 МБ,
лёгкие копируем как есть. Оригиналы (NAS, output) не меняются.
  python drive_copies.py <папка с роликами> <папка копий>   → копии + проверка + list.json (sha256 для base64Content)"""
import hashlib, json, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G
from core.gpu_slots import gpu_slot
MAX, TARGET = 7_300_000, 7_000_000

def run(c): return subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace")
def info(p):
    j = json.loads(run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_read_packets,bit_rate,duration",
                        "-of", "json", str(p)]).stdout)["streams"]
    return next(s for s in j if s["codec_type"] == "video"), next(s for s in j if s["codec_type"] == "audio")
def ahash(p): return run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a", "-c", "copy", "-f", "hash", "-hash", "md5", "-"]).stdout.strip()
def ssim(a, b):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(a), "-i", str(b), "-an", "-filter_complex",
             "[0:v]scale=540:960,setpts=N/30/TB[a];[1:v]scale=540:960,setpts=N/30/TB[b];[a][b]ssim", "-f", "null", "-"]).stderr
    return float(r.rsplit("All:", 1)[1].split()[0])

def one(src, dst):
    v, a = info(src); bad = []
    if src.stat().st_size <= MAX:
        shutil.copyfile(src, dst); q = 1.0
    else:
        dur = float(v["duration"])
        for k in (1.0, 0.93, 0.86):
            br = int((TARGET * 8 * k) / dur - int(a["bit_rate"]) - 15_000)
            for n in range(4):                             # NVENC занят соседней сборкой → подождать и повторить
              if n: time.sleep(3 * n)
              with gpu_slot():
                r = run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v", "-map", "0:a", "-c:v", "h264_nvenc", "-preset", "p7", "-tune", "hq",
                         "-multipass", "fullres", "-rc", "vbr", "-b:v", str(br), "-maxrate", str(int(br * 1.8)), "-bufsize", str(br * 2), "-spatial-aq", "1",
                         "-temporal-aq", "1", "-rc-lookahead", "20", "-profile:v", "high", "-g", "60", "-c:a", "copy", *G.CLEAN, str(dst)])
              if not r.returncode: break
            if r.returncode: return src.name, [r.stderr[:300]], None
            if dst.stat().st_size <= MAX: break
        q = ssim(src, dst)
        b = G.bad_frames(str(dst)); b0 = G.bad_frames(str(src))
        if b and not b0: bad.append(f"кадры {b}")
        if ahash(src) != ahash(dst): bad.append("звук отличается")
    w, _ = info(dst)
    if dst.stat().st_size > MAX: bad.append("тяжёлый")
    if [w[x] for x in ("width", "height", "r_frame_rate", "nb_read_packets")] != [v[x] for x in ("width", "height", "r_frame_rate", "nb_read_packets")]: bad.append("формат/кадры")
    if q < 0.93: bad.append(f"качество {q:.3f}")
    return src.name, bad, (round(src.stat().st_size / 1e6, 1), round(dst.stat().st_size / 1e6, 1), round(q, 3))

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    S, D = Path(sys.argv[1]), Path(sys.argv[2]); D.mkdir(parents=True, exist_ok=True)
    old = D / "list.json"
    done = {x["name"] for x in json.loads(old.read_text(encoding="utf-8")) if x["size"]} if old.exists() else set()
    fs = [f for f in sorted(S.glob("*.mp4")) if f.name not in done]
    with ThreadPoolExecutor(3) as ex: res = list(ex.map(lambda f: one(f, D / f.name), fs))
    for r in res: print(r[0], "OK" if not r[1] else r[1], r[2])
    lst = [dict(name=f.name, size=f.stat().st_size, ref=f"sha256:{hashlib.sha256(f.read_bytes()).hexdigest()}:{f.resolve().as_posix()}")
           for f in sorted(D.glob("*.mp4"))]
    (D / "list.json").write_text(json.dumps(lst, ensure_ascii=False, indent=0), encoding="utf-8")
    print("итого", len(res), "| брак", sum(1 for r in res if r[1]))
