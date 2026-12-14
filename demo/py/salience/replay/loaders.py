"""Read LLM request logs. One JSON object per line (JSONL). Accepted shapes:

  {"messages": [{"role": "...", "content": "..."}, ...]}                       OpenAI-style chat
  {"system": "...", "messages": [...]}                                         Anthropic-style
  {"request": {...one of the above...}, "response": ...}                       request/response log
  content may be a string or a list of blocks ({"type": "text", "text": ...}).
Optional per line: "id", and "evidence": ["phrase", ...] = facts the answer needs (enables
the offline evidence-recall check; the sample logs have it, real logs usually don't).

Each request becomes: pinned messages (system prompt + the final user message = the task)
and candidate items (everything in between, long messages split into chunks)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

from ..score import Item
from ..text import est_tokens, split_chunks


@dataclass
class Request:
    id: str
    system: str
    task: str
    items: list                      # list[Item] (history, chunked)
    evidence: list = field(default_factory=list)
    original_messages: list = field(default_factory=list)   # [(role, text)] as logged, incl. task

    @property
    def pinned_tokens(self) -> int:
        return (est_tokens(self.system) if self.system else 0) + est_tokens(self.task)


def _text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict):
                if b.get("type") in ("text", "input_text", "output_text"):
                    parts.append(b.get("text", ""))
                elif b.get("type") == "tool_result":
                    parts.append(_text(b.get("content")))
                elif b.get("type") == "tool_use":
                    parts.append(f"[tool call {b.get('name', '')}] {json.dumps(b.get('input', {}))[:2000]}")
        return "\n".join(p for p in parts if p)
    if isinstance(content, dict):
        return _text([content])
    return str(content)


def parse_record(rec: dict, idx: int, chunk_tokens: int = 350) -> Optional[Request]:
    body = rec.get("request", rec)
    msgs = body.get("messages") or []
    system = _text(body.get("system"))
    rows = []
    for m in msgs:
        role = m.get("role", "user")
        if role in ("function",):
            role = "tool"
        if role == "developer":
            role = "system"
        txt = _text(m.get("content"))
        if role == "user" and isinstance(m.get("content"), list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in m["content"]):
            role = "tool"
        if not txt.strip():
            continue
        if role == "system":
            system = (system + "\n\n" + txt).strip()
            continue
        rows.append((role, txt))
    last_user = max((i for i, (r, _) in enumerate(rows) if r == "user"), default=None)
    if last_user is None:
        return None
    task = rows[last_user][1]
    items = []
    for turn, (role, txt) in enumerate(rows[:last_user]):
        chunks = split_chunks(txt, chunk_tokens)
        for c, chunk in enumerate(chunks):
            iid = f"m{turn}" if len(chunks) == 1 else f"m{turn}#{c + 1}"
            items.append(Item(id=iid, text=chunk, role=role, turn=turn))
    return Request(id=str(rec.get("id", f"req-{idx + 1}")), system=system, task=task, items=items,
                   evidence=list(rec.get("evidence") or []), original_messages=rows[:last_user + 1])


def load_jsonl(path: str, limit: Optional[int] = None, chunk_tokens: int = 350) -> tuple[list, list]:
    """Returns (requests, problems). Bad lines are reported, not fatal."""
    reqs, problems = [], []
    with open(path, encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            line = line.strip()
            if not line:
                continue
            try:
                r = parse_record(json.loads(line), i, chunk_tokens)
            except (json.JSONDecodeError, AttributeError, TypeError) as e:
                problems.append(f"line {i + 1}: {e}")
                continue
            if r is None:
                problems.append(f"line {i + 1}: no user message, skipped")
                continue
            reqs.append(r)
            if limit and len(reqs) >= limit:
                break
    return reqs, problems
