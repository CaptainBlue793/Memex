# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/graph.py
#  LangGraph state graph — wires QueryAgent, ReRanker, and Summarizer into a typed multi-agent query pipeline.
# Connects all AGENTS into 1 pipeline:
# [User Query] → QueryAgent → ReRanker → Summarizer → [Final Answer]
# ─────────────────────────────────────────

import time
from collections.abc import Hashable, Iterator
from typing import TypedDict, cast

from langgraph.graph import StateGraph, END

from agents.file_finder import FileFinder
from agents.overview import OverviewResponder
from agents.query_agent import QueryAgent, RetrievalFilters, RetrievedChunk
from agents.reranker import ReRanker
from agents.search import find_passages
from agents.summarizer import Summarizer, SummarizerResponse, files_from_chunks, sources_from_chunks
from agents.router import (
    QueryIntent,
    classify_intent,
    MetaResponder,
    ChitchatResponder,
)
from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger

log = get_logger(__name__)


# ── Shared state definition ────────────────

class MemexState(TypedDict):
    """
    Shared state object passed between all agents in the pipeline.

    Each agent reads from and writes to this dict. The pipeline is linear and
    every node writes a distinct key, so LangGraph's default last-write-wins
    merge is all we need — there are no concurrent updates to reconcile.
    """
    query: str                                   # user's original question
    intent: str                                     # content|files|meta|chitchat
    filters: RetrievalFilters                       # scope restrictions for retrieval
    chunks: list[RetrievedChunk]                    # from QueryAgent + ReRanker
    response: SummarizerResponse | None             # from Summarizer / meta / chitchat


# Referential words that suggest a query depends on earlier turns and should be
# rewritten into a standalone query before retrieval.
_FOLLOWUP_MARKERS = (
    " it", " its", " that", " this", " they", " them", " those", " these",
    " he ", " she ", " there", " above", " previous", " earlier", " former",
    " latter", " the second", " the first", " the other",
)


def _looks_like_followup(query: str) -> bool:
    """Cheap heuristic: skip query rewriting for clearly self-contained questions."""
    q = f" {query.lower()} "
    return len(query.split()) <= 6 or any(marker in q for marker in _FOLLOWUP_MARKERS)


# ── Agent node functions ───────────────────

def _route_node(state: MemexState) -> dict:
    """Node 0 — classify the query so we only run RAG when it's actually a
    content question. Greetings and index-meta questions are answered directly."""
    intent = classify_intent(state["query"])
    log.info(f"Graph — node: route → intent={intent.value}")
    return {"intent": intent.value}


def _meta_node(state: MemexState, meta: MetaResponder) -> dict:
    """Answer a question about the index itself (file counts, last run, types)."""
    log.info("Graph — node: meta")
    try:
        return {"response": meta.answer(state["query"], state.get("filters"))}
    except Exception as e:
        log.error(f"Meta node failed: {e}")
        return {"response": SummarizerResponse(
            text=f"I couldn't read the index stats: {e}", sources=[])}


def _overview_node(state: MemexState, overview: OverviewResponder) -> dict:
    """Answer "how many projects" / "what changed lately" from the whole index."""
    log.info("Graph — node: overview")
    filters = state.get("filters")
    if state.get("intent") == QueryIntent.PROJECTS.value:
        return {"response": overview.projects(filters)}
    return {"response": overview.recent(filters)}


def _chitchat_node(state: MemexState, chitchat: ChitchatResponder) -> dict:
    """Answer a greeting / capability / thanks message without touching retrieval."""
    log.info("Graph — node: chitchat")
    return {"response": chitchat.answer(state["query"])}


def _select_branch(state: MemexState) -> str:
    """Conditional-edge selector: map the classified intent to the next node."""
    intent = state.get("intent", QueryIntent.CONTENT.value)
    if intent == QueryIntent.META.value:
        return "meta"
    if intent == QueryIntent.CHITCHAT.value:
        return "chitchat"
    if intent in (QueryIntent.PROJECTS.value, QueryIntent.RECENT.value):
        return "overview"
    return "find_files"


