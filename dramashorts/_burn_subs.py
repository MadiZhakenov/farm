"""Burn a situation line and dialogue onto both concept ads.

The line sits in the lower safe band (y about 1360 and 1500 of 1920),
clear of faces up top and of the app buttons.
"""
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401
import subprocess
from pathlib import Path

OUT_DIR = ADS
FONT = "Arial"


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


def dialogue(style: str, start: float, end: float, text: str, y: int, anchor: int) -> str:
    text = text.replace("\n", "\\N")
    return (
        f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,"
        f"{{\\an{anchor}\\pos(540,{y})}}{text}\n"
    )


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Georgia,58,&H00FFFFFF,&H000000FF,&HB0000000,&H00000000,0,1,0,0,100,100,0,0,1,2,1,8,140,140,0,1
Style: Sub,Georgia,52,&H00FFFFFF,&H000000FF,&HC0000000,&H00000000,0,1,0,0,100,100,0,0,1,2,1,2,140,140,0,1
Style: HookBox,Georgia,58,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,1,0,0,100,100,0,0,3,14,0,8,140,140,0,1
Style: SubBox,Georgia,52,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,1,0,0,100,100,0,0,3,12,0,5,140,140,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def write_ass(
    path: Path,
    hook: str,
    cues,
    sub_y: int,
    sub_anchor: int,
    hook_style: str = "Hook",
    sub_style: str = "Sub",
    hook_start: float = 0.0,
) -> None:
    # Title hangs from y=228, inside the safe frame and above the faces.
    body = HEADER + dialogue(hook_style, hook_start, 3.4, hook, 228, 8)
    for start, end, text in cues:
        if end - start < 0.25:
            continue
        body += dialogue(sub_style, start, end, text, sub_y, sub_anchor)
    path.write_text(body, encoding="utf-8")


TIDE = [
    (0.41, 1.84, "I was betraying him."),
    (2.31, 3.97, "And yet my body\\Nwanted it."),
    (7.44, 8.41, "With enough practice,"),
    (8.41, 9.61, "you could do it too, Jack."),
    (9.71, 10.84, "We can talk\\Nabout me later."),
    (11.21, 11.67, "Dad,"),
    (12.04, 12.64, "teach Emma."),
    (12.67, 13.97, "Since Jack insists,"),
    (14.17, 15.14, "I'll teach you."),
    (15.14, 16.51, "But when you're with me,"),
    (16.51, 18.54, "you do exactly as I say."),
    (18.84, 19.74, "He said yes."),
    (20.17, 22.34, "The heat of those huge hands\\Non my waist"),
    (22.34, 24.07, "burned hotter than\\Nthe Hawaiian sun."),
    (24.84, 27.01, "I'll tow you! Dad,"),
    (27.04, 28.27, "take good care of Emma!"),
    (29.18, 30.41, "He scared me."),
    (30.71, 32.60, "I prayed Jack\\Nwould turn around."),
    (32.76, 34.39, "I was so lost\\Nin the feeling"),
    (34.93, 35.44, "I didn't notice\\NVictor's hand"),
    (36.62, 38.72, "My hips slammed\\Nstraight into his"),
    (38.70, 40.47, "I leaned back until\\Nthere wasn't even"),
    (40.47, 42.40, "a sliver of space\\Nbetween us."),
    (42.87, 44.40, "I squeezed my thighs\\Ntogether,"),
    (44.40, 46.33, "and rubbed lightly\\Nagainst his hardness"),
    (47.63, 49.17, "fighting the urge to moan."),
    (50.06, 50.76, "Why'd you stop?"),
    (56.33, 57.19, "So wet..."),
    (57.59, 58.70, "What would my son think\\Nif he knew?"),
]

SLAM = [
    (0.20, 2.25, "Shut up! Get off me!"),
    (5.90, 7.05, "You must be great in bed."),
    (9.60, 10.50, "All right."),
    (17.40, 18.85, "You're playing\\Nwith fire, baby."),
    (19.31, 19.93, "Shut up."),
    (20.49, 21.15, "You came onto me."),
]


def burn(src: Path, ass: Path, dest: Path) -> Path:
    ass_arg = str(ass).replace("\\", "/").replace(":", "\\:")
    fonts = "C\\:/Windows/Fonts"
    tmp = dest.with_name(dest.stem + "._render.mp4")
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-vf", f"subtitles='{ass_arg}':fontsdir='{fonts}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart",
        str(tmp),
    ]
    subprocess.run(cmd, check=True)
    try:
        tmp.replace(dest)
        print("OUT", dest, dest.stat().st_size)
        return dest
    except OSError as exc:
        print("LOCKED", dest, exc)
        print("OUT", tmp, tmp.stat().st_size)
        return tmp


def main() -> None:
    tide_ass = OUT_DIR / "tide.ass"
    slam_ass = OUT_DIR / "slam.ass"
    write_ass(
        tide_ass,
        "She's alone with\\Nher husband's father",
        TIDE,
        1470,
        2,
        hook_style="HookBox",
        sub_style="Sub",
        hook_start=0.0,
    )
    write_ass(
        slam_ass,
        "His rival is now\\Nhis stepbrother",
        SLAM,
        960,
        5,
        hook_style="HookBox",
        sub_style="SubBox",
        hook_start=0.0,
    )
    burn(
        ADS / "01_concept1.mp4",
        tide_ass,
        ADS / "01_concept1_subs.mp4",
    )
    burn(
        ADS / "02_slam_dunked_card.mp4",
        slam_ass,
        ADS / "02_slam_dunked_subs.mp4",
    )


if __name__ == "__main__":
    main()
