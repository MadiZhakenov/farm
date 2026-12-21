"""Concept 2 — Slam Dunked.

Top half is the show, bottom half stays empty for a clip that comes later.
Each piece is cropped so the faces and the hands sit inside that top half.
Sound stays with the same stretch of picture.
"""
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401
import subprocess
from pathlib import Path

SRC = SLAM
OUT = ADS / "02_slam_dunked.mp4"
FONT = r"C\:/Windows/Fonts/arialbd.ttf"
OUT.parent.mkdir(parents=True, exist_ok=True)

# file, start, end, crop y on the 720x1280 frame, flash out, flash in, end card
# crop height is 640, which becomes the top 960 of the 1080x1920 canvas
PIECES = [
    ("ep_02.mp4", 48.85, 51.15, 0, False, False, False),
    ("ep_02.mp4", 51.50, 54.15, 200, False, False, False),
    ("ep_02.mp4", 58.25, 59.40, 60, False, False, False),
    ("ep_02.mp4", 59.50, 61.10, 480, False, False, False),
    ("ep_02.mp4", 61.40, 63.25, 200, True, False, False),
    ("ep_05.mp4", 54.25, 58.05, 200, False, True, False),
    ("ep_05.mp4", 62.35, 66.35, 200, True, False, False),
    ("ep_04.mp4", 7.45, 11.25, 60, False, True, False),
    ("ep_04.mp4", 14.90, 15.80, 400, False, False, False),
    ("ep_04.mp4", 15.95, 16.95, 180, False, False, False),
    ("ep_04.mp4", 17.15, 18.40, 400, False, False, False),
]


def vchain(piece, src, start, end, dur, crop_y, flash_out, flash_in, endcard):
    fade = ""
    if flash_in:
        fade += ",fade=t=in:st=0:d=0.10:color=white"
    if flash_out:
        fade += f",fade=t=out:st={max(0, dur - 0.12):.3f}:d=0.12:color=white"
    else:
        fade += f",fade=t=out:st={max(0, dur - 0.05):.3f}:d=0.05:color=black"
    text = ""
    if endcard:
        lines = [("Keep watching", 760), ("Slam Dunked", 812), ("on Dramifly", 864)]
        for line, y in lines:
            text += (
                f",drawtext=fontfile='{FONT}':text='{line}':fontsize=34:"
                "fontcolor=white:borderw=4:bordercolor=black@0.75:"
                f"x=(w-text_w)/2:y={y}:enable='gte(t,0)'"
            )
    return (
        f"[{src}:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS,"
        f"crop=720:640:0:{crop_y},scale=1080:960:flags=lanczos,pad=1080:1920:0:0:black,"
        f"fps=30,format=yuv420p{fade}{text}[v{piece}]"
    )


def achain(piece, src, start, end, dur):
    return (
        f"[{src}:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
        "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
        f"afade=t=in:st=0:d=0.05,afade=t=out:st={max(0, dur - 0.07):.3f}:d=0.07[a{piece}]"
    )


files = []
for name, *_ in PIECES:
    if name not in files:
        files.append(name)
index = {name: i for i, name in enumerate(files)}

vparts, aparts = [], []
for i, (name, start, end, crop_y, flash_out, flash_in, endcard) in enumerate(PIECES):
    dur = end - start
    vparts.append(vchain(i, index[name], start, end, dur, crop_y, flash_out, flash_in, endcard))
    aparts.append(achain(i, index[name], start, end, dur))

n = len(PIECES)
graph = ";".join(vparts + aparts)
graph += f";{''.join(f'[v{i}]' for i in range(n))}concat=n={n}:v=1:a=0[v]"
graph += f";{''.join(f'[a{i}]' for i in range(n))}concat=n={n}:v=0:a=1,alimiter=limit=0.9[a]"

cmd = ["ffmpeg", "-y"]
for name in files:
    cmd += ["-i", str(SRC / name)]
cmd += [
    "-filter_complex", graph,
    "-map", "[v]", "-map", "[a]",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
    "-movflags", "+faststart",
    str(OUT),
]
subprocess.run(cmd, check=True)
print("OUT", OUT, OUT.stat().st_size)
