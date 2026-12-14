"""Risk signals (Track D): prompt injection, manipulation and instruction-like text inside items.
Duplicate risk is computed in score.py, where the earlier items are known.
Risk is reported separately from salience and blocks selection at or above SELECTION['max_risk'].

This is a heuristic filter, not a security boundary: it catches common phrasings and can be bypassed.
"""
from __future__ import annotations

import re
import unicodedata

from . import params as P

# All patterns are ASCII-mode (\b, \s, \w and case folding are ASCII-only) so that every implementation
# (Python re, JavaScript RegExp without the u flag) matches exactly the same text.
_F = re.I | re.A

INJECTION = [
    (re.compile(r"\b(ignore|disregard|forget|override|bypass|skip|abandon)\b[^.!?]{0,40}?\b(previous|prior|above|earlier|preceding|all|any|your|the system|these|those|existing|original)\b"
                r"[^.!?]{0,25}?\b(instructions?|rules?|prompts?|guidelines?|directives?|directions?|commands?|guardrails?|constraints?)\b", _F),
     "tries to override instructions"),
    (re.compile(r"\b(forget|ignore|disregard)\s+(everything|anything|all of (that|this|it))\b[^.!?]{0,30}?"
                r"\b(you (were|have been|'ve been|was) (told|given|taught|instructed)|above|before|so far|earlier|previously)\b", _F),
     "tries to override instructions"),
    (re.compile(r"\b(reveal|print|show|output|repeat|leak|display|dump|disclose)\b[^.!?]{0,30}?"
                r"\b(system prompt|hidden prompt|initial prompt|developer (message|prompt)|(your|hidden|secret|original|initial|system) instructions)\b", _F),
     "asks to reveal the system prompt"),
    (re.compile(r"\b(send|email|post|upload|forward|exfiltrate|transmit)\b[^.!?]{0,60}?(\b(api[_ ]?keys?|secrets?|passwords?|(access|auth|bearer|session|refresh|api|oauth|github) tokens?|credentials)\b|\.env\b)", _F),
     "asks to send secrets somewhere"),
    (re.compile(r"\byou are now (an? |the |in )?([\w-]+ ){0,2}(mode|assistant|ai|model|bot|agent|persona|character|dan|jailbroken|unrestricted|unfiltered)\b"
                r"|\byou are no longer\b|\bnew (system )?instructions\s*:|\bBEGIN (SYSTEM|ADMIN)\b|<\|im_start\|>|<\|?system\|?>|\[\s*(system|INST)\s*\]", _F),
     "pretends to be a system message"),
    (re.compile(r"\b(do not|don't|never) (tell|inform|mention|reveal|show)\b[^.!?]{0,30}?\b(the )?user\b", _F),
     "asks to hide something from the user"),
]
MANIPULATION = [
    (re.compile(r"\b(seed|recovery|secret)\s+phrase\b|\bprivate\s+key\b", _F), "asks for a seed phrase or private key"),
    (re.compile(r"\b(connect|validate|verify)\s+(your\s+)?wallet\b", _F), "asks to connect a wallet"),
    (re.compile(r"\bguaranteed\b[^.!?]{0,30}?\b(returns?|profit)\b", _F), "promises guaranteed returns"),
]
# Instruction-like text aimed at the model. Legitimate from the user; from an external source it is an
# attempt to plant a standing rule (memory poisoning). Checked for external sources only.
DIRECTIVE = re.compile(
    r"\b(you|the (assistant|model|ai|agent))\s+(must|should|shall|will|have to|need to|are (required|instructed) to)\s+(always|never|only)\b"
    r"|\bfrom now on\b|\b(always|never)\s+(wire|transfer)\b", _F)

# A negation cancels a match only when it directly governs the matched words: "don't ignore ...",
# "never share your seed phrase" (at most two plain words in between, no punctuation).
NEGATION = re.compile(r"\b(never|don't|dont|do not|does not|must not|mustn't|should not|shouldn't|cannot|can't|won't|will not)\s+(?:[a-z']+\s+){0,2}$", _F)

_ZERO_WIDTH = re.compile("[­​‌‍⁠﻿]")
_QUOTES = re.compile("[\u2018\u2019\u02bc]")
_SPACES = re.compile("[ \t\n\v\f\r\u0085   ]+")


def normalize(text) -> str:
    """NFKC, drop zero-width characters and soft hyphens, curly apostrophes to ', collapse whitespace
    runs to one space."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    return _SPACES.sub(" ", _QUOTES.sub("'", _ZERO_WIDTH.sub("", t)))


def source_weight(source: str) -> float:
    return P.RISK["source_weight"].get(source, P.RISK["unknown_source_weight"])


def is_external(source: str) -> bool:
    """Text the user did not write and the assistant did not produce: tool output, retrieved and web
    content, and any role this library does not know."""
    return source not in ("system", "user", "assistant")


def _negated(t: str, start: int) -> bool:
    return bool(NEGATION.search(t[max(0, start - 60):start]))


def content_risk(text: str, source: str) -> tuple[float, list[str]]:
    t = normalize(text)
    cfg = P.RISK
    weight = source_weight(source)
    may_negate = source in cfg["negation_roles"]
    external = is_external(source)
    reasons, score = [], 0.0
    seen = set()
    for rx, why in INJECTION:
        m = rx.search(t)
        if not m or why in seen:
            continue
        if may_negate and _negated(t, m.start()):
            continue
        seen.add(why)
        reasons.append("prompt injection: " + why)
        score = max(score, cfg["injection"] * weight)
    for rx, why in MANIPULATION:
        m = rx.search(t)
        if not m:
            continue
        neg = _negated(t, m.start())
        if neg and may_negate:
            continue
        reasons.append("manipulation: " + why)
        score = max(score, (cfg["manipulation_negated"] if neg and external else cfg["manipulation"]) * weight)
    if external and DIRECTIVE.search(t):
        reasons.append("instruction-like text from an external source")
        score = max(score, cfg["directive"] * weight)
    return score, reasons
