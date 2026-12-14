"""Tier 1 features: deterministic, near-zero cost. Each returns (value in [0,1], short note).
Tier 2 (embeddings) plugs in through an `embedder` with .embed(list[str]) -> list[list[float]]."""
from __future__ import annotations

import math
import re

from . import params as P
from .text import as_text, content_words, entities

# All patterns are ASCII-mode (\b, \d, \s and case folding ASCII-only) so other implementations
# (JavaScript RegExp without the u flag) match exactly the same text.

PREF = re.compile(r"\b(i (really )?(prefer|like|love|hate|dislike|want|need)|please (always|never)|my (preferred|favou?rite)|i'?d rather|keep (it|answers|responses)|answer (in|with))\b", re.I | re.A)
RULE = re.compile(r"\b(always|never|must|must not|do not|don't|from now on|make sure|remember (to|that))\b", re.I | re.A)
CORRECTION = re.compile(r"\b(actually|correction|update:|updated|no longer|changed (to|from)|we (moved|migrated|switched)|instead of|not anymore|is now)\b", re.I | re.A)
FACT = re.compile(r"\b(is|are|uses?|runs? on|owns?|lives? in|works? (at|on)|due (on|by)|deadline|located|version|named|called)\b", re.I | re.A)
CHAT = re.compile(r"^\s*(thanks?( you)?|thx|ok(ay)?|cool|nice|great|lol|haha|sure|got it|sounds good|perfect|awesome|yes|no|yep|nope)[\s!.:)]*$", re.I | re.A)
ACTION = re.compile(r"\b(error|failed|failure|exception|timeout|todo|next step|deadline|due|must|deploy|fix|run|install|migrate|decided|decision|approved|blocked|owner|assign(ed)?)\b", re.I | re.A)
IMPORTANT = re.compile(r"\b(important|critical|urgent|asap|never|always|must|deadline|due|security|password|production|outage|incident|legal|compliance|audit)\b", re.I | re.A)
VALUES = re.compile(r"\d|[A-Za-z]+[-_./][A-Za-z0-9]", re.A)


def classify(role: str, text: str) -> str:
    """Kind of a chat message: drives importance prior, persistence and decay.
    instruction and preference (never decay) only come from the user or the system; text from tool,
    retrieved, web or unknown roles is chat, fact or tool, so it cannot become a standing rule."""
    t = as_text(text)
    if role == "system":
        return "instruction"
    if role == "tool":
        return "tool"
    if role == "assistant":
        return "chat" if CHAT.match(t) else "assistant"
    if CHAT.match(t) or len(content_words(t)) <= 1:
        return "chat"
    if role != "user":                     # retrieved, web, unknown: external text
        return "fact" if FACT.search(t) and len(t) < 600 else "tool"
    if CORRECTION.search(t):
        return "correction"
    if PREF.search(t):
        return "preference"
    if RULE.search(t):
        return "instruction"
    if FACT.search(t) and len(t) < 600:
        return "fact"
    return "user"


def idf_table(texts: list[str]) -> dict[str, float]:
    n = len(texts) or 1
    df: dict[str, int] = {}
    for t in texts:
        for w in set(content_words(t)):
            df[w] = df.get(w, 0) + 1
    return {w: math.log(1 + n / c) for w, c in df.items()}


def relevance(text: str, task: str, idf: dict, cos: float | None = None) -> tuple[float, str]:
    q = sorted(set(content_words(task)))          # sorted: float sums in a fixed order
    if not q:
        return 0.0, "empty task"
    words = set(content_words(text))
    default = max(idf.values()) if idf else 1.0
    mass = sum(idf.get(w, default) for w in q)
    kw = sum(idf.get(w, default) for w in q if w in words) / mass if mass else 0.0
    qe, ie = entities(task), entities(text)
    ent = len(qe & ie) / len(qe) if qe else 0.0
    lex = min(1.0, 0.7 * kw + 0.3 * ent + (0.15 if kw > 0 and ent > 0 else 0.0))
    note = f"keywords {round(kw * 100)}% · entities {round(ent * 100)}%"
    if cos is None:
        return lex, note
    sem = max(0.0, min(1.0, (cos - 0.15) / 0.55))
    return min(1.0, 0.6 * sem + 0.4 * lex), f"meaning {round(sem * 100)}% · " + note


def importance(kind: str, text: str) -> tuple[float, str]:
    base = P.IMPORTANCE_PRIOR.get(kind, 0.4)
    hits = len(IMPORTANT.findall(text))
    v = min(1.0, base + 0.08 * min(hits, 3))
    return v, f"{kind} prior {base:.2f}" + (f" · {hits} importance markers" if hits else "")


def actionability(kind: str, text: str) -> tuple[float, str]:
    a = len(ACTION.findall(text))
    has_values = bool(VALUES.search(text))
    v = min(1.0, 0.15 * min(a, 4) + (0.25 if has_values else 0) + (0.2 if kind in ("instruction", "correction") else 0))
    return v, (f"{a} action words" if a else "no action words") + (" · concrete values" if has_values else "")


def affinity(kind: str, text: str, boost: float = 0.0) -> tuple[float, str]:
    v = 1.0 if kind == "preference" else 0.6 if kind in ("instruction", "correction") else 0.3 if kind in ("fact", "user") else 0.1
    v = max(0.0, min(1.0, v + boost))
    return v, ("user preference" if kind == "preference" else kind) + (f" · feedback {boost:+.2f}" if boost else "")


def persistence(kind: str) -> tuple[float, str]:
    v = P.PERSISTENCE.get(kind, 0.4)
    return v, f"{kind} stays useful across sessions" if v >= 0.7 else f"{kind} is short-lived"


def decay(kind: str, age_turns: float | None = None, age_hours: float | None = None) -> tuple[float, str]:
    if age_turns is not None:
        hl, unit, age = P.HALF_LIFE_TURNS.get(kind), "turns", age_turns
    elif age_hours is not None:
        hl, unit, age = P.HALF_LIFE_HOURS.get(kind), "h", age_hours
    else:
        return 1.0, "no age information"
    if hl is None:
        return 1.0, f"{kind}: does not decay"
    d = 0.5 ** (max(0.0, age) / hl)
    d = P.DECAY_FLOOR + (1 - P.DECAY_FLOOR) * d
    return d, f"{age:g} {unit} old, half-life {hl} {unit}"


def source_confidence(source: str) -> tuple[float, str]:
    v = P.SOURCE_PRIOR.get(source, 0.6)
    return v, f"source {source} prior {v:.2f}"
