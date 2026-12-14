"""Okapi BM25 (pure Python). Used as a relevance signal in scoring and as a baseline."""
from __future__ import annotations

import math

from .text import content_words


class BM25:
    """Okapi BM25 over stemmed content words (k1=1.2, b=0.75). Pure Python."""

    def __init__(self, docs: list, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = []
        df: dict = {}
        for d in docs:
            counts: dict = {}
            for w in content_words(d):
                counts[w] = counts.get(w, 0) + 1
            self.tf.append(counts)
            for w in counts:
                df[w] = df.get(w, 0) + 1
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def scores(self, query: str) -> list:
        q = sorted(set(content_words(query)))     # sorted: float sums in a fixed order
        out = []
        for counts, dl in zip(self.tf, self.len):
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * dl / (self.avg or 1.0))
            for w in q:
                f = counts.get(w)
                if f:
                    s += self.idf.get(w, 0.0) * f * (self.k1 + 1) / (f + norm)
            out.append(s)
        return out
