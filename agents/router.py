# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/router.py
#  Classifies an incoming query into an intent and answers the non-RAG
#  intents (meta questions about the index, greetings/capability questions)
#  directly — so the retrieve→rerank→summarize pipeline is only used for
#  actual content questions.
#
#  Intents:
#      CONTENT  — a real question about the user's files  → RAG pipeline
#      META     — a question about the index itself       → MetaResponder
#      CHITCHAT — greeting / capability / thanks / help    → ChitchatResponder
# ─────────────────────────────────────────

import re
from collections import Counter
from enum import Enum
from pathlib import Path

from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger

log = get_logger(__name__)


class QueryIntent(str, Enum):
    CONTENT = "content"
    META = "meta"
    CHITCHAT = "chitchat"


# ── Intent classification ──────────────────

# Words that signal the user is asking about a *topic inside* their files, e.g.
# "what files mention decorators". When present, a meta-looking phrase like
# "what files" should still be treated as a CONTENT query, not an index listing.
_TOPIC_CONNECTORS = (
    " about ", " mention", " contain", " regarding ", " related to ",
    " discuss", " that say", " referencing", " reference ", " on the topic",
)

# META — questions about the index / the corpus as a whole (not their content).
_META_PATTERNS = (
    r"\bhow many (files|documents|docs|chunks|things)\b",
    r"\bnumber of (files|documents|docs|chunks)\b",
    r"\b(what|which|list|show)( me)? .*\b(files|documents|folders|directories)\b",
    r"\bwhat (do you know|have you indexed|did you index|is indexed|'s indexed)\b",
    r"\bwhat (file ?types|extensions|kinds? of files)\b",
    r"\b(last|latest) index\b",
    r"\bindex (status|health|stats|statistics)\b",
    r"\bwhen did you (last )?(index|scan|run)\b",
    r"\bare you (healthy|up to date)\b",
    r"\bhow big is (your|the) (index|knowledge base)\b",
)

# CHITCHAT — greetings, capability, help, thanks. Kept deliberately tight so it
# never swallows a real question.
_GREETING_PATTERNS = (
    r"^(hi|hey|hello|yo|sup|howdy|hiya)\b",
    r"^good (morning|afternoon|evening|day)\b",
    r"^how are (you|ya|u)\b",
    r"^what'?s up\b",
)
_CAPABILITY_PATTERNS = (
    r"\bwhat can you do\b",
    r"\bwhat are you (able|capable)\b",
    r"\b(who|what) are you\b",
    r"\bwhat is memex\b",
    r"\bhow (do|does) (you|memex|this) work\b",
    r"\bhow do i (use|talk to|ask) (you|memex|this)\b",
    r"^help\b",
    r"\bwhat should i ask\b",
    r"\bgive me (some )?example",
)
_THANKS_PATTERNS = (
    r"^(thanks|thank you|thx|ty|cheers|nice|great|awesome|perfect|cool)\b",
)


def _matches_any(text: str, patterns) -> bool:
    return any(re.search(p, text) for p in patterns)


def classify_intent(query: str) -> QueryIntent:
    """
    Deterministically classify a query. Rule-based on purpose: it's fast, free,
    predictable, and easy to extend — no extra LLM round-trip just to route.

    Ordering matters: greeting/capability first (they're short and unambiguous),
    then meta, then default to CONTENT (retrieval is the safe fallback for
    anything we're unsure about).
    """
    q = f" {query.strip().lower()} "

    # 1. Greetings / capability / thanks
    if _matches_any(q.strip(), _GREETING_PATTERNS):
        return QueryIntent.CHITCHAT
    if _matches_any(q, _CAPABILITY_PATTERNS):
        return QueryIntent.CHITCHAT
    if _matches_any(q.strip(), _THANKS_PATTERNS):
        return QueryIntent.CHITCHAT

    # 2. Meta — but not if it's really a topical content question
    if not any(c in q for c in _TOPIC_CONNECTORS) and _matches_any(q, _META_PATTERNS):
        return QueryIntent.META

    # 3. Everything else goes through retrieval
    return QueryIntent.CONTENT


# ── Meta responder ─────────────────────────

class MetaResponder:
    """Answers questions about the index itself, straight from the manifest."""

    def __init__(self, manifest: Manifest, vector_store: VectorStore):
        self.manifest = manifest
        self.vector_store = vector_store

    def answer(self, query: str) -> SummarizerResponse:
        stats = self.manifest.stats()
        paths = self.manifest.all_indexed_paths()

        total_files = stats.get("total_files", 0)
        total_chunks = stats.get("total_chunks", 0)
        last_run_at = stats.get("last_run_at")
        last_status = stats.get("last_run_status")

        if total_files == 0:
            return SummarizerResponse(
                text=(
                    "I haven't indexed any files yet. Once indexing finishes, "
                    "you'll be able to ask me questions about your documents, "
                    "notes, and code."
                ),
                sources=[],
            )

        # Breakdown by file type (derived from paths — no extra DB call).
        ext_counts = Counter(Path(p).suffix.lower() or "(no ext)" for p in paths)
        top_exts = ", ".join(
            f"{ext} ({n})" for ext, n in ext_counts.most_common(6)
        )

        lines = [
            f"I've indexed **{total_files:,} files** "
            f"({total_chunks:,} searchable chunks) from your watched folders.",
        ]
        if top_exts:
            lines.append(f"\nBy type: {top_exts}.")
        if last_run_at:
            when = last_run_at[:19].replace("T", " ")
            lines.append(f"\nLast index run: {when} ({last_status}).")
        lines.append(
            "\nAsk me anything about what's *inside* those files and I'll answer "
            "with citations."
        )

        return SummarizerResponse(text="".join(lines), sources=[])


# ── Chitchat / capability responder ────────

class ChitchatResponder:
    """Handles greetings and 'what can you do' style questions with a helpful,
    onboarding-style reply instead of running retrieval over the user's files."""

    _CAPABILITY_REPLY = (
        "I'm **Memex**, your personal knowledge assistant. I've read and indexed "
        "your files, and I answer questions using only what's actually in them — "
        "with the source file cited on every answer.\n\n"
        "I'm best at **content questions about your documents, notes, and code**. "
        "Try things like:\n"
        "- \"What did I write about cross-encoder re-ranking?\"\n"
        "- \"How do I run the FrameSmith optimizer?\"\n"
        "- \"Summarize my notes on distributed consensus.\"\n"
        "- \"Where did I describe the ArxivLens embedding pipeline?\"\n\n"
        "You can also ask about the index itself — e.g. \"how many files did you "
        "index?\" The sidebar shows live stats, and each answer has an expandable "
        "\"source passages\" panel so you can see exactly what I based it on."
    )

    _GREETING_REPLY = (
        "Hi! I'm Memex — I can answer questions about your own files. "
        "Ask me something like *\"what did I write about X?\"* or *\"how do I run "
        "project Y?\"*, or say **\"what can you do?\"** for more examples."
    )

    _THANKS_REPLY = "You're welcome! Ask me anything else about your files."

    def answer(self, query: str) -> SummarizerResponse:
        q = query.strip().lower()
        if _matches_any(q, _THANKS_PATTERNS):
            text = self._THANKS_REPLY
        elif _matches_any(q, _GREETING_PATTERNS) and not _matches_any(q, _CAPABILITY_PATTERNS):
            text = self._GREETING_REPLY
        else:
            text = self._CAPABILITY_REPLY
        return SummarizerResponse(text=text, sources=[])
