"""POST-2417: тесты вторая версия (B, D1, D2, E, I) — креатор в такт рекламе.  python test_2417b.py [plan] [B D1 …]"""
import json
import sys

import build_2417 as M
import wrap_2417 as Wr
from core import gpu_ffmpeg as G

f = lambda a, b: [f"face{i:02d}" for i in range(a, b + 1)]  # noqa: E731
Wr.PEOPLE.update({"gA": ["gA_4", "gA_5", "gA_6"], "gB": ["gB_1", "gB_2", "gB_3"]})
Wr.HEAD_SKIP.update({k: 6 for k in ["gA_4", "gA_5", "gA_6", "gB_1", "gB_2", "gB_3"]})
OLD_PEOPLE = ({
    "green_girl": f(9, 17) + ["IMG_5705"], "girl_wood": f(18, 19), "guy_light": f(5, 8), "guy_dark": f(1, 4), "tan_girl": f(21, 25),
})
JOBS = {
    "B": ("B", "real", "B_face_window", "gB", False, None),
    "D1": ("D1", "comment", "D1_creator_top", "gA", False, None),
    "D2": ("D2", "askyou", "D2_creator_bottom", "gB", True, None),
    "E": ("E", "bigsubs", "E_react_pops", "gA", False, None),
    "I": ("I", "typed", "I_countdown_slime", None, False, M.SLIME / "gq1dACGWzV8.mp4"),
    "BC": ("BC", "bigsubs_fix", "B_creator_cutout", "gB", False, None),
}
MUSIC = {"BC": "funk_503900", "A": "funk_503900"}
FIXED = {"bigsubs_fix": M.ROOT / "output/_work/2417/base/es_ya_17_bigsubs_fix.mp4"}


def make_A() -> None:
    """A v3: 1,6 с удивления героини A (сгенерированная) + подпись → свуш → реклама; музыка с первой секунды."""
    M.FACES = M.ROOT / "downloads/2417_gen/proxy"
    tmp = M.TESTS / "A_react_first.raw.mp4"
    M.fmt_A(M.esya("hard"), tmp, "gA_6", 0.55, ["Вы видели эту рекламу?", "Я вообще не ожидала", "такого"])
    Wr.music_bed(tmp, M.TESTS / "A_react_first.mp4", MUSIC["A"], ss=2.0)
    tmp.unlink()
    print("A_react_first: готово", flush=True)

if __name__ == "__main__":
    args = sys.argv[1:]
    lib = Wr.library()
    if args and args[0] == "plan":
        for fmt in args[1:] or ["B"]:
            Bt = Wr.beats(M.esya(JOBS[fmt][1]))
            segs = Bt.segments()
            print(fmt, "склейки рекламы:", Bt.cuts)
            print(" такты:", segs)
            for sc, person, picks in Wr.best_people(lib, segs):
                print(f"  {person:12s} {sc:.3f}", [(n[-2:], round(s, 1), "M" if m else "") for n, s, m in picks])
        sys.exit(0)
    for name in args or list(JOBS):
        if name == "A":
            make_A()
            continue
        fmt, concept, out, person, mirror, other = JOBS[name]
        dest = M.TESTS / f"{out}.mp4"
        ad = FIXED.get(concept) or M.esya(concept)
        raw = dest.with_suffix(".raw.mp4") if name in MUSIC else dest
        info = Wr.render(fmt, ad, raw, person, lib, mirror=mirror, other=other, other_t0=3.0)
        if name in MUSIC:
            Wr.music_bed(raw, dest, MUSIC[name])
            raw.unlink()
        bad = G.bad_frames(dest)
        (M.TESTS / f"{out}.json").write_text(json.dumps(info, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        print(f"{out}: {Wr.G_dur(dest):.1f} с, плохих кадров {len(bad)}", flush=True)
