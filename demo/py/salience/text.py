"""Text helpers: words, entities, token estimates, near-duplicate fingerprints."""
from __future__ import annotations

import math
import re

STOP = set((
    "the a an and or but if then of to in on at for with from by is are was were be been being it this that these "
    "those i you he she we they me my your our their what which who how why when where do does did can could should "
    "would will just about into than too very not no yes please hi hello ok okay so also there here its it's i'm "
    "you're we're have has had get got make made let us them any all some more most other such only own same "
    "now up out over again further once while because as until both each few"
).split())

# A word starts and ends with a Unicode letter or digit (any script; [^\W_] = \p{L}\p{N}) and may contain
# letters, digits, _ . $ / - inside: "payment-service", "v16.2", "src/app.py", "привет", "東京".
_WORD = re.compile(r"[^\W_](?:[\w.$/-]*[^\W_])?")
_URL = re.compile(r"https?://\S+", re.A)      # \S = not ASCII whitespace
_ASCII_ALPHA = re.compile(r"[a-z]+")


def as_text(x) -> str:
    """Coerce an item text or task to str: None -> "", other non-strings via str()."""
    return "" if x is None else x if isinstance(x, str) else str(x)


def words(text: str) -> list[str]:
    return _WORD.findall(_URL.sub(" ", as_text(text).lower()))


_SUFFIXES = ("ations", "ation", "ingly", "ings", "ing", "ions", "ion", "ied", "ies", "edly", "ed", "es", "als", "al", "s")


def stem(w: str) -> str:
    """Light English suffix stripping so deploy/deploys and approval/approved match. Not a full stemmer.
    Only lower-case ASCII words longer than 4 letters are stemmed; other scripts are left as they are."""
    if len(w) <= 4 or not _ASCII_ALPHA.fullmatch(w):
        return w
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def content_words(text: str) -> list[str]:
    return [stem(w) for w in words(text) if len(w) > 2 and w not in STOP]


def est_tokens(text: str) -> int:
    """Rough token estimate: ceil(code points / 4), at least 1. Deterministic and offline."""
    return max(1, math.ceil(len(as_text(text)) / 4))


# ASCII mode (\d, \b ASCII-only) so every implementation matches the same text.
_ENTITY_PATTERNS = [
    re.compile(r"\$?\d[\d,]*(?:\.\d+)+", re.A),                      # versions, decimals: 16.2, 3.11.4
    re.compile(r"\$\d[\d,]*(?:\.\d+)?[kmb]?", re.I | re.A),           # money
    re.compile(r"\b\d{3,}\b", re.A),                                  # ids, years, order numbers
    re.compile(r"\b[A-Za-z]+[-_./][A-Za-z0-9_./-]+\b", re.A),         # identifiers, paths, services: payment-service
    re.compile(r"(?<![.!?][ \t\n\r\f\v])(?<!^)\b[A-Z][a-zA-Z0-9]{2,}\b", re.A),  # capitalised names not at sentence start
    re.compile(r"\b[A-Z]{2,}[0-9]*\b", re.A),                         # acronyms: SOC2, RDS, API
]


def entities(text: str) -> set[str]:
    t = as_text(text)
    out = set()
    for p in _ENTITY_PATTERNS:
        for m in p.findall(t):
            m = m.strip(".,;:").lower()
            if len(m) >= 2 and m not in STOP:
                out.add(m)
    return out


def shingles(text: str) -> set[str]:
    w = words(text)
    return {w[i] + " " + w[i + 1] for i in range(len(w) - 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def split_chunks(text: str, max_tokens: int = 350) -> list[str]:
    """Split a long message into paragraph-sized chunks (so the relevant part of a long
    tool output can be kept without the rest). Short texts come back unchanged."""
    text = as_text(text)
    if est_tokens(text) <= max_tokens:
        return [text]
    parts, cur = [], []
    budget = max_tokens * 4
    for line in text.splitlines(keepends=True):
        if cur and sum(len(x) for x in cur) + len(line) > budget:
            parts.append("".join(cur))
            cur = []
        while len(line) > budget:                    # a single huge line
            parts.append(line[:budget])
            line = line[budget:]
        cur.append(line)
    if cur:
        parts.append("".join(cur))
    return [p for p in parts if p.strip()]
