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
#                 (or FILES, if it names a file that exists — see file_finder.py)
#      META     — a question about the index itself       → MetaResponder
#      CHITCHAT — greeting / capability / thanks / help    → ChitchatResponder
# ─────────────────────────────────────────

import re
from enum import Enum

from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger

log = get_logger(__name__)


class QueryIntent(str, Enum):
    CONTENT = "content"
    FILES = "files"         # content question answered by file name; set by the graph
    META = "meta"
    CHITCHAT = "chitchat"


# ── Intent classification ──────────────────
#
# A canned reply is only right when the WHOLE message is small talk or a
# question about the index. So every pattern below is matched against the entire
# message, never searched for inside it: "great, thanks" is thanks, but "great
# expectations summary" has words left over and goes to retrieval. A wrong trip
# through retrieval costs a few seconds; a wrong canned reply loses the question.
#
# Patterns run on normalised text (see `_normalise`): lowercase, no punctuation
# or apostrophes, and one space after every word.


def _words(*alternatives: str) -> str:
    """Regex for one of these words/phrases, including its trailing space."""
    return f"(?:(?:{'|'.join(alternatives)}) )"


_GREETING = _words(
    "hi", "hey", "hello", "yo", "sup", "howdy", "hiya",
    "good (?:morning|afternoon|evening|day)",
)
_PRAISE = _words(
    "thanks", "thank you", "thx", "ty", "cheers",
    "nice", "great", "awesome", "perfect", "cool",
)

# Polite lead-ins that may come before the actual message.
_OPENER_RE = re.compile(
    f"(?:{_GREETING}|{_PRAISE}|" + _words("ok", "okay", "there", "memex") + ")+"
)

# Words that can surround praise without making it a question.
_THANKS_RE = re.compile(
    f"(?:{_PRAISE}|" + _words(
        "ok", "okay", "yes", "memex", "so much", "very much", "a lot", "again",
        "for", "that", "thats", "this", "it", "is", "was", "the", "your", "all",
        "really", "very", "so", "super", "helpful", "useful",
        "help", "answer", "job", "work", "one",
    ) + ")+"
)

_HOW_ARE_YOU_RE = re.compile(
    "(?:" + _words("how are (?:you|ya|u)") + _words("doing", "today") + "*|"
    + _words("whats up", "what is up") + ")" + _words("memex") + "?"
)

_CAPABILITY_RE = re.compile(_words(
    "help(?: me)?(?: please)?",
    "what can you do(?: for me)?",
    "what are you (?:able to do|capable of(?: doing)?)",
    "(?:who|what) are you",
    "(?:what is|whats) memex",
    "how (?:do|does) (?:you|memex|this)(?: app)? work",
    "how do i (?:use|talk to|ask) (?:you|memex|this)(?: app)?",
    "what (?:should|can) i ask(?: you)?",
    "give me (?:some |an )?examples?(?: questions?)?",
))

# META — questions about the index / the corpus as a whole (not their content).
_META_ASK = _words(
    "please", "can you", "could you", "do you know", "tell me", "and", "so",
) + "*"
_META_DETERMINERS = _words(
    "all", "of", "my", "the", "your", "indexed", "searchable", "total",
    "pdf", "word", "docx", "markdown", "md", "text", "txt", "python", "py",
    "code", "image", "csv", "json", "html", "excel", "xlsx", "powerpoint", "pptx",
    "jupyter", "ipynb",
) + "*"
_META_NOUN = _words(
    "files", "documents", "docs", "spreadsheets", "presentations", "notebooks", "chunks", "folders", "directories", "things",
    "file ?types", "extensions", "(?:kinds?|types?) of files",
)
# What may follow the noun: only words that keep the question about the index.
_META_TAIL = _words(
    "are", "is", "there", "do", "did", "does", "have", "has", "been", "you", "i",
    "we", "memex", "know", "about", "see", "search", "can", "got", "index",
    "indexed", "in", "the", "your", "my", "knowledge base", "total", "so far",
    "now", "right now", "currently", "please",
) + "*"

_META_RE = re.compile(
    _META_ASK + "(?:"
    + _words("how many", "(?:whats |what is )?the number of", "number of",
             "what", "which", "list", "show(?: me)?")
    + _META_DETERMINERS + _META_NOUN + _META_TAIL + "|"
    + _words("what do you know", "what have you indexed", "what did you index",
             "what is indexed", "whats indexed") + _META_TAIL + "|"
    + _words("when was", "whats", "what is", "what was", "show(?: me)?") + "?"
    + _words("the", "your") + "?"
    + _words("(?:last|latest) index(?: run)?",
             "index (?:status|health|stats|statistics|size)") + "|"
    + _words("when did you (?:last )?(?:index|scan|run)") + _META_TAIL + "|"
    + _words("are you (?:healthy|up to date)") + "|"
    + _words("how big is (?:your|the) (?:index|knowledge base)")
    + ")"
)


def _normalise(query: str) -> str:
    """Lowercase, drop punctuation, and leave exactly one space after each word."""
    text = re.sub(r"['’]", "", query.lower())
    return "".join(f"{word} " for word in re.sub(r"[^\w\s]", " ", text).split())


def _without_opener(text: str) -> str:
    """Drop a polite lead-in: "hi there, what can you do" → "what can you do"."""
    opener = _OPENER_RE.match(text)
    return text[opener.end():] if opener else text


def _chitchat_kind(query: str) -> str | None:
    """'thanks' | 'greeting' | 'capability' when the whole message is small talk."""
    text = _normalise(query)
    rest = _without_opener(text)
    if _CAPABILITY_RE.fullmatch(rest):
        return "capability"
    if _THANKS_RE.fullmatch(text) and re.search(rf"\b{_PRAISE}", text):
        return "thanks"
    if _HOW_ARE_YOU_RE.fullmatch(rest):
        return "greeting"
    if text and not rest and re.search(rf"\b{_GREETING}", text):
        return "greeting"
    return None


def classify_intent(query: str) -> QueryIntent:
    """
    Deterministically classify a query. Rule-based on purpose: it's fast, free,
    predictable, and easy to extend — no extra LLM round-trip just to route.

    Anything that isn't entirely small talk or entirely about the index is
    CONTENT: retrieval is the safe fallback whenever we're unsure.
    """
    if _chitchat_kind(query):
        return QueryIntent.CHITCHAT
    if _META_RE.fullmatch(_without_opener(_normalise(query))):
        return QueryIntent.META
    return QueryIntent.CONTENT


# ── Meta responder ─────────────────────────

class MetaResponder:
    """Answers questions about the index itself, straight from the manifest."""

    def __init__(self, manifest: Manifest, vector_store: VectorStore):
        self.manifest = manifest
        self.vector_store = vector_store

    def answer(self, query: str) -> SummarizerResponse:
        stats = self.manifest.stats()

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

        # Breakdown by file type — searchable files only, matching total_files.
        top_exts = ", ".join(
            f"{ext} ({n})" for ext, n in self.manifest.distinct_extensions()[:6]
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
        "To find a file by its name, ask *\"where is my passport_scan file?\"* — "
        "then click it to open it.\n\n"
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
        kind = _chitchat_kind(query)
        if kind == "thanks":
            text = self._THANKS_REPLY
        elif kind == "greeting":
            text = self._GREETING_REPLY
        else:
            text = self._CAPABILITY_REPLY
        return SummarizerResponse(text=text, sources=[])
