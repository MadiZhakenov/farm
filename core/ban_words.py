"""Слова, которые могут привести к бану/демонетизации/ограничению охвата (TikTok, Instagram, YouTube Shorts) — для текста на экране и
звука. Список широкий (юзер 24.11: «всё что может заблокать и нарушает правила ютуба»). mask(): первая буква + «*» (s*x, k*ll).

Группы: сексуальный контент и эротика, насилие/причинение вреда, самоубийство и самоповреждение, наркотики и алкоголь-промо,
ненависть/оскорбления, сексуальное насилие/несовершеннолетние (самое жёсткое: ограничение охвата/удаление), оружие.
"""
from __future__ import annotations

import re

BAN = {
    # сексуальное / эротика
    "sex", "sexy", "sexual", "sexually", "sexting", "porn", "porno", "pornography", "naked", "nude", "nudes", "nudity", "erotic",
    "orgasm", "orgy", "horny", "aroused", "arousal", "nipple", "nipples", "breast", "breasts", "boob", "boobs", "tits", "penis",
    "dick", "cock", "pussy", "vagina", "cum", "cumming", "fuck", "fucking", "fucked", "fucker", "shit", "slut", "whore", "hooker",
    "prostitute", "escort", "stripper", "strip", "lingerie", "kink", "bdsm", "fetish", "dildo", "vibrator", "masturbate",
    "blowjob", "hookup", "seduce", "seduced", "seduction", "intercourse", "thong", "topless", "makeout",
    # насилие / вред
    "kill", "killed", "killing", "killer", "murder", "murdered", "stab", "stabbed", "shoot", "shot", "gun", "knife", "bomb",
    "terror", "terrorist", "torture", "strangle", "choke", "choked", "beat", "beaten", "abuse", "abused", "abusive", "assault",
    "assaulted", "blood", "bleeding",
    # сексуальное насилие / несовершеннолетние
    "rape", "raped", "rapist", "molest", "molested", "grope", "groped", "predator", "pedophile", "underage", "minor", "incest",
    # самоповреждение
    "suicide", "suicidal", "selfharm", "overdose", "hang", "hanging", "cut", "cutting",
    # наркотики
    "cocaine", "heroin", "meth", "weed", "marijuana", "drugs", "drug", "drugged", "molly", "ecstasy",
    # ненависть / оскорбления
    "bitch", "bastard", "asshole", "slave", "retard", "retarded", "fag", "faggot", "nigger", "nigga", "whore",
}
PHRASES = ["sex shop", "sex toy", "sex toys", "adult store", "one night stand", "sleep with", "slept with", "in bed with"]
_WORD = re.compile(r"[A-Za-z']+")
_STEM = tuple(sorted({w for w in BAN if len(w) >= 4}, key=len, reverse=True))


def risky(word: str) -> bool:
    w = re.sub(r"[^a-z']", "", word.lower()).strip("'")
    return bool(w) and (w in BAN or any(w.startswith(s) and len(w) <= len(s) + 3 for s in _STEM))


# ЗАМЕНЫ (юзер 24.11: «заменить нужно»): безопасные слова вместо рискованных, смысл сохраняется. Порядок: фразы → слова.
PHRASE_SUB = {"sex shop": "adult store", "sex toys": "toys", "sex toy": "toy", "adult store": "adult store", "one night stand": "one night",
              "sleep with": "date", "slept with": "dated", "in bed with": "with"}
