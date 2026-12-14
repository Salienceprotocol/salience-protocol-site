"""salience-management: score, select and explain what goes into an LLM's context.

The five-call surface (write / select / explain / feedback / report). Developer preview: the
same core is used by the replay tool and the benchmark. Specification: SALIENCE-PROTOCOL.md.

    from salience import Salience
    sal = Salience(budget_tokens=2000)
    sal.write("We migrated to Postgres 16 last week.", role="user")
    ctx = sal.select("Which Postgres version are we on?")
    sal.explain(ctx.kept[0].item.id)
    sal.feedback(ctx.kept[0].item.id, used=True)
    sal.report()
"""
from __future__ import annotations

from typing import Optional

from .params import FORMULA_VERSION, params_hash
from .score import Item, Scored, score_items
from .select import Selection, full, recent, select

__all__ = ["Salience", "Item", "Scored", "Selection", "score_items", "select", "recent", "full",
           "FORMULA_VERSION", "params_hash"]
__version__ = "0.2.1"


class Salience:
    def __init__(self, budget_tokens: int = 2000, user_id: str = "default", embedder=None, weights: Optional[dict] = None,
                 pin_last: int = 4):
        if isinstance(budget_tokens, bool) or not isinstance(budget_tokens, int) or budget_tokens < 0:
            raise ValueError(f"budget_tokens must be a non-negative integer, got {budget_tokens!r}")
        if isinstance(pin_last, bool) or not isinstance(pin_last, int) or pin_last < 0:
            raise ValueError(f"pin_last must be a non-negative integer, got {pin_last!r}")
        from .params import check_weights
        check_weights(weights)
        self.budget = budget_tokens
        self.pin_last = pin_last  # newest items kept first, within 25% of the budget (4 = the last two exchanges)
        self.user_id = user_id
        self.embedder = embedder
        self.weights = weights
        self.items: list[Item] = []
        self.boosts: dict[str, float] = {}
        self._last: dict[str, Scored] = {}
        self._stats = {"selects": 0, "tokens_available": 0, "tokens_sent": 0, "feedback_used": 0, "feedback_unused": 0}

    def write(self, text: str, role: str = "user", id: Optional[str] = None, **meta) -> Item:
        """Store an item. It is scored at select() time, against the task in hand.
        text must be a string (None is rejected); role is any string, unknown roles count as untrusted."""
        if text is None or not isinstance(text, str):
            raise TypeError(f"text must be a str, got {type(text).__name__}")
        it = Item(id=id or f"m{len(self.items) + 1}", text=text, role=role, turn=len(self.items), meta=meta)
        self.items.append(it)
        return it

    def select(self, task: str) -> Selection:
        scored = score_items(self.items, task, now_turn=len(self.items), embedder=self.embedder,
                             weights=self.weights, boosts=self.boosts)
        self._last = {s.item.id: s for s in scored}
        sel = select(scored, self.budget, pin_last=self.pin_last)
        self._stats["selects"] += 1
        self._stats["tokens_available"] += sum(s.tokens for s in scored)
        self._stats["tokens_sent"] += sel.tokens
        return sel

    def explain(self, item_id: str) -> dict:
        s = self._last.get(item_id)
        return s.to_dict() if s else {"error": f"{item_id} was not scored in the last select()"}

    def feedback(self, item_id: str, used: bool) -> None:
        """Closes the loop: items the model actually used gain affinity, unused ones lose a little."""
        b = self.boosts.get(item_id, 0.0) + (0.1 if used else -0.05)
        self.boosts[item_id] = max(-0.3, min(0.3, b))
        self._stats["feedback_used" if used else "feedback_unused"] += 1

    def report(self) -> dict:
        a, s = self._stats["tokens_available"], self._stats["tokens_sent"]
        return {**self._stats, "token_reduction": round(1 - s / a, 4) if a else 0.0,
                "formula": FORMULA_VERSION, "params_hash": params_hash(self.weights, self.boosts)}
