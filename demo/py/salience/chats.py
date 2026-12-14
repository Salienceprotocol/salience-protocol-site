"""Analyse a user's own chat history: for each past question, what would full history, the most
recent messages, keyword search (BM25) and Salience have put in the context, and how much of
what the real reply relied on would still be there?

No labels exist in real chat history, so "reply support" is a proxy: the specific words and
numbers the real assistant reply reused from EARLIER in the chat (not from the question itself).
If a strategy's context still contains them, the model could have written that reply.

Reads: ChatGPT export (conversations.json), Claude.ai export (conversations.json), JSONL logs
(one {"messages": [...]} per line), a single {"messages": [...]} object or message list, and
plain text with "User:" / "Assistant:" style speaker lines.

  python -m salience.chats conversations.json --budget 2000 --json my-report.json
Runs entirely locally. The browser app runs this same file in Pyodide."""
from __future__ import annotations

import json
import re
from datetime import datetime

from .replay.loaders import Request, _text
from .replay.run import replay_request, summarize
from .score import Item
from .text import STOP, entities, est_tokens, split_chunks, words

# ---------- parsing ----------

SPEAKER = re.compile(r"^\s*(user|you|human|me|q|assistant|chatgpt|gpt|claude|ai|bot|model|a)\s*[:>]\s?(.*)$", re.I)
USERISH = {"user", "you", "human", "me", "q"}


