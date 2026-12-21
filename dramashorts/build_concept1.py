"""Concept 1.

Setup runs until Jack sends her off with his father.
From there the picture is the touching itself: stomach, thigh,
hips, then his line. Audio for each piece is one stretch of the
episode, so it stays in sync and does not hiccup on every cut.
"""
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401
import subprocess
from pathlib import Path

ROOT = MEDIA / "dramawave"
SHOTS = ROOT / "capcut" / "shots"
OUT = ROOT / "ads" / "01_concept1.mp4"
FONT = "fonts/arialbd.ttf"

# episode, source start, shots, fade_in, fade_out, flash_out, flash_in
PIECES = [
    ("ep04", 5.16, ["003_0005.16-0007.88.mp4", "004_0007.88-0009.16.mp4", "005_0009.16-0010.92.mp4"], 0.04, 0.10, True, False),
    ("ep01", 48.32, ["019_0048.32-0052.52.mp4", "020_0052.52-0053.12.mp4", "021_0053.12-0055.24.mp4"], 0.05, 0.04, False, True),
    ("ep01", 104.84, ["042_0104.84-0109.96.mp4", "043_0109.96-0113.12.mp4", "044_0113.12-0116.32.mp4", "045_0116.32-0120.52.mp4"], 0.02, 0.06, False, False),
    ("ep01", 144.08, ["052_0144.08-0148.32.mp4"], 0.05, 0.06, False, False),
    ("ep04", 19.04, ["009_0019.04-0021.88.mp4"], 0.05, 0.06, False, False),
    ("ep04", 82.12, ["030_0082.12-0085.40.mp4"], 0.05, 0.06, False, False),
    ("ep04", 108.92, ["038_0108.92-0116.48.mp4", "039_0116.48-0119.92.mp4"], 0.05, 0.06, False, False),
    ("ep04", 125.36, ["043_0125.36-0129.56.mp4", "044_0129.56-0131.88.mp4", "045_0131.88-0133.16.mp4", "046_0133.16-0134.96.mp4"], 0.06, 0.02, False, False),
]


def duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    )
    return float(out.strip())


def main() -> None:
    videos = []
    for ep, _, names, *_rest in PIECES:
        for name in names:
            videos.append(SHOTS / ep / name)
    durs = [duration(p) for p in videos]

    vparts = []
    cursor = 0
    for ep, start, names, fi, fo, flash_out, flash_in in PIECES:
        for j, name in enumerate(names):
            dur = durs[cursor]
            chain = f"[{cursor}:v]scale=1080:1920:flags=lanczos,setsar=1,fps=25,format=yuv420p"
            if flash_out and j == len(names) - 1:
                chain += f",fade=t=out:st={max(0, dur - 0.16):.3f}:d=0.16:color=white"
            if flash_in and j == 0:
                chain += ",fade=t=in:st=0:d=0.16:color=white"
            vparts.append(chain + f"[v{cursor}]")
            cursor += 1

    n = len(videos)
    ep01_i = n
    ep04_i = n + 1
    aparts = []
    cursor = 0
    for pi, (ep, start, names, fi, fo, _fo, _fi) in enumerate(PIECES):
        dur = sum(durs[cursor:cursor + len(names)])
        cursor += len(names)
        src = ep01_i if ep == "ep01" else ep04_i
        end = start + dur
        chain = (
            f"[{src}:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
            "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"apad=whole_dur={dur:.3f},atrim=end={dur:.3f}"
        )
        if fi:
            chain += f",afade=t=in:st=0:d={fi}"
        if fo:
            chain += f",afade=t=out:st={max(0, dur - fo):.3f}:d={fo}"
        aparts.append(chain + f"[pa{pi}]")

    vin = "".join(f"[v{i}]" for i in range(n))
    ain = "".join(f"[pa{i}]" for i in range(len(PIECES)))
    graph = ";".join(vparts + aparts)
    graph += f";{vin}concat=n={n}:v=1:a=0[v]"
    graph += f";{ain}concat=n={len(PIECES)}:v=0:a=1,alimiter=limit=0.95:level=disabled[a]"

    cmd = ["ffmpeg", "-y"]
    for p in videos:
        cmd += ["-i", str(p)]
    cmd += ["-i", str(ROOT / "capcut" / "ep01.mp4"), "-i", str(ROOT / "capcut" / "ep04.mp4")]
    cmd += [
        "-filter_complex", graph,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(OUT),
    ]
    subprocess.run(cmd, check=True, cwd=ROOT / "ads")
    clock = 0.0
    print(f"OUT {OUT}")
    i = 0
    for pi, (ep, _start, names, *_r) in enumerate(PIECES):
        for name in names:
            print(f"  {clock:6.2f}  p{pi}  {ep}/{name}")
            clock += durs[i]
            i += 1
    print(f"TOTAL {clock:.2f}")


if __name__ == "__main__":
    main()
