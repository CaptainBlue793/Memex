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
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from agents.overview import filter_note, short_folder
from agents.query_agent import RetrievalFilters, passes_filters
from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.file_types import EXTENSION_MAP, ParserStrategy
from utils.logger import get_logger

log = get_logger(__name__)


class QueryIntent(str, Enum):
    CONTENT = "content"
    FILES = "files"         # content question answered by file name; set by the graph
    META = "meta"
    CHITCHAT = "chitchat"
    PROJECTS = "projects"   # "how many projects do I have?" — agents/overview.py
    RECENT = "recent"       # "what have I been working on lately?" — agents/overview.py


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
# Every extension Memex reads, without its dot: "how many png files", "jpgs".
_EXT_WORDS = sorted({ext.lstrip(".") for ext in EXTENSION_MAP}, key=len, reverse=True)
_META_DETERMINERS = _words(
    "all", "of", "my", "the", "your", "indexed", "searchable", "total",
    "pdf", "word", "docx", "markdown", "md", "text", "txt", "python", "py",
    "code", "image", "csv", "json", "html", "excel", "xlsx", "powerpoint", "pptx",
    "jupyter", "ipynb", *map(re.escape, _EXT_WORDS),
) + "*"
_META_NOUN = _words(
    "files", "documents", "docs", "spreadsheets", "presentations", "notebooks", "chunks", "folders", "directories", "things",
    "file ?types", "extensions", "(?:kinds?|types?) of files",
    "pdfs", "photos", "images", "pictures", "slides",
    *(re.escape(word) + "s" for word in _EXT_WORDS),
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


# PROJECTS and RECENT — questions about the whole collection that retrieval can't
# answer (it reads ~8 passages: it can't count, and has no sense of "lately").
# Whole-message matches, like everything above: "which projects use pytorch?"
# has words left over and goes to retrieval.
_ON_MACHINE = "(?:on|in) (?:this|my|the) (?:computer|machine|pc|laptop) "
_PROJECTS_RE = re.compile(
    "(?:how many|what|which) projects "
    f"(?:do i have |have i got |are there )?(?:(?:are |live )?{_ON_MACHINE})?"
    "|what are my projects "
    "|do i have any projects "
    "|(?:list|show(?: me)?) (?:all )?(?:of )?(?:my )?projects "
)
_LATELY = (
    "(?:lately|recently|this week|last week|this month|these days|today|yesterday"
    "|right now|now) "
)
_RECENT_RE = re.compile(
    # The time word may be left out: these only ever mean recent work.
    "(?:what have i been (?:working on|doing|up to) "
    "|what have i worked on "
    "|what (?:am|was) i working on "
    "|what did i work on "
    "|what files (?:did|have) i (?:change|changed|edit|edited|modify|modified|touch|touched"
    "|work on|worked on) "
    "|what files (?:have )?changed "
    f")(?:{_LATELY})?"
    # Without a time word these are follow-ups ("What changed?" after a
    # question about release notes), which retrieval must get.
    "|(?:what did i (?:do|change|edit) |what (?:has )?changed |what have i (?:done|changed|edited) )"
    f"{_LATELY}"
    "|(?:(?:show|list)(?: me)? |what are )?(?:my )?(?:recent|latest|newest|recently changed) "
    "(?:files|documents|docs|work|changes) "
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
    text = _without_opener(_normalise(query))
    if _META_RE.fullmatch(text):
        return QueryIntent.META
    if _PROJECTS_RE.fullmatch(text):
        return QueryIntent.PROJECTS
    if _RECENT_RE.fullmatch(text):
        return QueryIntent.RECENT
    return QueryIntent.CONTENT


# ── One file type ──────────────────────────

@dataclass(frozen=True)
class FileType:
    """A kind of file a question names: "PDFs", "photos", ".csv files"."""
    singular: str
    plural: str
    extensions: frozenset[str]


_IMAGE_EXTS = frozenset(
    ext for ext, strategy in EXTENSION_MAP.items() if strategy is ParserStrategy.IMAGE
)
_PDF = FileType("PDF file", "PDF files", frozenset({".pdf"}))
_WORD = FileType("Word document", "Word documents", frozenset({".docx"}))
_SHEET = FileType("spreadsheet", "spreadsheets", frozenset({".xlsx", ".xlsm", ".csv"}))
_CSV = FileType("CSV file", "CSV files", frozenset({".csv"}))
_SLIDES = FileType("presentation", "presentations", frozenset({".pptx"}))
_NOTEBOOK = FileType("notebook", "notebooks", frozenset({".ipynb"}))
_IMAGE = FileType("image", "images", _IMAGE_EXTS)
_PYTHON = FileType("Python file", "Python files", frozenset({".py"}))
_MARKDOWN = FileType("Markdown file", "Markdown files", frozenset({".md"}))
_TEXT = FileType("text file", "text files", frozenset({".txt"}))

_TYPE_WORDS: dict[str, FileType] = {
    **dict.fromkeys(("pdf", "pdfs"), _PDF),
    **dict.fromkeys(("word", "docx"), _WORD),
    **dict.fromkeys(("spreadsheet", "spreadsheets", "excel", "xlsx"), _SHEET),
    "csv": _CSV,
    **dict.fromkeys(("presentation", "presentations", "powerpoint", "pptx", "slides"), _SLIDES),
    **dict.fromkeys(("notebook", "notebooks", "jupyter", "ipynb"), _NOTEBOOK),
    **dict.fromkeys(("image", "images", "photo", "photos", "picture", "pictures"), _IMAGE),
    **dict.fromkeys(("python", "py"), _PYTHON),
    **dict.fromkeys(("markdown", "md"), _MARKDOWN),
    **dict.fromkeys(("text", "txt"), _TEXT),
}
_EXT_SET = frozenset(_EXT_WORDS)
# An extension written out: ".csv files". Starts with a letter, so "v2.0" isn't one.
_DOTTED_EXT_RE = re.compile(r"(?<![\w.])\.([a-z][a-z0-9]{0,5})\b")


def parse_file_type(query: str) -> FileType | None:
    """The one kind of file a question about the index names, or None for all files."""
    text = query.lower()
    dotted = _DOTTED_EXT_RE.search(text)
    if dotted:
        ext = "." + dotted.group(1)
        return FileType(f"`{ext}` file", f"`{ext}` files", frozenset({ext}))
    for word in re.findall(r"[a-z0-9]+", text):
        if word in _TYPE_WORDS:
            return _TYPE_WORDS[word]
        # An extension without its dot: "png files", "jpgs".
        bare = word[:-1] if word.endswith("s") and word[:-1] in _EXT_SET else word
        if bare in _EXT_SET:
            ext = "." + bare
            return FileType(f"`{ext}` file", f"`{ext}` files", frozenset({ext}))
    return None


# ── Meta responder ─────────────────────────

_TYPES_LISTED = 10      # file types named in the index summary


class MetaResponder:
    """Answers questions about the index itself, straight from the manifest."""

    def __init__(self, manifest: Manifest, vector_store: VectorStore):
        self.manifest = manifest
        self.vector_store = vector_store

    def answer(self, query: str, filters: RetrievalFilters | None = None) -> SummarizerResponse:
        file_type = parse_file_type(query)
        # Every indexed path, files with no text (photos) included: the stats'
        # file count leaves those out.
        paths = self.manifest.all_indexed_paths() if file_type is not None else []
        if paths:
            return SummarizerResponse(
                text=self._count(file_type, paths, filters or RetrievalFilters()), sources=[]
            )
        return self._summary()

    def _count(self, file_type: FileType, paths: list[str], filters: RetrievalFilters) -> str:
        """How many files of one type, and the folders most of them are in."""
        matches = [
            p for p in paths
            if Path(p).suffix.lower() in file_type.extensions
            and (not filters.active or passes_filters(p, filters))
        ]
        note = filter_note(filters)
        if not matches:
            return f"You have no {file_type.plural} in the index.{note}"

        n = len(matches)
        folders = Counter(Path(p).parent for p in matches).most_common(3)
        if n == 1:
            where = f"It's in `{short_folder(folders[0][0])}`."
        elif len(folders) == 1:
            where = f"All of them are in `{short_folder(folders[0][0])}`."
        else:
            named = [f"`{short_folder(folder)}` ({count:,})" for folder, count in folders]
            where = "Most are in " + ", ".join(named[:-1]) + " and " + named[-1] + "."
        label = file_type.singular if n == 1 else file_type.plural
        return f"You have **{n:,}** {label}. {where}{note}"

    def _summary(self) -> SummarizerResponse:
        stats = self.manifest.stats()

        # Every indexed file, those with no text (photos) included: the stats'
        # file count and extension list only cover files with searchable text.
        paths = self.manifest.all_indexed_paths()
        total_files = len(paths)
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

        # Breakdown by file type, most common first, saying how many more there are.
        types = Counter(Path(p).suffix.lower() or "(no extension)" for p in paths).most_common()
        top_exts = ", ".join(f"{ext} ({n:,})" for ext, n in types[:_TYPES_LISTED])
        if len(types) > _TYPES_LISTED:
            more = len(types) - _TYPES_LISTED
            top_exts += f" and {more} more type{'' if more == 1 else 's'}"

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

    # Generic on purpose: it's what anyone sees from the Help tile.
    _CAPABILITY_REPLY = (
        "I'm **Memex**. I've read the files in the folders you chose, and I answer "
        "questions from what's actually in them, citing the files I used.\n\n"
        "Things to try:\n"
        "- \"How many projects do I have?\" or \"What have I been working on lately?\"\n"
        "- \"Summarise my notes on *a topic*\" or \"What did I write about *a topic*?\"\n"
        "- \"Compare *one thing* and *another*\"\n"
        "- \"Where is my resume file?\" finds a file by its name; click it to open it.\n"
        "- \"What kinds of files do I have?\" or \"How many PDFs do I have?\" tell you "
        "what's indexed.\n\n"
        "Every answer lists its sources underneath, and each one opens with a click."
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