def _ts(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _role(r: str) -> str:
    r = (r or "").lower()
    if r in ("human", "user"):
        return "user"
    if r in ("assistant", "model", "bot", "ai"):
        return "assistant"
    if r in ("tool", "function"):
        return "tool"
    return r or "user"


def _chatgpt(conv: dict) -> list:
    mapping = conv.get("mapping") or {}
    node = conv.get("current_node")
    if node not in mapping:          # fall back to the newest leaf
        leaves = [k for k, v in mapping.items() if not v.get("children")]
        node = leaves[-1] if leaves else None
    chain = []
    while node and node in mapping:
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    out = []
    for n in reversed(chain):
        m = n.get("message") or {}
        role = _role((m.get("author") or {}).get("role"))
        if role == "system":
            continue
        c = m.get("content") or {}
        parts = c.get("parts") or ([c.get("text")] if c.get("text") else [])
        text = "\n".join(p if isinstance(p, str) else _text(p) for p in parts if p).strip()
        if text:
            out.append((role, text, _ts(m.get("create_time"))))
    return out


def _claude(conv: dict) -> list:
    out = []
    for m in conv.get("chat_messages") or []:
        text = (m.get("text") or "").strip() or _text(m.get("content")).strip()
        if text:
            out.append((_role(m.get("sender")), text, _ts(m.get("created_at"))))
    return out


def _messages(msgs: list) -> list:
    out = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        role = _role(m.get("role") or m.get("sender") or m.get("author"))
        text = _text(m.get("content") if "content" in m else m.get("text")).strip()
        if text and role != "system":
            out.append((role, text, _ts(m.get("created_at") or m.get("timestamp"))))
    return out


_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def _claude_code(records: list) -> list:
    """Claude Code session transcripts (~/.claude/projects/*/*.jsonl): one event per line.
    Each user prompt becomes a user message, the assistant's text for that turn becomes the reply
    right after it, and the turn's tool calls and results follow as tool messages (history for later
    questions). Thinking blocks and harness reminders are left out; tool output is cut at 8,000 chars."""
    sessions: dict = {}
    for d in records:
        if not isinstance(d, dict):
            continue
        if d.get("type") not in ("user", "assistant") or not isinstance(d.get("message"), dict) or d.get("isMeta"):
            continue
        sid = d.get("sessionId") or "session"
        conv = sessions.setdefault(sid, {"turns": [], "title": None})
        ts = _ts(d.get("timestamp"))
        content = d["message"].get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        for b in blocks:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if d["type"] == "user" and t == "text":
                text = _REMINDER.sub("", b.get("text") or "").strip()
                if text and not text.startswith(("<command-", "<local-command", "[Request interrupted", "<task-notification>",
                                                 "<artifact-content", "This session is being continued")):
                    conv["turns"].append({"user": (text, ts), "reply": [], "tools": []})
                    conv["title"] = conv["title"] or text[:60]
            elif not conv["turns"]:
                continue
            elif t == "tool_result":
                out = _REMINDER.sub("", _text(b.get("content"))).strip()
                if out:
                    conv["turns"][-1]["tools"].append(("tool", out[:8000], ts))
            elif d["type"] == "assistant" and t == "text" and (b.get("text") or "").strip():
                conv["turns"][-1]["reply"].append((b["text"].strip(), ts))
            elif d["type"] == "assistant" and t == "tool_use":
                conv["turns"][-1]["tools"].append(("tool", f"[tool call {b.get('name', '')}] " + json.dumps(b.get("input", {}), ensure_ascii=False)[:3000], ts))
    out = []
    for sid, conv in sessions.items():
        msgs = []
        for tr in conv["turns"]:
            msgs.append(("user",) + tr["user"])
            if tr["reply"]:
                msgs.append(("assistant", "\n\n".join(t for t, _ in tr["reply"]), tr["reply"][-1][1]))
            msgs.extend(tr["tools"])
        if msgs:
            out.append({"id": sid, "title": conv["title"] or sid, "messages": msgs})
    return out


def _plain(text: str) -> list:
    out, role, buf = [], None, []
    for line in text.splitlines():
        m = SPEAKER.match(line)
        if m:
            if role and "".join(buf).strip():
                out.append((role, "\n".join(buf).strip(), None))
            who = m.group(1).lower()
            role, buf = ("user" if who in USERISH else "assistant"), [m.group(2)]
        elif role:
            buf.append(line)
    if role and "".join(buf).strip():
        out.append((role, "\n".join(buf).strip(), None))
    return out


def load_path(path: str) -> list:
    """Read a file from disk. JSONL is streamed line by line, and Claude Code transcripts keep only
    user/assistant events (a session file can be hundreds of MB of snapshots and request blobs)."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        head = fh.read(4096)
    first = head.lstrip("\ufeff").lstrip()[:1]
    if first == "{" and "\n{" in head:
        recs = []
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):     # e.g. a line like [1, 2]
                    continue
                if isinstance(d.get("message"), dict) and d.get("type") in ("user", "assistant"):
                    recs.append({k: d.get(k) for k in ("type", "sessionId", "timestamp", "isMeta", "message")})
                elif "type" not in d or "messages" in d or "request" in d:
                    recs.append(d)
        if any(r.get("type") in ("user", "assistant") for r in recs[:500]):
            return _claude_code(recs)
        return parse_any(json.dumps(recs), path)
    with open(path, encoding="utf-8", errors="replace") as fh:
        return parse_any(fh.read(), path)


def parse_any(raw: str, name: str = "upload") -> list:
    """Returns [{"id", "title", "messages": [(role, text, ts)]}]."""
    raw = raw.lstrip("﻿")
    convs = []
    data = None
    try:
        data = json.loads(raw)
    except ValueError:
        lines = [l for l in raw.splitlines() if l.strip()]
        if lines and all(l.lstrip().startswith("{") for l in lines[:5]):
            data = []
            for l in lines:
                try:
                    d = json.loads(l)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    data.append(d)
    if data is None:
        msgs = _plain(raw)
        return [{"id": "chat-1", "title": name, "messages": msgs}] if msgs else []
    if isinstance(data, list) and data and all(isinstance(d, dict) for d in data[:50]) and \
            any(d.get("type") in ("user", "assistant") and isinstance(d.get("message"), dict) for d in data[:200]):
        return _claude_code([d for d in data if isinstance(d, dict)])
    if isinstance(data, dict):
        data = data.get("conversations") or ([data] if ("messages" in data or "mapping" in data or "chat_messages" in data) else [])
    for i, c in enumerate(data if isinstance(data, list) else []):
        if not isinstance(c, dict):
            continue
        if "mapping" in c:
            msgs = _chatgpt(c)
        elif "chat_messages" in c:
            msgs = _claude(c)
        elif "messages" in c or "request" in c:
            body = c.get("request", c)
            body = body if isinstance(body, dict) else {}
            msgs = _messages(body.get("messages") or []) if isinstance(body.get("messages") or [], list) else []
        elif "role" in c and "content" in c:      # a flat list of messages = one conversation
            return [{"id": "chat-1", "title": name, "messages": _messages(data)}]
        else:
            continue
        if msgs:
            convs.append({"id": str(c.get("id") or c.get("uuid") or c.get("conversation_id") or f"chat-{i + 1}"),
                          "title": str(c.get("title") or c.get("name") or f"Conversation {i + 1}"), "messages": msgs})
    return convs


# ---------- reply-support proxy ----------

_IDENT = re.compile(r"[0-9_./:@#-]")


def support_terms(reply: str, question: str, history: list, max_terms: int = 12) -> list:
    """Specific details the real reply reused from earlier history and that were not in the question:
    numbers, identifiers and names (capitalised mid-sentence in the reply), plus longer words that
    come from the same earlier message as one of those. Each must be rare in the history, so
    'python' in a Python chat does not count. A proxy, not a label."""
    hist_l = [h.lower() for h in history]
    qw = set(words(question))
    # names: capitalised mid-sentence, i.e. right after a lower-case word or a comma ("on the NUC with")
    caps = {m.group(0).lower() for m in re.finditer(r"(?<=[a-z0-9,] )[A-Z][a-zA-Z0-9]+", reply)}
    limit = max(1, int(0.2 * len(hist_l)))

    def where(w):
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])")
        return [i for i, h in enumerate(hist_l) if pat.search(h)]

    strong, weak = {}, {}
    low = reply.lower()                     # entities() is a set: order by position so results are deterministic
    for w in dict.fromkeys(sorted(entities(reply), key=lambda e: (low.find(e), e)) + words(reply)):
        if w in qw or w in STOP or len(w) < 2:
            continue
        is_strong = bool(_IDENT.search(w)) or w in caps
        if not is_strong and len(w) < 7:
            continue
        hits = where(w)
        if not hits or len(hits) > limit:
            continue
        (strong if is_strong else weak)[w] = set(hits)
    anchor = set().union(*strong.values()) if strong else set()
    out = list(strong) + [w for w, h in weak.items() if h & anchor]
    return out[:max_terms]


# ---------- analysis ----------

def _candidates(conv: dict, min_history: int, per_conv: int) -> list:
    """Positions of user questions that have earlier history and a reply right after them."""
    msgs = conv["messages"]
    idx = [i for i, (r, _, _) in enumerate(msgs)
           if r == "user" and i >= min_history and i + 1 < len(msgs) and msgs[i + 1][0] == "assistant"]
    if per_conv and len(idx) > per_conv:            # evenly spaced, always including the last one
        step = len(idx) / per_conv
        idx = sorted({idx[min(len(idx) - 1, int(len(idx) - 1 - k * step))] for k in range(per_conv)})
    return idx


def _build(conv: dict, i: int, chunk_tokens: int):
    msgs = conv["messages"]
    items = []
    for turn, (role, txt, ts) in enumerate(msgs[:i]):
        chunks = split_chunks(txt, chunk_tokens)
        for c, chunk in enumerate(chunks):
            iid = f"m{turn}" if len(chunks) == 1 else f"m{turn}#{c + 1}"
            items.append(Item(id=iid, text=chunk, role=role, turn=turn, ts=ts))
    task, reply = msgs[i][1], msgs[i + 1][1]
    ev = support_terms(reply, task, [m[1] for m in msgs[:i]])
    req = Request(id=f"{conv['id']}#{i}", system="", task=task, items=items, evidence=ev,
                  original_messages=[(r, t) for r, t, _ in msgs[:i + 1]])
    return req, reply


def term_recall(terms: list, texts: list):
    """Share of terms present as whole words (so '14' does not match '2014')."""
    if not terms:
        return None
    blob = "\n".join(texts).lower()
    return sum(1 for t in terms if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", blob)) / len(terms)


def min_cover_tokens(terms: list, items: list):
    """Tokens of the smallest set of earlier messages (greedy set cover) that still contains every
    detail the reply used: the most a perfect selector could cut without losing any of them."""
    if not terms:
        return None
    pats = {t: re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])") for t in terms}
    cover = []
    for it in items:
        low = it.text.lower()
        got = {t for t, p in pats.items() if p.search(low)}
        if got:
            cover.append((got, it.tokens))
    need, used = set().union(*(g for g, _ in cover)) if cover else set(), 0
    while need:
        g, tok = max(cover, key=lambda c: len(c[0] & need) / max(c[1], 1))
        if not g & need:
            break
        need -= g
        used += tok
    return used


def _bm25_kept(req, budget: int) -> list:
    from .bench.strategies import BM25
    sc = BM25([it.text for it in req.items]).scores(req.task)
    out, used = [], 0
    for _, it in sorted(zip(sc, req.items), key=lambda p: -p[0]):
        if used + it.tokens <= budget:
            out.append(it)
            used += it.tokens
    return out


def analyze(convs: list, budget: int = 2000, price: float = 3.0, per_conv: int = 0, max_requests: int = 120,
            min_history: int = 4, chunk_tokens: int = 350, progress=None, pick: str = "longest",
            slim: bool = False) -> dict:
    # Pick questions first (cheaply, by history length), then build only those: an export can hold
    # thousands of conversations. Longest histories first, since that is where selection matters.
    cands = []
    for c in convs:
        lens = [len(t) for _, t, _ in c["messages"]]
        run, acc = [], 0
        for L in lens:
            run.append(acc)
            acc += L
        for i in _candidates(c, min_history, per_conv):
            cands.append((run[i], c, i))
    if pick == "spread" and len(cands) > max_requests:   # evenly across the history, early to late
        order = sorted(cands, key=lambda x: (convs.index(x[1]), x[2]))
        step = len(order) / max_requests
        chosen = [order[int(k * step)] for k in range(max_requests)]
    else:                                                  # longest histories: where selection matters most
        cands.sort(key=lambda x: -x[0])
        chosen = sorted(cands[:max_requests], key=lambda x: (convs.index(x[1]), x[2]))
    total = len(chosen)
    results = []
    for k, (_, c, i) in enumerate(chosen):
        req, reply = _build(c, i, chunk_tokens)
        r = replay_request(req, budget)
        r.pop("_selections", None)
        bm = _bm25_kept(req, budget)
        r["tokens"]["bm25"] = sum(it.tokens for it in bm) + r["tokens"]["pinned"]
        by_id = {it.id: it.text for it in req.items}
        mc = min_cover_tokens(req.evidence, req.items)
        r["tokens"]["min_cover"] = None if mc is None else mc + r["tokens"]["pinned"]
        for d in r["kept"] + r["dropped"]:          # the page shows and searches message text
            d["_text"] = by_id.get(d["id"], "")
        arms = {"full": list(by_id), "recent": r["recent_ids"], "salience": [k["id"] for k in r["kept"]],
                "bm25": [it.id for it in bm]}
        r["evidence_recall"] = {a: term_recall(req.evidence, [req.task] + [by_id[i] for i in ids]) for a, ids in arms.items()}
        r["bm25_ids"] = [it.id for it in bm]
        if slim:   # big histories: keep only what salience sent and dropped items holding a needed detail
            pats = [re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])") for t in req.evidence]
            r["dropped"] = [d for d in r["dropped"] if any(p.search(d["_text"].lower()) for p in pats)]
            r["recent_ids"], r["bm25_ids"] = r["recent_ids"][-400:], r["bm25_ids"][:400]
        r["conversation"] = c["title"]
        r["reply"] = reply[:1500]
        r.pop("flags", None)
        results.append(r)
        if progress is not None:
            progress(k + 1, total)
    s = summarize(results, budget, price) if results else {"requests": 0}
    if results:
        n = len(results)
        s["avg_tokens"]["bm25"] = round(sum(r["tokens"]["bm25"] for r in results) / n)
        vals = [r["evidence_recall"]["bm25"] for r in results if r["evidence_recall"]["bm25"] is not None]
        s["evidence_recall"]["bm25"] = (sum(vals) / len(vals)) if vals else None
        s["conversations"] = len(convs)
        s["messages"] = sum(len(c["messages"]) for c in convs)
        s["history_tokens_total"] = sum(est_tokens(t) for c in convs for _, t, _ in c["messages"])
        s["evidence_kind"] = "reply support (proxy): specific terms the real reply reused from earlier in the chat"
        s["questions_available"] = len(cands)
        s["requests_with_support_terms"] = sum(1 for r in results if r["evidence"])
        s["requests_where_history_exceeds_budget"] = sum(1 for r in results if r["tokens"]["full"] - r["tokens"]["pinned"] > budget)
    return {"summary": s, "quality": None, "results": results}


def analyze_text(raw: str, name: str = "upload", **kw) -> str:
    convs = parse_any(raw, name)
    rep = analyze(convs, **kw)
    return json.dumps(rep, ensure_ascii=False)


def main(argv=None) -> int:
    import argparse
    import sys
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="salience-chats", description=__doc__.split("\n\n")[0])
    ap.add_argument("file")
    ap.add_argument("--budget", type=int, default=2000)
    ap.add_argument("--price", type=float, default=3.0, help="$ per million input tokens")
    ap.add_argument("--per-conv", type=int, default=0, help="max questions per conversation (0 = all)")
    ap.add_argument("--max-requests", type=int, default=120)
    ap.add_argument("--pick", choices=["longest", "spread"], default="longest",
                    help="which questions to replay when there are more than --max-requests")
    ap.add_argument("--slim", action="store_true", help="smaller JSON for very long histories")
    ap.add_argument("--json", default="chat-report.json")
    a = ap.parse_args(argv)
    convs = load_path(a.file)
    print(f"{len(convs)} conversations, {sum(len(c['messages']) for c in convs):,} messages, "
          f"~{sum(est_tokens(t) for c in convs for _, t, _ in c['messages']):,} tokens", flush=True)
    rep = analyze(convs, a.budget, a.price, a.per_conv, a.max_requests, pick=a.pick, slim=a.slim,
                  progress=lambda i, n: print(f"\r  {i}/{n} questions replayed", end="", flush=True))
    print()
    with open(a.json, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False)
    s = rep["summary"]
    if not s.get("requests"):
        print("No replayable questions found (need a user question with earlier history and a reply after it).")
        return 1
    er = s["evidence_recall"]
    p = lambda x: "-" if x is None else f"{x * 100:.0f}%"
    print(f"{s['conversations']} conversations, {s['requests']} questions replayed at a {a.budget}-token budget")
    print(f"  tokens per question: full {s['avg_tokens']['full']:,} · recent {s['avg_tokens']['recent']:,} · "
          f"keyword {s['avg_tokens']['bm25']:,} · salience {s['avg_tokens']['salience']:,}")
    print(f"  reply support kept: recent {p(er['recent'])} · keyword {p(er['bm25'])} · salience {p(er['salience'])}")
    print(f"JSON: {a.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