def _find_files_node(state: MemexState, finder: FileFinder | None) -> dict:
    """Answer from file names if the question asks for a file and one matches."""
    log.info("Graph — node: find_files")
    try:
        response = finder.find(state["query"], state.get("filters")) if finder else None
    except Exception as e:
        # Only a shortcut: retrieval can still answer without it.
        log.error(f"Find-files node failed: {e}")
        response = None
    if response is None:
        return {"response": None}
    return {"response": response, "intent": QueryIntent.FILES.value}


def _search_node(
    state: MemexState, summarizer: Summarizer, query_agent: QueryAgent, reranker: ReRanker
) -> dict:
    """Node 1 — find the passages to answer from (see agents/search.py)."""
    log.info("Graph — node: search")
    try:
        questions = summarizer.split_question(state["query"])
        return {"chunks": find_passages(questions, query_agent, reranker, state.get("filters"))}
    except Exception as e:
        log.error(f"Search node failed: {e}")
        return {"chunks": []}


def _summarize_node(state: MemexState, summarizer: Summarizer) -> dict:
    """Node 2 — generate a grounded answer from those passages."""
    log.info("Graph — node: summarize")
    try:
        response = summarizer.answer(
            query=state["query"],
            chunks=state["chunks"],
        )
        return {"response": response}
    except Exception as e:
        log.error(f"Summarize node failed: {e}")
        return {
            "response": SummarizerResponse(
                text=f"An error occurred while generating the answer: {e}",
                sources=[],
            )
        }


# ── Graph builder ──────────────────────────

