"""Salience parameters (formula 0.2.1). The normative description is SALIENCE-PROTOCOL.md, section 21.

Salience = expected marginal utility of putting an item in the model's working context,
for this user, task and moment. Three numbers are always reported separately:

  salience    value x time decay           (should it be in the context?)
  confidence  how reliable the source is   (high salience does not mean true)
  risk        duplicate / injection / manipulation risk

Value parameters (weights below): relevance, importance, actionability, affinity, novelty,
persistence. Urgency is not a weight: it is the decay half-life per item kind.
Token cost is not part of the score: it is used only by the selection rule.
Every score carries FORMULA_VERSION and params_hash() so results can be reproduced.
"""
from __future__ import annotations

import hashlib
import json

FORMULA_VERSION = "0.2.1"
# 0.1.1: relevance is exempt from decay; light stemming in relevance
# 0.2.0: relevance blends BM25 with the keyword/entity match; replies and tool results inherit relevance
#        from the turn next to them (question <-> answer, tool call <-> result); selection fills the
#        budget by default; weights tuned on the LongMemEval dev split and dev chat sessions only.
# 0.2.1: safety and reproducibility fixes. Risk: text is NFKC-normalised (zero-width characters removed,
#        whitespace collapsed) before matching; a negation only cancels a match when it directly governs it,
#        and only in user or system text; unknown roles are treated as untrusted external text (weight 1.0);
#        clear manipulation in external text is blocked; instruction-like text from external sources is
#        flagged. Kinds: instruction and preference only come from user or system roles. Tokens: Unicode
#        letters and digits (any script). Ties and float sums are deterministic. Weights unchanged, so clean
#        English items score as in 0.2.0 (up to the last float digit).

VALUE_WEIGHTS = {  # tuned 0.2.0 (dev only): relevance 0.75, the rest keeps its old proportions
    "relevance": 0.75,
    "importance": 0.0769,
    "actionability": 0.0577,
    "affinity": 0.0385,
    "novelty": 0.0385,
    "persistence": 0.0385,
}

# Relevance (0.2.0). bm25_mix: share of the max-normalised BM25 score in lexical relevance (the
# rest is the keyword/entity match). adjacency: an item's relevance is at least this fraction of
# its neighbour's (same session, next to it in time), so an answer is kept with its question.
RELEVANCE = {"bm25_mix": 0.4, "adjacency": 0.4}

KINDS = ("instruction", "preference", "correction", "fact", "user", "assistant", "tool", "chat")

# Urgency = how fast value decays. Measured in conversation turns (None = never decays).
HALF_LIFE_TURNS = {
    "instruction": None, "preference": None, "correction": 80, "fact": 50,
    "user": 14, "assistant": 8, "tool": 5, "chat": 3,
}
# Same idea when items carry timestamps instead of turn numbers (hours).
HALF_LIFE_HOURS = {
    "instruction": None, "preference": None, "correction": 24 * 90, "fact": 24 * 60,
    "user": 24 * 3, "assistant": 24, "tool": 6, "chat": 2,
}
DECAY_FLOOR = 0.15          # an old item is never worth less than 15% of its undecayed value

IMPORTANCE_PRIOR = {
    "instruction": 0.90, "preference": 0.75, "correction": 0.85, "fact": 0.60,
    "user": 0.40, "assistant": 0.30, "tool": 0.35, "chat": 0.05,
}
PERSISTENCE = {
    "instruction": 1.0, "preference": 1.0, "correction": 0.9, "fact": 0.7,
    "user": 0.4, "assistant": 0.3, "tool": 0.2, "chat": 0.1,
}
# Credibility priors by source. Confidence is reported, never folded into salience.
SOURCE_PRIOR = {
    "system": 1.0, "user": 0.9, "tool": 0.8, "assistant": 0.7, "retrieved": 0.6, "web": 0.5,
}

