# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/file_finder.py
#  Finds files by NAME ("where is my passport_scan file?"), straight from the
#  manifest — no embedding, no LLM. Retrieval only ever sees the text inside
#  files, so a photo called passport.jpg is invisible to it.
#
#  A file list is only returned when the question asks for a file AND a name
#  matches. Everything else carries on to normal retrieval, so a misread
#  question costs a moment, never the answer.
# ─────────────────────────────────────────

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePath

from agents.query_agent import RetrievalFilters, passes_filters
from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest
from utils.file_types import EXTENSION_MAP, ParserStrategy
from utils.logger import get_logger
from utils.open_file import OPENABLE

log = get_logger(__name__)

MAX_RESULTS = 10


# ── Reading the question ───────────────────

_IMAGE_EXTS = frozenset(
    ext for ext, strategy in EXTENSION_MAP.items() if strategy is ParserStrategy.IMAGE
)
# Words that say what KIND of file is wanted. They rank results rather than
# exclude them: "my cv pdf" should still turn up cv.docx if that's all there is.
_KINDS: dict[str, frozenset[str]] = {
    **dict.fromkeys(("pdf", "pdfs"), frozenset({".pdf"})),
    **dict.fromkeys(
        ("photo", "photos", "picture", "pictures", "pic", "pics", "image", "images"),
        _IMAGE_EXTS,
    ),
    **dict.fromkeys(("spreadsheet", "spreadsheets", "excel"), frozenset({".xlsx", ".xlsm", ".csv"})),
    **dict.fromkeys(
        ("presentation", "presentations", "slides", "powerpoint"), frozenset({".pptx"})
    ),
    **dict.fromkeys(("notebook", "notebooks"), frozenset({".ipynb"})),
}
_FILE_WORDS = {"file", "files", "document", "documents", "doc", "docs", *_KINDS}

# Dropped from the question before matching: they're never the name itself.
_FILLER = _FILE_WORDS | set(
    "a an the my our this that these those any some it they them "
    "is are was were in on at of for to i please now again "
    "called named saved stored located kept computer pc laptop machine".split()
)
# Names one thing goes by: a résumé is often saved as a CV ("résumé" is
# already "resume" once accents are folded).
_ALIASES: dict[str, tuple[str, ...]] = {
    "resume": ("resume", "cv"),
    "cv": ("cv", "resume"),
}
_CURRICULUM_VITAE_RE = re.compile(r"\bcurriculum\s+vitae\b", re.I)

# "the document about X" asks for contents, which is retrieval's job.
_TOPIC_RE = re.compile(
    r"\b(?:about|mention(?:s|ing)?|contain(?:s|ing)?|says?|describ(?:es|ing)|where|which|with)\b",
    re.I,
)

_LEAD_IN_RE = re.compile(
    r"(?:(?:hi|hey|hello|ok|okay|memex|please|(?:can|could) you|help me(?: to)?|"
    r"tell me|do you know|i (?:need|want) to)\b[\s,!.]*)+",
    re.I,
)
# Always about a file's location.
_SAVED_RE = re.compile(
    r"(?:where (?:did|do|have) i (?:put|saved?|stored?|keep|kept|leave|left)|"
    r"(?:which|what) (?:folder|directory) (?:is|are|has))\b",
    re.I,
)
# About a location, but of what? "where is my X" counts; "where is Paris" doesn't.
_WHERE_RE = re.compile(
    r"where(?:['’]?s| is| are| was| were| (?:can|could|do|would) i find)\b", re.I
)
# Only about a file if the question says so: "find my notes on Raft" isn't.
_FIND_RE = re.compile(
    r"(?:find|locate|open|look for|search for|do i have|have i got|is there)\b", re.I
)
_FILE_NAME_RE = re.compile(
    r"[^\W_]+_\w+|\w\.(?:" + "|".join(ext[1:] for ext in EXTENSION_MAP) + r")\b", re.I
)
_CALLED_RE = re.compile(r"\b(?:called|named)\b", re.I)


@dataclass(frozen=True)
class FileRequest:
    """A question that asks for a file by name."""
    text: str                   # the question, without its lead ("where is my …")
    terms: tuple[str, ...]      # words the file's name (or folder) must contain
    kinds: frozenset[str]       # extensions to rank first
    explicit: bool              # clearly means a file, not just "where is my X"


def _fold(text: str) -> str:
    """Drop accents but keep case: "Résumé" → "Resume"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def parse_file_request(query: str) -> FileRequest | None:
    """What file the question is asking for, or None if it isn't asking for one."""
    text = query.strip().rstrip("?!. ")
    lead_in = _LEAD_IN_RE.match(text)
    if lead_in:
        text = text[lead_in.end():]

    saved, where = _SAVED_RE.match(text), _WHERE_RE.match(text)
    lead = saved or where or _FIND_RE.match(text)
    if lead:
        rest = text[lead.end():]
    elif _FILE_NAME_RE.search(text) and not re.search(r"\s", text):
        rest = text                             # just a file name, nothing else
    else:
        return None

    words = re.findall(r"[^\W_]+", _CURRICULUM_VITAE_RE.sub("cv", _fold(rest)).casefold())
    called = bool(_CALLED_RE.search(rest))
    explicit = bool(called or _FILE_NAME_RE.search(rest) or _FILE_WORDS & set(words))
    if not (explicit or saved or (where and "my" in words)):
        return None
    if _TOPIC_RE.search(rest) and not called:
        return None

    terms = tuple(dict.fromkeys(w for w in words if w not in _FILLER))
    if not terms:
        return None
    kinds = frozenset().union(*(_KINDS[w] for w in words if w in _KINDS))
    return FileRequest(text=rest.strip(), terms=terms, kinds=kinds, explicit=explicit)


