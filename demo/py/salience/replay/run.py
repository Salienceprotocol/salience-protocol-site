"""Projection mode: replay logged requests through Salience in shadow. No LLM calls.
For each request: tokens with the full history, with most-recent-first at the same budget,
and with Salience; what was dropped and why; risk flags; evidence kept (when labelled)."""
from __future__ import annotations

import time

from .. import params as P
from ..score import score_items
from ..select import full, recent, select


def evidence_recall(phrases: list, texts: list) -> float | None:
    if not phrases:
        return None
    blob = "\n".join(texts).lower()
    return sum(1 for p in phrases if p.lower() in blob) / len(phrases)


def replay_request(req, budget: int) -> dict:
    t0 = time.perf_counter()
    scored = score_items(req.items, req.task, now_turn=len(req.original_messages) - 1)
    sal = select(scored, budget)
    scoring_ms = (time.perf_counter() - t0) * 1000
    rec = recent(scored, budget)
    allh = full(scored)
    pinned = req.pinned_tokens
    pinned_texts = [req.system, req.task]
    return {
        "id": req.id,
        "task": req.task,
        "n_items": len(scored),
        "tokens": {"full": allh.tokens + pinned, "recent": rec.tokens + pinned, "salience": sal.tokens + pinned,
                   "pinned": pinned},
        "evidence": req.evidence,
        "evidence_recall": {
            "full": evidence_recall(req.evidence, pinned_texts + [s.item.text for s in allh.kept]),
            "recent": evidence_recall(req.evidence, pinned_texts + [s.item.text for s in rec.kept]),
            "salience": evidence_recall(req.evidence, pinned_texts + [s.item.text for s in sal.kept]),
        },
        "flags": [{"id": s.item.id, "flags": s.flags} for s in scored if s.flags],
        "risk_blocked": sum(1 for _, why in sal.dropped if why.startswith("blocked")),
        "duplicates": sum(1 for s in scored if s.duplicate_of),
        "scoring_ms": round(scoring_ms, 2),
        "kept": [s.to_dict() for s in sal.kept],
        "dropped": [{**s.to_dict(), "reason": why} for s, why in sal.dropped],
        "recent_ids": rec.kept_ids(),
        "_selections": {"salience": sal, "recent": rec, "full": allh},
    }


def summarize(results: list, budget: int, price_per_mtok: float) -> dict:
    n = len(results) or 1
    avg = lambda k: sum(r["tokens"][k] for r in results) / n
    full_t, rec_t, sal_t = avg("full"), avg("recent"), avg("salience")

    def mean_recall(k):
        vals = [r["evidence_recall"][k] for r in results if r["evidence_recall"][k] is not None]
        return (sum(vals) / len(vals)) if vals else None

    labelled = sum(1 for r in results if r["evidence"])
    # Requests where Salience is actually smaller than full context (short chats are a boundary condition).
    helps = sum(1 for r in results if r["tokens"]["salience"] < r["tokens"]["full"] * 0.9)
    return {
        "requests": len(results),
        "budget": budget,
        "avg_tokens": {"full": round(full_t), "recent": round(rec_t), "salience": round(sal_t)},
        "token_reduction_vs_full": round(1 - sal_t / full_t, 4) if full_t else 0.0,
        "requests_where_salience_saves_10pct": helps,
        "evidence_labelled_requests": labelled,
        "evidence_recall": {k: mean_recall(k) for k in ("full", "recent", "salience")},
        "risk_blocked_items": sum(r["risk_blocked"] for r in results),
        "duplicates_found": sum(r["duplicates"] for r in results),
        "avg_scoring_ms": round(sum(r["scoring_ms"] for r in results) / n, 2),
        "price_per_mtok_input": price_per_mtok,
        "projected_input_cost_per_1k_requests": {
            "full": round(full_t * 1000 * price_per_mtok / 1e6, 2),
            "salience": round(sal_t * 1000 * price_per_mtok / 1e6, 2),
        },
        "formula": P.FORMULA_VERSION,
        "params_hash": P.params_hash(),
        "token_counting": "estimated (~4 characters per token)",
    }


def run_projection(requests: list, budget: int, price_per_mtok: float) -> tuple[list, dict]:
    results = [replay_request(r, budget) for r in requests]
    return results, summarize(results, budget, price_per_mtok)
