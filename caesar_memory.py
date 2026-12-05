"""
caesar_memory.py - Caesar's episodic memory and retrieval (RAG). Julia's file.

Caesar's notebook (written during the interviews) and the public transcript grow all
game, and soon get too long to send whole. Before a Caesar moment (an elimination,
immunity, a tie-break), retrieve() ranks every notebook entry and public line by how
relevant it is to that moment and keeps the best few. Plain-Python TF-IDF and cosine
similarity: no extra AI calls, no new packages, no API key.

  retrieve(query, notebook, transcript, k=4)  -> [hit, ...]  each hit = {"id", "kind", "text", "score"}
  evidence_text(hits)                          -> a block for Caesar's prompt, every item tagged by id
  checked_citations(cited, hits)               -> only the ids Caesar cited that were really retrieved
  record(moment, hits, cited, line, fallback)  -> keeps a trace for the screen and the evaluation
  reset_traces() / drain_traces()              -> the engine clears them before a step and collects
                                                  them after it, so they always land in the right game

Only PUBLIC things are searchable: the notebook (built from public interviews) and the
public transcript. Never private 1-on-1s, confessionals, notes or guesses.

RETRIEVAL_ON = False (or CAESAR_RAG=0 in the environment) switches retrieval off, so the
evaluation can compare Caesar with and without it.
"""
import contextvars
import math
import os
import re
from collections import Counter

RETRIEVAL_ON = os.environ.get("CAESAR_RAG", "1") != "0"

# Small words that say nothing about relevance
STOP = set("""a an and are as at be but by do for from had has have he her his i if in is it its
just me my not of on or our she so that the their them they this to too was we were what when
who will with you your yeah okay oh like really honestly darling caesar""".split())


def _tokens(text):
    return [w for w in re.findall(r"[a-z']+", str(text).lower()) if w not in STOP and len(w) > 2]


def _documents(notebook, transcript):
    docs = []
    for entry in (notebook or {}).values():
        if not entry:
            continue
        name = entry.get("name", "")
        # Each field keeps its label, because they're different kinds of knowledge:
        # an interpretation, their exact words, and a hunch
        parts = [f"{label}: {entry[field]}" for field, label in
                 (("observation", "his read (an interpretation)"), ("quote", "their exact words"),
                  ("storyline", "his hunch (not something that happened)")) if entry.get(field)]
        docs.append({"id": entry["id"], "kind": "notebook", "who": name,
                     "text": f"{name}'s interview: " + "; ".join(parts)})
    for i, line in enumerate(transcript or []):
        speaker = line.split(":", 1)[0].strip()
        if speaker in ("Game", "Caesar") or ":" not in line:
            continue  # rules notices and Caesar's own lines aren't evidence about the contestants
        docs.append({"id": f"line_{i}", "kind": "transcript", "who": speaker, "text": line})
    return docs


def retrieve(query, notebook=None, transcript=None, k=4, min_score=0.05, notebook_slots=2):
    """The k most relevant public memories for this moment (TF-IDF + cosine similarity).
    Up to notebook_slots of them are his own notebook cards, so his distilled notes always
    compete with the (much longer) transcript instead of being drowned out by it."""
    if not RETRIEVAL_ON:
        return []
    docs = _documents(notebook, transcript)
    query_words = Counter(_tokens(query))
    if not docs or not query_words:
        return []
    doc_words = [Counter(_tokens(d["text"])) for d in docs]
    df = Counter(w for words in doc_words for w in words)
    idf = {w: math.log((1 + len(docs)) / (1 + n)) + 1 for w, n in df.items()}

    def vector(words):
        return {w: c * idf.get(w, 0.0) for w, c in words.items()}

    q = vector(query_words)
    q_norm = math.sqrt(sum(v * v for v in q.values())) or 1.0
    scored = []
    for doc, words in zip(docs, doc_words):
        d = vector(words)
        d_norm = math.sqrt(sum(v * v for v in d.values())) or 1.0
        score = sum(q[w] * d.get(w, 0.0) for w in q) / (q_norm * d_norm)
        if score >= min_score:
            scored.append({**doc, "score": round(score, 3)})
    scored.sort(key=lambda h: -h["score"])
    notes = [h for h in scored if h["kind"] == "notebook"][:min(k, notebook_slots)]
    lines = [h for h in scored if h["kind"] != "notebook"][:max(0, k - len(notes))]
    return sorted(notes + lines, key=lambda h: -h["score"])


def evidence_text(hits):
    """Retrieved memories for Caesar's prompt, each tagged with its id so he can cite it."""
    if not hits:
        return ""
    lines = []
    for h in hits:
        label = "your notebook" if h["kind"] == "notebook" else "said on the island"
        lines.append(f"[{h['id']}] ({label}) {h['text']}")
    return ("WHAT YOU REMEMBER THAT FITS THIS MOMENT (cite the ids you use in \"used\"):\n"
            + "\n".join(lines) + "\n"
            "Your notebook reads are interpretations, not established facts, and your hunches are not "
            "events that happened. Only their exact words and lines said on the island show what "
            "someone actually said.\n\n")


def checked_citations(cited, hits):
    """Keep only cited ids that were actually retrieved (a link, not proof of faithful use)."""
    allowed = {h["id"] for h in hits}
    out = []
    for c in (cited if isinstance(cited, list) else []):
        if isinstance(c, str) and c in allowed and c not in out:
            out.append(c)
    return out


# Traces live in a context variable, not a plain global, so two games running at once
# (two browser tabs) never mix them up. The engine resets before each step and drains after.
_TRACES = contextvars.ContextVar("caesar_traces", default=None)


def reset_traces():
    _TRACES.set([])


def record(moment, hits, cited, line, fallback=False):
    """fallback=True: the AI's answer was unusable or repaired, so nothing is credited to the
    evidence. fake=True traces come from fake mode and never count in the evaluation."""
    import llm
    traces = _TRACES.get()
    if traces is None:
        traces = []
        _TRACES.set(traces)
    traces.append({"moment": moment, "retrieved": [h["id"] for h in hits],
                   "scores": {h["id"]: h["score"] for h in hits},
                   "cited": [] if fallback else list(cited), "line": line,
                   "fallback": bool(fallback), "fake": bool(getattr(llm, "FAKE_AI", False))})


def drain_traces():
    out = _TRACES.get() or []
    _TRACES.set([])
    return out