# ── Matching names ─────────────────────────

# PassportScan → Passport Scan, HTTPServer → HTTP Server.
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


class _Name:
    """A file or folder name, split the ways a person might type it."""

    def __init__(self, name: str):
        folded = _fold(name)
        pieces = re.findall(r"[^\W\d_]+|\d+", _CAMEL_RE.sub(" ", folded).casefold())
        self.words = {*re.findall(r"[^\W_]+", folded.casefold()), *pieces}
        # The name with no separators, from each word onwards, so "framesmith"
        # finds frame_smith. Starting only at words keeps "port" out of "report".
        self._tails = ["".join(pieces[i:]) for i in range(len(pieces))]

    def starts_word(self, text: str) -> bool:
        return any(tail.startswith(text) for tail in self._tails)

    def score(self, term: str) -> int:
        """2 = a whole word of the name, 1 = the start of one, 0 = no match."""
        singular = term[:-1] if len(term) > 4 and term.endswith("s") else term
        if term in self.words or singular in self.words:
            return 2
        # One or two letters start far too many words to mean anything.
        return int(len(term) > 2 and self.starts_word(singular))


def _score(path: str, terms: tuple[str, ...]) -> int:
    """
    How well a path fits: 0 unless every term matches. Folder names may supply
    some of the terms ("framesmith readme"), but never all of them.
    """
    name = _Name(PurePath(path).name)
    if len(terms) > 1 and name.starts_word("".join(terms)):
        return 2 * len(terms)                   # "passport scan" → passportscan.pdf
    scores = {term: _alias_score(name, term) for term in terms}
    if not any(scores.values()):
        return 0
    missing = [term for term, score in scores.items() if not score]
    if missing:
        folders = [_Name(part) for part in PurePath(path).parent.parts]
        if not all(any(_alias_score(folder, term) for folder in folders) for term in missing):
            return 0
    return sum(scores.values())


def _alias_score(name: "_Name", term: str) -> int:
    """name.score(term), also trying the other names the same thing goes by."""
    return max(name.score(alias) for alias in _ALIASES.get(term, (term,)))


def _exact_matches(text: str, paths: list[str]) -> list[str]:
    """Paths whose full file name, extension included, is written in the text."""
    if "." not in text:
        return []
    text = _fold(text).casefold()
    found: dict[str, list[str]] = {}
    for path in paths:
        name = _fold(PurePath(path).name).casefold()
        if name in text and re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text):
            found.setdefault(name, []).append(path)
    # "passport scan.pdf" also contains "scan.pdf"; the longest is the one meant.
    return sorted(found[max(found, key=len)]) if found else []


class FileFinder:
    """
    Answers "where is my X file?" from the file names in the manifest.

    Usage:
        response = FileFinder(manifest).find("where is my passport scan?")
        if response is None:
            ...   # not asking for a file, or no name matches: use retrieval
    """

    def __init__(self, manifest: Manifest):
        self.manifest = manifest

    def find(
        self, query: str, filters: RetrievalFilters | None = None
    ) -> SummarizerResponse | None:
        request = parse_file_request(query)
        if request is None:
            return None
        matches = self._search(request, filters or RetrievalFilters())
        log.info(f"FileFinder — {len(matches)} file name(s) match")
        return self._answer(request, matches) if matches else None

    def not_found_note(self, query: str, filters: RetrievalFilters | None = None) -> str:
        """Line to put above a content answer when a named file wasn't found."""
        request = parse_file_request(query)
        if request is None or not request.explicit:
            return ""
        scope = f" within the current filter ({filters.describe()})" if filters and filters.active else ""
        return (
            f"No file name matches “{' '.join(request.terms)}”{scope}, "
            "so I looked inside your files instead.\n\n"
        )

    def _search(self, request: FileRequest, filters: RetrievalFilters) -> list[str]:
        """Matching paths, best first."""
        # Includes files with no text: a name is the only way to find those.
        paths = self.manifest.all_indexed_paths()
        matches = _exact_matches(request.text, paths)
        if not matches:
            scored = [(path, _score(path, request.terms)) for path in paths]
            matches = [path for path, _ in sorted(
                (item for item in scored if item[1]),
                key=lambda item: (
                    PurePath(item[0]).suffix.lower() not in request.kinds,
                    -item[1],
                    len(PurePath(item[0]).name),
                    item[0],
                ),
            )]
        if filters.active:
            matches = [path for path in matches if passes_filters(path, filters)]
        return matches

    def _answer(self, request: FileRequest, matches: list[str]) -> SummarizerResponse:
        shown = matches[:MAX_RESULTS]
        count = f"**{len(matches)} file{'s' if len(matches) != 1 else ''}**"
        heading = f"I found {count} with a name matching “{' '.join(request.terms)}”"
        heading += "." if len(shown) == len(matches) else f". Here are the {len(shown)} closest."
        rows = [
            f"- {_code(PurePath(path).name)} in {_code(str(Path(path).parent))}"
            for path in shown
        ]
        opens = any(PurePath(path).suffix.lower() in OPENABLE for path in shown)
        hint = f"Click a name below to {'open it' if opens else 'see it in its folder'}."
        return SummarizerResponse(
            text="\n".join([heading, "", *rows, "", hint]),
            sources=[PurePath(path).name for path in shown],
            files=shown,
        )


def _code(text: str) -> str:
    """Inline code, so that markdown characters in a name are shown as they are."""
    return "`" + text.replace("`", "'") + "`"
