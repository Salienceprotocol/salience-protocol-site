"""Score items against a task: salience, confidence and risk, with a full explanation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from . import features as Fx
from . import params as P
from .bm25 import BM25
from .risk import content_risk
from .text import as_text, est_tokens, shingles


@dataclass
class Item:
    id: str
    text: str
    role: str = "user"               # system | user | assistant | tool | retrieved | web
    kind: Optional[str] = None       # filled by classify() when None
    turn: Optional[int] = None       # position in the conversation (for turn-based decay)
    ts: Optional[float] = None       # unix seconds (for time-based decay)
    tokens: Optional[int] = None
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.text = as_text(self.text)         # None -> "", other non-strings -> str()
        if self.role is None:
            self.role = "user"
        if self.meta is None:
            self.meta = {}


@dataclass
class Scored:
    item: Item
    salience: float
    value: float
    decay: float
    confidence: float
    risk: float
    tokens: int
    factors: dict
    notes: dict
    flags: list
    duplicate_of: Optional[str] = None
    formula: str = P.FORMULA_VERSION
    params_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.item.id, "role": self.item.role, "kind": self.item.kind, "tokens": self.tokens,
            "salience": round(self.salience, 4), "value": round(self.value, 4), "decay": round(self.decay, 4),
            "confidence": round(self.confidence, 4), "risk": round(self.risk, 4),
            "factors": {k: round(v, 4) for k, v in self.factors.items()}, "notes": self.notes,
            "flags": self.flags, "duplicate_of": self.duplicate_of,
            "formula": self.formula, "params_hash": self.params_hash,
        }


def _novelty(items: list, order: list) -> dict:
    """For each item: highest word-pair overlap (Jaccard) with any EARLIER item, and which one.
    Uses an inverted index over word pairs, so only items that share pairs are compared
    (near-linear instead of comparing every pair of items)."""
    shs = {i: shingles(items[i].text) for i in order}
    index: dict = {}                     # word pair -> list of earlier item positions
    out = {}
    pos = {i: k for k, i in enumerate(order)}
    # Very common word pairs ("of the") appear in most items; counting them is slow and carries
    # little signal. Above this many postings a pair is ignored for the overlap count (so overlap
    # can be slightly under-estimated for long conversations; exact for short ones).
    max_postings = max(64, len(order) // 10)
    for i in order:
        sh = shs[i]
        counts: dict = {}
        for g in sh:
            post = index.get(g, ())
            if len(post) > max_postings:
                continue
            for j in post:
                counts[j] = counts.get(j, 0) + 1
        best, best_j = 0.0, None
        for j, inter in counts.items():
            jac = inter / (len(sh) + len(shs[j]) - inter)
            # ties: the earliest item (in time order) is the original, whatever the set iteration order
            if jac > best or (jac == best and best_j is not None and pos[j] < pos[best_j]):
                best, best_j = jac, j
        best_id = items[best_j].id if best_j is not None else None
        out[i] = (best, best_id)
        if len(sh) >= 3:
            for g in sh:
                index.setdefault(g, []).append(i)
    return out


def score_items(items: list[Item], task: str, *, now_turn: Optional[int] = None, now_ts: Optional[float] = None,
                embedder=None, weights: Optional[dict] = None, boosts: Optional[dict] = None) -> list[Scored]:
    """Score every item. Novelty and duplicate risk compare each item with EARLIER items only
    (by turn, then ts, then list order), so the first copy of a repeated text is the original.

    weights: custom value weights (known factor names, finite, >= 0); boosts: feedback per item id or kind,
    each in [-1, 1]. Both are folded into the params_hash reported with every score."""
    weights = P.check_weights(weights)
    boosts = _check_boosts(boosts)
    task = as_text(task)
    w = {**P.VALUE_WEIGHTS, **weights}
    wsum = sum(max(0.0, x) for x in w.values()) or 1.0
    ph = P.params_hash(weights, boosts)
    for it in items:
        if not isinstance(it, Item):
            raise TypeError(f"score_items expects Item objects, got {type(it).__name__}")
        it.text = as_text(it.text)
        if it.kind is None:
            it.kind = Fx.classify(it.role, it.text)
        elif it.kind in P.PRIVILEGED_KINDS and it.role not in P.INSTRUCTION_ROLES:
            it.meta = {**(it.meta or {}), "kind_downgraded_from": it.kind}
            it.kind = "fact"               # only the user or the system can set standing rules
        if it.tokens is None:
            it.tokens = est_tokens(it.text)

    idf = Fx.idf_table([it.text for it in items] + [task])
    cos = [None] * len(items)
    if embedder is not None:
        # Embedders may need different prefixes for queries and documents (e.g. nomic-embed-text).
        if hasattr(embedder, "embed_query"):
            q = embedder.embed_query(task)
            docs = embedder.embed_documents([it.text for it in items])
        else:
            vecs = embedder.embed([task] + [it.text for it in items])
            q, docs = vecs[0], vecs[1:]
        cos = [sum(a * b for a, b in zip(q, v)) for v in docs]

    order = sorted(range(len(items)), key=lambda i: (
        items[i].turn if items[i].turn is not None else 10 ** 9,
        items[i].ts if items[i].ts is not None else 0.0, i))
    novelty = _novelty(items, order)

    # 0.2.0 relevance: lexical match = BM25 (max-normalised per task) blended with the keyword/entity
    # match; then each item inherits part of its neighbour's relevance (question <-> answer,
    # tool call <-> result, chunks of one message), within the same session.
    rcfg = P.RELEVANCE
    bm = BM25([it.text for it in items]).scores(task) if items else []
    top = max(bm) if bm and max(bm) > 0 else 1.0
    raw, facts = [], []
    for i, it in enumerate(items):
        f, notes = {}, {}
        lex, notes["relevance"] = Fx.relevance(it.text, task, idf, cos[i])
        b25 = bm[i] / top
        f["_lex"], f["_bm25"] = round(lex, 4), round(b25, 4)
        raw.append(rcfg["bm25_mix"] * b25 + (1 - rcfg["bm25_mix"]) * lex)
        facts.append((f, notes))
    rel = adjacent_relevance(items, order, raw, rcfg["adjacency"])

    out = []
    for i, it in enumerate(items):
        f, notes = facts[i]
        f["relevance"] = min(1.0, rel[i])
        if rel[i] > raw[i] + 1e-9:
            notes["relevance"] += " · next to a relevant turn"
        f["importance"], notes["importance"] = Fx.importance(it.kind, it.text)
        f["actionability"], notes["actionability"] = Fx.actionability(it.kind, it.text)
        f["affinity"], notes["affinity"] = Fx.affinity(it.kind, it.text, boosts.get(it.id, boosts.get(it.kind, 0.0)))
        sim, dup_id = novelty[i]
        short = len(shingles(it.text)) < 3
        f["novelty"] = 0.5 if short else max(0.0, 1.0 - sim)
        notes["novelty"] = "too short to compare" if short else (
            f"repeats {dup_id} ({round(sim * 100)}% same)" if sim >= 0.5 else "new information" if sim < 0.2 else "partly seen before")
        f["persistence"], notes["persistence"] = Fx.persistence(it.kind)
        out.append(_finish(it, f, notes, w, wsum, now_turn, now_ts, sim, dup_id, short, ph))
    return out


def _check_boosts(boosts) -> dict:
    if not boosts:
        return {}
    if not isinstance(boosts, dict):
        raise TypeError("boosts must be a dict of item id or kind -> number")
    for k, v in boosts.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not -1.0 <= v <= 1.0:
            raise ValueError(f"boost for {k!r} must be a number in [-1, 1], got {v!r}")
    return dict(boosts)


def adjacent_relevance(items: list, order: list, raw: list, gamma: float) -> list:
    """rel_i = max(raw_i, gamma * raw of the item just before or after it in time, same session)."""
    rel = list(raw)
    if gamma <= 0:
        return rel
    sess = lambda i: (items[i].meta or {}).get("session")
    for a, b in zip(order, order[1:]):
        if sess(a) == sess(b):
            rel[a] = max(rel[a], gamma * raw[b])
            rel[b] = max(rel[b], gamma * raw[a])
    return rel


def combine(f: dict, decay: float, w: dict, wsum: float) -> tuple:
    """value and salience from factors: relevance is not decayed, the other factors are."""
    value = sum(max(0.0, w[k]) * f[k] for k in w) / wsum
    rel = max(0.0, w["relevance"]) * f["relevance"]
    return value, (rel + decay * (value * wsum - rel)) / wsum


def _finish(it, f, notes, w, wsum, now_turn, now_ts, sim, dup_id, short, ph):
    age_t = (now_turn - it.turn) if (now_turn is not None and it.turn is not None) else None
    age_h = ((now_ts - it.ts) / 3600.0) if (age_t is None and now_ts is not None and it.ts is not None) else None
    d, notes["urgency"] = Fx.decay(it.kind, age_t, age_h)
    value, salience = combine(f, d, w, wsum)
    conf, notes["confidence"] = Fx.source_confidence(it.role)
    risk, reasons = content_risk(it.text, it.role)
    flags = list(reasons)
    duplicate_of = None
    if not short and sim >= 0.8:
        duplicate_of = dup_id
        flags.append(f"duplicate of {dup_id}")
        risk = max(risk, P.RISK["duplicate"])
    if reasons:
        conf = min(conf, P.RISK["flagged_confidence"])
    down = (it.meta or {}).get("kind_downgraded_from")
    if down:
        flags.append(f"kind {down} is not accepted from role {it.role}; scored as fact")
    return Scored(item=it, salience=salience, value=value, decay=d, confidence=conf, risk=risk,
                  tokens=it.tokens, factors=f, notes=notes, flags=flags, duplicate_of=duplicate_of,
                  params_hash=ph)
