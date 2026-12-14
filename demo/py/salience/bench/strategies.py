"""Context-selection strategies compared in SalienceBench Layer 1.

Every strategy gets the same inputs (a question with its haystack items and a token budget)
and returns the ids of the items it would put into the model's context. Ranked baselines
(BM25, vector) fill the budget in rank order, skipping items that no longer fit."""
from __future__ import annotations

from typing import Callable

from ..score import score_items
from ..select import select
from ..bm25 import BM25  # noqa: F401  (re-exported: baseline and chats use it)

# ---------- helpers ----------


def _fill(ranked: list, budget: int) -> list:
    out, used = [], 0
    for it in ranked:
        if used + it.tokens <= budget:
            out.append(it)
            used += it.tokens
    return out


def _newest_first(items: list) -> list:
    return sorted(items, key=lambda it: (it.ts or 0.0, it.turn or 0), reverse=True)


# ---------- strategies: (question, budget, ctx) -> list[Item] ----------


def s_recent(q, budget, ctx):
    out, used = [], 0
    for it in _newest_first(q.items):           # stop at the first item that does not fit (FIFO window)
        if used + it.tokens > budget:
            break
        out.append(it)
        used += it.tokens
    return out


def s_bm25(q, budget, ctx):
    sc = ctx.cached(q, "bm25", lambda: BM25([it.text for it in q.items]).scores(q.question))
    ranked = [it for _, it in sorted(zip(sc, q.items), key=lambda p: -p[0])]
    return _fill(ranked, budget)


def _cosines(q, ctx):
    def run():
        e = ctx.embedder
        qv = e.embed_query(q.question)
        dv = e.embed_documents([it.text for it in q.items])
        return [sum(a * b for a, b in zip(qv, v)) for v in dv]
    return ctx.cached(q, "cos", run)


def s_vector(q, budget, ctx):
    cos = _cosines(q, ctx)
    ranked = [it for _, it in sorted(zip(cos, q.items), key=lambda p: -p[0])]
    return _fill(ranked, budget)


def s_recency_vector(q, budget, ctx, recency_weight: float = 0.2):
    """Vector similarity plus a recency bonus (rank-normalised so the scale is fixed)."""
    cos = _cosines(q, ctx)
    order = _newest_first(q.items)
    rank = {id(it): r for r, it in enumerate(order)}
    n = max(1, len(order) - 1)
    score = [(1 - recency_weight) * c + recency_weight * (1 - rank[id(it)] / n) for c, it in zip(cos, q.items)]
    ranked = [it for _, it in sorted(zip(score, q.items), key=lambda p: -p[0])]
    return _fill(ranked, budget)


def s_full(q, budget, ctx):
    return list(q.items)


def s_oracle(q, budget, ctx):
    """Upper bound: only the labelled evidence items (ignores the budget)."""
    return [it for it in q.items if it.id in q.evidence_ids]


def _salience(q, budget, ctx, tier2: bool, fill: bool):
    key = "scored2" if tier2 else "scored1"

    def run():
        # LongMemEval sessions are spread over weeks: decay by elapsed time, not by turn count.
        return score_items(q.items, q.question, now_ts=q.ts, embedder=ctx.embedder if tier2 else None)
    scored = ctx.cached(q, key, run)
    sel = select(scored, budget, min_salience=0.0 if fill else None)
    return [s.item for s in sel.kept]


STRATEGIES: dict = {
    "recent": s_recent,
    "bm25": s_bm25,
    "vector": s_vector,
    "recency_vector": s_recency_vector,
    "salience_t1": lambda q, b, c: _salience(q, b, c, tier2=False, fill=False),
    "salience_t1_fill": lambda q, b, c: _salience(q, b, c, tier2=False, fill=True),
    "salience_t2": lambda q, b, c: _salience(q, b, c, tier2=True, fill=False),
    "salience_t2_fill": lambda q, b, c: _salience(q, b, c, tier2=True, fill=True),
    "full": s_full,
    "oracle": s_oracle,
}
NEEDS_EMBEDDER = {"vector", "recency_vector", "salience_t2", "salience_t2_fill"}
BUDGET_FREE = {"full", "oracle"}


class Context:
    """Per-run state: the embedder and a per-question cache (scores are reused across budgets)."""

    def __init__(self, embedder=None):
        self.embedder = embedder
        self._qid = None
        self._cache: dict = {}

    def cached(self, q, key: str, fn: Callable):
        if q.id != self._qid:
            self._qid, self._cache = q.id, {}
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]
