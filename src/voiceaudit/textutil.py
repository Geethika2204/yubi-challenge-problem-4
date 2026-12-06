"""Text normalisation: spoken-number extraction, Luhn, negation, redaction.

All regexes are linear-time (no nested quantifiers) -> no ReDoS on hostile transcripts.
"""
from __future__ import annotations

import re

_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_REPEAT = {"double": 2, "triple": 3}
_TOKEN = re.compile(r"[^\s,.;:!?()]+")


def digit_runs(text: str, min_len: int = 4) -> list[str]:
    """Return maximal digit sequences, whether written ('4242 4242') or spoken
    ('four two four two', 'double four'). Runs break on any other word."""
    runs: list[str] = []
    cur: list[str] = []
    mult = 1

    def flush() -> None:
        nonlocal cur, mult
        s = "".join(cur)
        if len(s) >= min_len:
            runs.append(s)
        cur, mult = [], 1

    for tok in _TOKEN.findall(text.lower()):
        t = tok.strip("-")
        if t in _REPEAT:
            mult = _REPEAT[t]
            continue
        d = _WORDS.get(t)
        if d is not None:
            cur.append(d * mult)
            mult = 1
            continue
        compact = t.replace("-", "")
        if compact.isdigit() and compact.isascii():
            cur.append(compact)
            mult = 1
            continue
        flush()
    flush()
    return runs


def luhn_ok(num: str) -> bool:
    total, alt = 0, False
    for ch in reversed(num):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


_NEG = re.compile(r"\b(?:never|not|no|don'?t|dont|won'?t|cannot|can'?t|cant|without|unable)\b")
_NOT_HESITATE = re.compile(r"\b(?:not|never)\s+hesitate\b")


def negated(text: str, start: int, window: int = 30) -> bool:
    """True if a negation word appears in the `window` chars before `start`.
    'will not hesitate to' is deliberately NOT treated as negation."""
    seg = text[max(0, start - window):start]
    seg = _NOT_HESITATE.sub(" ", seg)
    return _NEG.search(seg) is not None


_NUMWORD = "zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple"
_SPOKEN_RUN = re.compile(rf"(?i)\b(?:(?:{_NUMWORD})\b[\s,\-]*){{4,}}")
_DIGIT_RUN = re.compile(r"\d(?:[\s\-]?\d){3,}")
_PAN = re.compile(r"\b(?:[A-Z]\s?){5}(?:\d\s?){4}[A-Z]\b")


def redact(text: str, limit: int = 120) -> str:
    """Mask any number-like run (>=4 digits, spoken or written) and PAN."""
    t = _PAN.sub("[PAN]", text)
    t = _SPOKEN_RUN.sub("[NUM] ", t)
    t = _DIGIT_RUN.sub("[NUM]", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:limit]


def norm(text: str) -> str:
    """Lowercase, normalise curly quotes, collapse whitespace."""
    t = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", t).strip()