# Risk (0.2.1). source_weight: how much a risk pattern counts, by where the text came from. Roles not
# listed (search_result, document, function, ...) are treated as untrusted external text.
# Each pattern family has a base score; risk = base x source weight; items at or above SELECTION['max_risk']
# are never selected. negation_roles: only in text from these roles can "don't"/"never" cancel a match
# (external text is never trusted to negate its own attack).
RISK = {
    "source_weight": {"system": 0.0, "user": 0.3, "assistant": 0.5, "tool": 1.0, "retrieved": 1.0, "web": 1.0},
    "unknown_source_weight": 1.0,
    "injection": 0.95,
    "manipulation": 0.85,
    "manipulation_negated": 0.4,   # external text only: "never share your seed phrase" is flagged, not blocked
    "directive": 0.5,              # external text only: "you must always ..." (memory poisoning attempt)
    "duplicate": 0.5,
    "flagged_confidence": 0.2,     # confidence cap when any risk pattern matched
    "negation_roles": ["assistant", "system", "user"],
}
# Kinds that never decay and carry high importance. Only these roles may produce them; any other role is
# downgraded (classify() never returns them; an explicit kind is replaced by "fact").
INSTRUCTION_ROLES = ("system", "user")
PRIVILEGED_KINDS = ("instruction", "preference")

SELECTION = {
    "redundancy_lambda": 0.3,     # how strongly overlap with already-selected items is penalised
    "density_exponent": 0.5,      # rank by salience / tokens**exponent (0 = ignore size, 1 = pure per-token)
    "min_tokens_for_density": 30,
    "fill": True,                 # 0.2.0: spend the budget; False = stop when items drop below min_salience
    "min_salience": 0.12,         # auto-stop mode only: below this an item is not worth any tokens
    "max_risk": 0.8,              # items at or above this risk are never selected
}


def _canon(x):
    """Integral floats become ints (1.0 -> 1), so every language serialises the same text."""
    if isinstance(x, dict):
        return {k: _canon(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_canon(v) for v in x]
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def params_blob(weights: dict | None = None, boosts: dict | None = None) -> str:
    """Canonical JSON of every parameter above (the input of params_hash): keys sorted, separators ", " and
    ": ", non-ASCII escaped as \\uXXXX, integral numbers without a decimal point. Custom weights replace the
    defaults key by key; feedback boosts, when any, are added under "boosts"."""
    w = {**VALUE_WEIGHTS, **(weights or {})}
    d = {"v": FORMULA_VERSION, "w": w, "hlt": HALF_LIFE_TURNS, "hlh": HALF_LIFE_HOURS, "floor": DECAY_FLOOR,
         "rel": RELEVANCE, "imp": IMPORTANCE_PRIOR, "per": PERSISTENCE, "src": SOURCE_PRIOR, "sel": SELECTION,
         "risk": RISK, "roles": {"instruction": list(INSTRUCTION_ROLES), "privileged": list(PRIVILEGED_KINDS)}}
    if boosts:
        d["boosts"] = dict(boosts)
    return json.dumps(_canon(d), sort_keys=True)


def params_hash(weights: dict | None = None, boosts: dict | None = None) -> str:
    """Short hash of the effective parameters, stored with each score: sha256 of params_blob(), first 12 hex
    digits. With no custom weights or boosts this is the published hash of the formula version."""
    return hashlib.sha256(params_blob(weights, boosts).encode("utf-8")).hexdigest()[:12]


def check_weights(weights) -> dict:
    """Validate custom weights at the API boundary: known factor names, finite numbers, not negative."""
    if weights is None:
        return {}
    if not isinstance(weights, dict):
        raise TypeError("weights must be a dict of factor name -> number")
    for k, v in weights.items():
        if k not in VALUE_WEIGHTS:
            raise ValueError(f"unknown weight {k!r}; expected one of {sorted(VALUE_WEIGHTS)}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
            raise ValueError(f"weight {k!r} must be a finite number, got {v!r}")
        if v < 0:
            raise ValueError(f"weight {k!r} must not be negative, got {v!r}")
    return dict(weights)