class MemexGraph:
    """
    The compiled LangGraph pipeline for Memex query answering.

    Instantiate once at startup (heavy — loads models).
    Call .run(query) for each user question.

    Pipeline:
        [START] → route → find_files → search → summarize → [END]

    Usage:
        graph = MemexGraph(embedder, vector_store)
        response = graph.run("what did I write about Python decorators?")
        print(response.text)
        print(response.sources)
    """

    def __init__(
        self,
        embedder: Embedder,
        vector_store: VectorStore,
        manifest: Manifest | None = None,
    ):
        # Initialise agents (models loaded here). The manifest gives QueryAgent
        # its BM25 keyword index for hybrid retrieval.
        self._query_agent = QueryAgent(embedder, vector_store, manifest)
        self._reranker = ReRanker()
        self._summarizer = Summarizer()

        # Non-RAG responders. MetaResponder needs the manifest to report index
        # stats; if it isn't supplied, meta questions fall back to the RAG path.
        self._meta_responder = (
            MetaResponder(manifest, vector_store) if manifest is not None else None
        )
        self._chitchat_responder = ChitchatResponder()
        # Finding files by name reads the manifest, so it's off without one.
        self._file_finder = FileFinder(manifest) if manifest is not None else None
        # So do the projects and recent-work answers; without one, those
        # questions fall back to retrieval like meta ones.
        self._overview = OverviewResponder(manifest) if manifest is not None else None

        # Populated by stream() so the UI can render sources after the tokens
        # and log the query for the Analytics page.
        self._last_chunks: list[RetrievedChunk] = []
        self._last_sources: list[str] = []
        self._last_files: list[str] = []
        self._last_intent: str = QueryIntent.CONTENT.value
        self._last_retrieval_s: float | None = None

        # Build graph
        self._graph = self._build_graph()
        log.info("MemexGraph compiled and ready")

    def _build_graph(self):
        """Construct and compile the LangGraph StateGraph.

        Shape:
            [START] → route ──┬─(content)→ find_files ─(no match)→ search → summarize → [END]
                              │                    └───(match)─────────────────→ [END]
                              ├─(meta)────→ meta ──────────────────────────────→ [END]
                              ├─(projects, recent)→ overview ──────────────────→ [END]
                              └─(chitchat)→ chitchat ──────────────────────────→ [END]
        """
        builder = StateGraph(MemexState)

        # Router (entry) + non-RAG responders
        builder.add_node("route", lambda state: _route_node(cast(MemexState, state)))

        # meta may be unavailable (no manifest); if so, treat meta intent as
        # content so the query still gets a (retrieval-based) answer.
        if self._meta_responder is not None:
            # Bind the narrowed (non-None) responder into a local so the closure
            # captures a concrete MetaResponder, not the Optional attribute.
            meta_responder = self._meta_responder
            builder.add_node(
                "meta",
                lambda state: _meta_node(cast(MemexState, state), meta_responder),
            )
        if self._overview is not None:
            overview = self._overview
            builder.add_node(
                "overview",
                lambda state: _overview_node(cast(MemexState, state), overview),
            )
        builder.add_node(
            "chitchat",
            lambda state: _chitchat_node(cast(MemexState, state), self._chitchat_responder),
        )

        builder.add_node(
            "find_files",
            lambda state: _find_files_node(cast(MemexState, state), self._file_finder),
        )

        # RAG pipeline nodes
        builder.add_node(
            "search",
            lambda state: _search_node(
                cast(MemexState, state), self._summarizer, self._query_agent, self._reranker
            ),
        )
        builder.add_node(
            "summarize",
            lambda state: _summarize_node(cast(MemexState, state), self._summarizer),
        )

        # Entry → router → conditional branch
        builder.set_entry_point("route")

        # dict[Hashable, str] (not the inferred dict[str, str]) so it matches the
        # invariant path_map type LangGraph's add_conditional_edges expects.
        branch_map: dict[Hashable, str] = {"find_files": "find_files", "chitchat": "chitchat"}
        branch_map["meta"] = "meta" if self._meta_responder is not None else "search"
        branch_map["overview"] = "overview" if self._overview is not None else "search"
        builder.add_conditional_edges("route", _select_branch, branch_map)

        # A matching file name is the whole answer; otherwise look inside files.
        builder.add_conditional_edges(
            "find_files",
            lambda state: END if state.get("response") else "search",
            {END: END, "search": "search"},
        )

        # RAG pipeline edges
        builder.add_edge("search", "summarize")
        builder.add_edge("summarize", END)

        # Non-RAG branches terminate immediately
        if self._meta_responder is not None:
            builder.add_edge("meta", END)
        if self._overview is not None:
            builder.add_edge("overview", END)
        builder.add_edge("chitchat", END)

        return builder.compile()

    def run(
        self,
        query: str,
        filters: RetrievalFilters | None = None,
    ) -> SummarizerResponse:
        """
        Run the full query pipeline for a user question.

        Args:
            query:   The user's natural-language question.
            filters: Optional scope restrictions (file type / folder / date).

        Returns:
            SummarizerResponse with .text, .sources, and .chunks.
        """
        if not query or not query.strip():
            response = SummarizerResponse(
                text="Please enter a question.",
                sources=[],
            )
            return response

        # Never the text: the log outlives a deleted chat.
        log.info(f"MemexGraph running query ({len(query)} chars)")

        initial_state: MemexState = {
            "query": query.strip(),
            "intent": QueryIntent.CONTENT.value,
            "filters": filters or RetrievalFilters(),
            "chunks": [],
            "response": None,
        }

        final_state = self._graph.invoke(initial_state)

        response = final_state.get("response")
        
        if response is None:
            response = SummarizerResponse(
                text="No response was generated.",
                sources=[],
            )

        log.info(
            f"MemexGraph complete — "
            f"sources={response.sources} "
            f"chars={len(response.text)}"
        )

        return response

    # ── Streaming + conversational query path ──

    @property
    def last_chunks(self) -> list[RetrievedChunk]:
        """Chunks used by the most recent stream() call (for source display)."""
        return self._last_chunks

    @property
    def last_sources(self) -> list[str]:
        """Deduplicated source file names from the most recent stream() call."""
        return self._last_sources

    @property
    def last_files(self) -> list[str]:
        """Paths of the files behind the most recent stream() call."""
        return self._last_files

    @property
    def last_intent(self) -> str:
        """How the most recent stream() was answered: content | files | meta | chitchat."""
        return self._last_intent

    @property
    def last_retrieval_s(self) -> float | None:
        """Seconds the last stream() spent retrieving + re-ranking (None if it didn't)."""
        return self._last_retrieval_s

    def stream(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        filters: RetrievalFilters | None = None,
    ) -> Iterator[str]:
        """
        Answer a query, yielding tokens as they are generated.

        Routes exactly like run() (meta / projects / recent / chitchat /
        content), but for content queries it uses `history` for follow-up
        rewriting + conversational answers, and streams the answer token-by-token.
        After the generator is exhausted, `last_chunks` / `last_sources` hold the
        sources to display.

        `filters` narrows what's looked at to a subset of the index (file type,
        folder, modified date): the passages retrieved, the files found by name,
        a count of one file type, and the projects and recent-work answers.

        Meta, overview and chitchat replies are built in one go, so they're
        yielded whole.
        """
        history = history or []
        self._last_chunks = []
        self._last_sources = []
        self._last_files = []
        self._last_retrieval_s = None

        query = query.strip()
        if not query:
            yield "Please enter a question."
            return

        intent = classify_intent(query)
        self._last_intent = intent.value
        log.info(f"MemexGraph.stream — intent={intent.value}")

        if intent == QueryIntent.META and self._meta_responder is not None:
            response = self._meta_responder.answer(query, filters)
            self._last_chunks, self._last_sources = response.chunks, response.sources
            yield response.text
            return

        if intent in (QueryIntent.PROJECTS, QueryIntent.RECENT) and self._overview is not None:
            answer = (self._overview.projects if intent == QueryIntent.PROJECTS
                      else self._overview.recent)
            response = answer(filters)
            self._last_sources, self._last_files = response.sources, response.files
            yield response.text
            return

        if intent == QueryIntent.CHITCHAT:
            response = self._chitchat_responder.answer(query)
            yield response.text
            return

        # A question that names a file is answered with where that file is.
        if self._file_finder is not None:
            try:
                found = self._file_finder.find(query, filters)
                note = "" if found else self._file_finder.not_found_note(query, filters)
            except Exception as e:
                # Only a shortcut: retrieval can still answer without it.
                log.error(f"stream file search failed: {e}")
                found, note = None, ""
            if found is not None:
                self._last_intent = QueryIntent.FILES.value
                self._last_sources, self._last_files = found.sources, found.files
                yield found.text
                return
            if note:
                yield note

        # CONTENT — rewrite follow-ups, retrieve, rerank, then stream the answer.
        search_query = query
        if history and _looks_like_followup(query):
            search_query = self._summarizer.rewrite_query(query, history)
            if search_query != query:
                log.info(f"Rewrote follow-up ({len(query)} → {len(search_query)} chars)")

        # One that asks about several things is searched for part by part.
        questions = self._summarizer.split_question(search_query)

        started = time.perf_counter()
        try:
            used = find_passages(questions, self._query_agent, self._reranker, filters)
        except Exception as e:
            log.error(f"stream retrieval failed: {e}")
            yield f"An error occurred while searching your files: {e}"
            return
        self._last_retrieval_s = time.perf_counter() - started

        self._last_chunks = used
        self._last_sources = sources_from_chunks(used)
        self._last_files = files_from_chunks(used)

        if not used:
            # Say so explicitly when a filter caused the miss — otherwise it looks
            # like the content isn't indexed at all.
            if filters is not None and filters.active:
                yield (
                    "No matching content within the current filter "
                    f"({filters.describe()}). Try widening it in the sidebar."
                )
            else:
                yield "I couldn't find any relevant content in your files to answer that question."
            return

        # Answer with the ORIGINAL query (natural phrasing) + history for context.
        yield from self._summarizer.answer_stream(query, used, history)