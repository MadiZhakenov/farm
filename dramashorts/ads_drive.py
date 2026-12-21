"""Concept 3 for Drive Him Wild: full frame, countdown to the giveaway.

The clock hits zero on "I'm sorry. That never..." and the cut stops
before the doctor starts explaining.
"""
from __future__ import annotations
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401

import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ads_endcard import make_card

SRC = DRIVE
COVER = SRC / "cover.jpg"
CARD = ADS / "card_drive.jpg"
BODY = ADS / "_drive_body.mp4"
PLAIN = ADS / "_drive_plain.mp4"
FINAL = ADS / "03_drive_him_wild.mp4"
ASS = ADS / "drive.ass"

# file, start, end, white flash in (location change only)
PIECES = [
    ("ep_01.mp4", 94.80, 101.90, False),
    ("ep_02.mp4", 23.60, 28.60, True),
    ("ep_02.mp4", 32.55, 35.55, False),
    ("ep_02.mp4", 41.90, 57.15, False),
    ("ep_02.mp4", 57.15, 69.50, False),
]

# Dialogue in source time. The last piece is the reveal; the timer ends there.
CUES = [
    ("ep_01.mp4", 94.97, 95.68, "Where does it hurt?"),
    ("ep_01.mp4", 96.76, 97.22, "Down."),
    ("ep_01.mp4", 98.22, 98.89, "Down here."),
    ("ep_01.mp4", 100.56, 101.81, "Let's get you to\\Nthe medical room."),
    ("ep_02.mp4", 23.77, 26.07, "Shit. A man holding\\Nmy dick?"),
    ("ep_02.mp4", 26.40, 28.45, "This is fucking\\Nembarrassing."),
    ("ep_02.mp4", 32.74, 35.37, "Just relax.\\NI'll move my hand."),
    ("ep_02.mp4", 42.08, 42.58, "Does that hurt?"),
    ("ep_02.mp4", 44.42, 45.71, "Yeah. A little."),
    ("ep_02.mp4", 47.21, 48.26, "But it also kind of\\Nfeels..."),
    ("ep_02.mp4", 49.30, 49.88, "What about this?"),
    ("ep_02.mp4", 63.40, 67.23, "I'm sorry.\\NThat never..."),
    ("ep_02.mp4", 67.23, 69.28, "Don't worry.\\NIt happens."),
]


def run(args: list[str]) -> None:
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "")[-1200:])


def ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole = int(seconds % 60)
    cent = int(round((seconds - int(seconds)) * 100))
    if cent == 100:
        whole += 1
        cent = 0
    return f"{hours}:{minutes:02d}:{whole:02d}.{cent:02d}"


def ad_window(file: str, start: float, end: float) -> tuple[float, float] | None:
    cursor = 0.0
    for name, a, b, _flash in PIECES:
        dur = b - a
        if name == file and start < b and end > a:
            left = cursor + max(0.0, start - a)
            right = cursor + min(dur, end - a)
            if right - left >= 0.25:
                return left, right
        cursor += dur
    return None


def write_ass(zero_at: float) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Timer,Georgia,46,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,1,0,0,100,100,0,0,3,16,0,8,140,140,0,1
Style: Sub,Georgia,52,&H00FFFFFF,&H000000FF,&HC0000000,&H00000000,0,1,0,0,100,100,0,0,1,2,1,2,140,140,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    n = math.ceil(zero_at)
    for sec in range(n, 0, -1):
        a = max(0.0, zero_at - sec)
        b = min(zero_at, zero_at - (sec - 1))
        if b - a < 0.04:
            continue
        text = f"Until he can't hide it\\N{{\\fs68}}00:{sec:02d}"
        lines.append(
            f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Timer,,0,0,0,,"
            f"{{\\an8\\pos(540,214)}}{text}\n"
        )
    for file, start, end, text in CUES:
        mapped = ad_window(file, start, end)
        if not mapped:
            continue
        a, b = mapped
        lines.append(
            f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Sub,,0,0,0,,"
            f"{{\\an2\\pos(540,1470)}}{text}\n"
        )
    ASS.write_text("".join(lines), encoding="utf-8")


def build_body() -> float:
    inputs = []
    filters = []
    vlabels = []
    alabels = []
    cursor = 0.0
    zero_at = 0.0
    for i, (name, start, end, flash) in enumerate(PIECES):
        inputs.extend(["-i", str(SRC / name)])
        dur = end - start
        fade = ",fade=t=in:st=0:d=0.12:color=white" if flash else ""
        filters.append(
            f"[{i}:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS,"
            f"scale=1080:1920:flags=lanczos,fps=25,format=yuv420p{fade}[v{i}]"
        )
        filters.append(
            f"[{i}:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.04,afade=t=out:st={max(0, dur - 0.06):.3f}:d=0.05,"
            f"aresample=48000,aformat=channel_layouts=stereo[a{i}]"
        )
        vlabels.append(f"[v{i}]")
        alabels.append(f"[a{i}]")
        if i < len(PIECES) - 1:
            zero_at = cursor + dur
        cursor += dur
    n = len(PIECES)
    filters.append(
        "".join(vlabels) + f"concat=n={n}:v=1:a=0[v];" + "".join(alabels) + f"concat=n={n}:v=0:a=1[a]"
    )
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(BODY),
    ]
    run(cmd)
    return zero_at


def attach_card(body_dur: float) -> None:
    fade_at = max(0.0, body_dur - 0.55)
    cmd = [
        "ffmpeg", "-y", "-i", str(BODY),
        "-framerate", "25", "-loop", "1", "-t", "2.0", "-i", str(CARD),
        "-filter_complex",
        "[0:v]fps=25,settb=1/25,format=yuv420p[base];"
        "[1:v]scale=1080:1920,fps=25,settb=1/25,format=yuv420p[card];"
        f"[base][card]xfade=transition=fade:duration=0.40:offset={body_dur - 0.40:.3f}[v];"
        f"[0:a]afade=t=out:st={fade_at:.3f}:d=0.55,apad=pad_dur=2[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
        "-movflags", "+faststart",
        str(PLAIN),
    ]
    run(cmd)


def burn() -> None:
    ass_arg = str(ASS).replace("\\", "/").replace(":", "\\:")
    fonts = "C\\:/Windows/Fonts"
    cmd = [
        "ffmpeg", "-y", "-i", str(PLAIN),
        "-vf", f"subtitles='{ass_arg}':fontsdir='{fonts}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart",
        str(FINAL),
    ]
    run(cmd)


def main() -> None:
    ADS.mkdir(parents=True, exist_ok=True)
    make_card(COVER, "Drive Him Wild", CARD)
    zero_at = build_body()
    print("zero_at", round(zero_at, 2))
    write_ass(zero_at)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(BODY)],
        capture_output=True, text=True, check=True,
    )
    body_dur = float(probe.stdout.strip())
    attach_card(body_dur)
    burn()
    print("OUT", FINAL, FINAL.stat().st_size)


if __name__ == "__main__":
    main()