WORD_SUB = {
    "sex": "intimacy", "sexy": "hot", "sexual": "intimate", "sexually": "intimately", "sexting": "texting", "porn": "adult videos",
    "porno": "adult videos", "naked": "undressed", "nude": "bare", "nudes": "photos", "erotic": "steamy", "orgasm": "climax",
    "horny": "desperate", "breast": "chest", "breasts": "chest", "boob": "chest", "boobs": "chest", "penis": "body", "dick": "jerk",
    "cock": "jerk", "pussy": "coward", "vagina": "body", "vibrator": "toy", "dildo": "toy", "masturbate": "relax", "blowjob": "kiss", "cum": "finish", "fuck": "freaking", "fucking": "freaking", "fucked": "messed",
    "fucker": "jerk", "shit": "crap", "slut": "player", "whore": "player", "hooker": "worker", "prostitute": "worker", "escort": "date",
    "stripper": "dancer", "strip": "dance", "lingerie": "outfit", "seduce": "charm", "seduced": "charmed", "seduction": "charm",
    "intercourse": "relationship", "hookup": "date", "topless": "undressed", "bitch": "witch", "bastard": "jerk", "asshole": "jerk",
    "kill": "unalive", "killed": "unalived", "killing": "unaliving", "killer": "unaliver", "murder": "unalive", "murdered": "unalived",
    "stab": "hurt", "stabbed": "hurt", "shoot": "hit", "shot": "hit", "gun": "tool", "knife": "blade", "bomb": "blast",
    "torture": "hurt", "strangle": "grab", "choke": "grab", "choked": "grabbed", "abuse": "mistreat", "abused": "mistreated",
    "abusive": "cruel", "assault": "attack", "assaulted": "attacked", "blood": "red", "bleeding": "hurt",
    "rape": "r-word", "raped": "r-worded", "rapist": "predator", "molest": "harm", "molested": "harmed", "grope": "touch",
    "groped": "touched", "pedophile": "predator", "underage": "young", "incest": "forbidden",
    "suicide": "unalive", "suicidal": "unalive", "overdose": "too much", "cocaine": "powder", "heroin": "drug", "meth": "drug",
    "weed": "grass", "marijuana": "grass", "drugs": "pills", "drug": "pill", "drugged": "dosed", "slave": "servant",
    "nigger": "n-word", "nigga": "n-word", "faggot": "f-word", "retard": "r-word", "retarded": "r-word",
}


def _keep_case(src: str, dst: str) -> str:
    return dst.capitalize() if src[:1].isupper() and not src.isupper() else (dst.upper() if src.isupper() and len(src) > 1 else dst)


def replace_text(text: str) -> str:
    """Рискованные слова и фразы → безопасные замены (WORD_SUB/PHRASE_SUB), не найденные в словаре — «s*x». Регистр и знаки сохраняются."""
    res = text
    for phrase in sorted(PHRASE_SUB, key=len, reverse=True):
        repl = PHRASE_SUB[phrase]
        res = re.sub(re.escape(phrase), lambda m, r=repl: _keep_case(m.group(), r), res, flags=re.I)
    out = []
    for w in res.split(" "):
        m = _WORD.search(w)
        if m and m.group().lower() in WORD_SUB:
            w = w[:m.start()] + _keep_case(m.group(), WORD_SUB[m.group().lower()]) + w[m.end():]
        out.append(mask_word(w))
    # a → an перед гласной, но не перед «ю»-словами (a useless, a unique, a one-time — юзер 2365 ×100, «an useless»)
    return re.sub(r"\b([Aa]) (?=[aeiouAEIOU])(?!(?i:us|uni|uti|ure|uro|eu|one\b|once))", r"\1n ", " ".join(out))


def mask_word(word: str) -> str:
    """'sex,' → 's*x,'  ·  'killing' → 'k******'. Знаки препинания сохраняются."""
    m = _WORD.search(word)
    if not m or not risky(m.group()):
        return word
    t = m.group()
    core = t[0] + "*" * (len(t) - 1) if len(t) > 3 else t[0] + "*" * (len(t) - 1)
    return word[:m.start()] + core + word[m.end():]


def mask_text(text: str) -> str:
    return " ".join(mask_word(w) for w in text.split(" "))


def risky_spans(words: list) -> list[tuple[float, float]]:
    """words = [(t0, t1, text)] → интервалы звука, который надо заглушить (слова из списка + фразы)."""
    out, low = [], [re.sub(r"[^a-z']", "", w[2].lower()) for w in words]
    for i, w in enumerate(words):
        if risky(w[2]):
            out.append((w[0], w[1]))
    for ph in PHRASES:
        p = ph.split()
        for i in range(len(words) - len(p) + 1):
            if low[i:i + len(p)] == p:
                out.append((words[i][0], words[i + len(p) - 1][1]))
    return sorted(set(out))


if __name__ == "__main__":
    for s in ("Sex shop,", "She saw a sex shop.", "He was killing it", "I want to kill him", "she was naked", "stepbrother's", "She said hello", "assume"):
        print(f"{s!r:45} -> {replace_text(s)!r}")
