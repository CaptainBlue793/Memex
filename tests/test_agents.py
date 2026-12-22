# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_agents.py
#  End-to-end tests for the agent pipeline.
#  Uses mocks for the LLM (Ollama) and real
#  local models for embedding and re-ranking.
# ─────────────────────────────────────────

import pytest
from loguru import logger
from pathlib import Path, PurePath
from unittest.mock import MagicMock, patch

from agents.query_agent import (
    QueryAgent,
    RetrievalFilters,
    RetrievedChunk,
    _FILTER_POOL_FACTOR,
    _apply_post_filters,
)
from agents.file_finder import FileFinder, parse_file_request
from agents.reranker import ReRanker
from agents.summarizer import Summarizer, SummarizerResponse
from agents.graph import MemexGraph
from agents.overview import OverviewResponder
from agents.router import (
    QueryIntent,
    classify_intent,
    parse_file_type,
    MetaResponder,
    ChitchatResponder,
)
from ingestion.chunker import Chunk
from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from ui.components import linkify_citations

import math
import os
import random
import time

DIM = 384


def _random_vector() -> list[float]:
    vec = [random.gauss(0, 1) for _ in range(DIM)]
    mag = math.sqrt(sum(v ** 2 for v in vec))
    return [v / mag for v in vec]


def _make_chunk(text: str, idx: int = 0, fname: str = "test.md") -> RetrievedChunk:
    return RetrievedChunk(
        id=f"id-{idx}",
        text=text,
        file_path=f"/docs/{fname}",
        file_name=fname,
        extension=".md",
        chunk_index=idx,
        char_count=len(text),
        distance=0.1 + idx * 0.05,
    )


# ── QueryAgent ─────────────────────────────

class TestQueryAgent:

    @pytest.fixture
    def mock_embedder(self):
        emb = MagicMock(spec=Embedder)
        emb.embed_query.return_value = _random_vector()
        return emb

    @pytest.fixture
    def mock_vector_store(self):
        vs = MagicMock(spec=VectorStore)
        vs.query.return_value = [
            {
                "id": "id-1",
                "document": "LangGraph is great for multi-agent systems.",
                "metadata": {
                    "file_path": "/docs/notes.md",
                    "file_name": "notes.md",
                    "extension": ".md",
                    "chunk_index": 0,
                    "char_count": 43,
                },
                "distance": 0.12,
            }
        ]
        return vs

    def test_retrieve_returns_list(self, mock_embedder, mock_vector_store):
        agent = QueryAgent(mock_embedder, mock_vector_store)
        result = agent.retrieve("what is LangGraph?")
        assert isinstance(result, list)

    def test_retrieve_returns_retrieved_chunks(self, mock_embedder, mock_vector_store):
        agent = QueryAgent(mock_embedder, mock_vector_store)
        result = agent.retrieve("what is LangGraph?")
        assert all(isinstance(c, RetrievedChunk) for c in result)

    def test_retrieve_calls_embed_query(self, mock_embedder, mock_vector_store):
        agent = QueryAgent(mock_embedder, mock_vector_store)
        agent.retrieve("test query")
        mock_embedder.embed_query.assert_called_once_with("test query")

    def test_retrieve_empty_query_returns_empty(self, mock_embedder, mock_vector_store):
        agent = QueryAgent(mock_embedder, mock_vector_store)
        result = agent.retrieve("")
        assert result == []

    def test_retrieve_chunk_fields(self, mock_embedder, mock_vector_store):
        agent = QueryAgent(mock_embedder, mock_vector_store)
        result = agent.retrieve("LangGraph")
        chunk = result[0]
        assert chunk.id == "id-1"
        assert chunk.file_name == "notes.md"
        assert chunk.distance == 0.12
        assert "LangGraph" in chunk.text


# ── ReRanker ───────────────────────────────

class TestReRanker:

    @pytest.fixture(scope="class")
    def reranker(self):
        return ReRanker()

    @pytest.fixture
    def sample_chunks(self):
        return [
            _make_chunk("Memex indexes all your local files using embeddings.", 0),
            _make_chunk("The weather in Paris is usually mild in spring.", 1),
            _make_chunk("ChromaDB is a vector database for semantic search.", 2),
            _make_chunk("Python decorators wrap functions with extra behaviour.", 3),
            _make_chunk("LangGraph builds agent pipelines with typed state.", 4),
        ]

    def test_rerank_returns_list(self, reranker, sample_chunks):
        result = reranker.rerank("how does Memex index files?", sample_chunks)
        assert isinstance(result, list)

    def test_rerank_returns_top_n(self, reranker, sample_chunks):
        result = reranker.rerank("how does Memex index files?", sample_chunks, top_n=3)
        assert len(result) == 3

    def test_rerank_empty_chunks_returns_empty(self, reranker):
        result = reranker.rerank("query", [])
        assert result == []

    def test_rerank_returns_retrieved_chunks(self, reranker, sample_chunks):
        result = reranker.rerank("vector search", sample_chunks)
        assert all(isinstance(c, RetrievedChunk) for c in result)

    def test_rerank_surfaces_relevant_chunk(self, reranker, sample_chunks):
        """The most relevant chunk should rank higher than the weather chunk."""
        result = reranker.rerank("Memex file indexing embeddings", sample_chunks, top_n=2)
        top_texts = [c.text for c in result]
        # The weather chunk should NOT be in the top 2 for this query
        assert not any("Paris" in t or "weather" in t for t in top_texts)


# ── Summarizer ─────────────────────────────

class TestSummarizer:

    @pytest.fixture
    def sample_chunks(self):
        return [
            _make_chunk("Memex uses ChromaDB to store vector embeddings.", 0, "architecture.md"),
            _make_chunk("LangGraph orchestrates the agent pipeline.", 1, "architecture.md"),
        ]

    def _ollama_summarizer(self, reply: str | None = None) -> Summarizer:
        """A Summarizer wired to the Ollama backend with a mocked LLM."""
        s = Summarizer.__new__(Summarizer)
        s.provider = "ollama"
        s.system_prompt = "You are Memex."
        s._llm = MagicMock()
        if reply is not None:
            s._llm.invoke.return_value = reply
        return s

    def test_summarizer_returns_response(self, sample_chunks):
        summarizer = self._ollama_summarizer("Memex uses ChromaDB and LangGraph.")
        response = summarizer.answer("how does Memex work?", sample_chunks)
        assert isinstance(response, SummarizerResponse)
        assert isinstance(response.text, str)
        assert len(response.text) > 0

    def test_summarizer_empty_chunks_returns_fallback(self):
        summarizer = self._ollama_summarizer()
        response = summarizer.answer("any question", [])
        assert "couldn't find" in response.text.lower() or len(response.text) > 0
        assert response.sources == []

    def test_summarizer_response_has_sources(self, sample_chunks):
        summarizer = self._ollama_summarizer("Answer from Memex.")
        response = summarizer.answer("how does Memex work?", sample_chunks)
        assert "architecture.md" in response.sources

    def test_summarizer_stream_yields_tokens(self, sample_chunks):
        summarizer = self._ollama_summarizer()
        summarizer._llm.stream.return_value = iter(["Memex ", "uses ", "ChromaDB."])
        tokens = list(summarizer.answer_stream("how does Memex work?", sample_chunks))
        assert "".join(tokens) == "Memex uses ChromaDB."

    def test_summarizer_stream_empty_chunks_fallback(self):
        summarizer = self._ollama_summarizer()
        tokens = list(summarizer.answer_stream("q", []))
        assert "couldn't find" in "".join(tokens).lower()

    def test_rewrite_query_no_history_unchanged(self):
        summarizer = self._ollama_summarizer()
        assert summarizer.rewrite_query("what is X?", None) == "what is X?"

    def test_rewrite_query_with_history(self):
        summarizer = self._ollama_summarizer()
        summarizer._llm.invoke.return_value = '"What does the CycleGAN project do?"'
        history = [
            {"role": "user", "content": "Tell me about CycleGAN"},
            {"role": "assistant", "content": "It's an image translation model."},
        ]
        out = summarizer.rewrite_query("what does it do?", history)
        assert out == "What does the CycleGAN project do?"   # quotes stripped
        summarizer._llm.invoke.assert_called_once()

    def test_passages_carry_only_the_number_to_cite(self):
        """With the chunk number beside it, the model cited [18] of 12 passages."""
        summarizer = self._ollama_summarizer("ok")
        summarizer.answer("q", [_make_chunk("text", 18, "a.md")])
        prompt = summarizer._llm.invoke.call_args.args[0]
        assert "[1] Source: a.md\n" in prompt and "18" not in prompt

    def test_answer_passes_history_to_prompt(self, sample_chunks):
        summarizer = self._ollama_summarizer("ok")
        history = [{"role": "user", "content": "earlier question"}]
        summarizer.answer("follow up", sample_chunks, history=history)
        prompt = summarizer._llm.invoke.call_args.args[0]
        assert "CONVERSATION SO FAR" in prompt and "earlier question" in prompt

    def test_summarizer_claude_backend(self, sample_chunks):
        """The Claude backend calls the Anthropic client and returns its text."""
        block = MagicMock()
        block.type = "text"
        block.text = "Memex uses ChromaDB (source: architecture.md)."
        message = MagicMock()
        message.content = [block]

        summarizer = Summarizer.__new__(Summarizer)
        summarizer.provider = "claude"
        summarizer.system_prompt = "You are Memex."
        summarizer._model = "claude-opus-4-8"
        summarizer._max_tokens = 2048
        summarizer._client = MagicMock()
        summarizer._client.messages.create.return_value = message

        response = summarizer.answer("how does Memex work?", sample_chunks)

        assert response.text == "Memex uses ChromaDB (source: architecture.md)."
        assert "architecture.md" in response.sources
        # The configured model + a system prompt were passed to the API call
        kwargs = summarizer._client.messages.create.call_args.kwargs
        assert kwargs["model"] == "claude-opus-4-8"
        assert "context" in kwargs["messages"][0]["content"].lower()


# ── Full pipeline (MemexGraph) ─────────────

class TestMemexGraph:

    @pytest.fixture
    def graph(self, tmp_path):
        """
        Build a MemexGraph with a real embedder + temp VectorStore,
        but mock the LLM to avoid needing Ollama during tests.
        """
        embedder = Embedder()
        vector_store = VectorStore(chroma_dir=tmp_path / "chroma")

        # Seed with one document
        vector_store.upsert(
            ids=["seed-1"],
            embeddings=[embedder.embed_query("Memex indexes local files with ChromaDB")],
            documents=["Memex indexes local files with ChromaDB and sentence-transformers."],
            metadatas=[{
                "file_path": "/docs/memex.md",
                "file_name": "memex.md",
                "extension": ".md",
                "chunk_index": 0,
                "char_count": 60,
            }],
        )

        # Real (lightweight) manifest so the meta branch has stats to report.
        manifest = Manifest(db_path=tmp_path / "manifest.db")
        manifest.init()
        manifest.upsert_file("/docs/memex.md", "h", 60, ".md", 1)
        manifest.upsert_file("/photos/passport_scan.jpg", "h", 60, ".jpg", 0)
        manifest.upsert_file(str(Path("/code/app/pyproject.toml")), "h", 1, ".toml", 1)

        graph = MemexGraph.__new__(MemexGraph)
        graph._query_agent = QueryAgent(embedder, vector_store, manifest)
        graph._reranker = ReRanker()

        # Mock summarizer — the graph calls .answer() (run) and .answer_stream()
        # / .rewrite_query() (stream). Fresh iterator per call via side_effect.
        mock_summarizer = MagicMock(spec=Summarizer)
        mock_summarizer.answer.return_value = SummarizerResponse(
            text="Memex uses ChromaDB to store embeddings.",
            sources=["memex.md"],
            chunks=[],
        )
        mock_summarizer.answer_stream.side_effect = lambda *a, **k: iter(
            ["Memex ", "uses ", "ChromaDB."]
        )
        mock_summarizer.rewrite_query.side_effect = lambda q, h: q
        mock_summarizer.split_question.side_effect = lambda q: [q]
        graph._summarizer = mock_summarizer
        graph._meta_responder = MetaResponder(manifest, vector_store)
        graph._chitchat_responder = ChitchatResponder()
        graph._file_finder = FileFinder(manifest)
        graph._overview = OverviewResponder(manifest, ["/"], has_git=lambda d: False)
        graph._graph = graph._build_graph()

        return graph

    def test_graph_run_returns_response(self, graph):
        response = graph.run("how does Memex store embeddings?")
        assert isinstance(response, SummarizerResponse)

    def test_graph_response_has_text(self, graph):
        response = graph.run("what is ChromaDB used for?")
        assert isinstance(response.text, str)
        assert len(response.text) > 0

    def test_graph_response_has_sources(self, graph):
        response = graph.run("how does Memex work?")
        assert isinstance(response.sources, list)

    def test_graph_empty_query_returns_gracefully(self, graph):
        response = graph.run("")
        assert isinstance(response, SummarizerResponse)
        assert len(response.text) > 0

    def test_graph_meta_query_uses_manifest(self, graph):
        # A meta question is answered from the manifest, bypassing retrieval.
        response = graph.run("how many files did you index?")
        assert isinstance(response, SummarizerResponse)
        assert "file" in response.text.lower()

    # ── Streaming path ─────────────────────

    def test_graph_stream_content(self, graph):
        tokens = list(graph.stream("what is ChromaDB used for?"))
        assert "".join(tokens) == "Memex uses ChromaDB."   # streamed tokens joined
        assert graph.last_chunks                            # retrieval ran
        assert isinstance(graph.last_sources, list)

    def test_graph_stream_meta(self, graph):
        tokens = list(graph.stream("how many files did you index?"))
        assert "file" in "".join(tokens).lower()
        assert graph.last_sources == []                     # meta has no sources

    def test_graph_stream_chitchat(self, graph):
        tokens = list(graph.stream("hi"))
        assert len("".join(tokens)) > 0
        assert graph.last_chunks == []                      # chitchat skips retrieval

    def test_graph_stream_empty_query(self, graph):
        tokens = list(graph.stream("   "))
        assert "".join(tokens).strip()                      # graceful message

    def test_graph_stream_rewrites_followup(self, graph):
        history = [
            {"role": "user", "content": "Tell me about ChromaDB"},
            {"role": "assistant", "content": "It's a vector database."},
        ]
        list(graph.stream("what is it used for?", history))
        # "what is it used for?" is a follow-up → rewrite_query was invoked
        graph._summarizer.rewrite_query.assert_called_once()

    @pytest.mark.parametrize("ask", [
        lambda graph, q: "".join(graph.stream(q)), lambda graph, q: graph.run(q),
    ])
    def test_every_part_of_a_question_is_searched_for(self, graph, ask):
        graph._summarizer.split_question.side_effect = lambda q: ["part one", "part two", q]
        graph._query_agent = MagicMock(wraps=graph._query_agent)
        ask(graph, "one and two?")
        asked = [call.args[0] for call in graph._query_agent.retrieve.call_args_list]
        assert asked == ["part one", "part two", "one and two?"]
        used = (graph._summarizer.answer_stream.call_args or graph._summarizer.answer.call_args)
        assert "one and two?" in (*used.args, *used.kwargs.values())    # answers the real question

    def test_graph_stream_finds_a_file_by_name(self, graph):
        text = "".join(graph.stream("where is my passport scan?"))
        assert "passport_scan.jpg" in text
        assert graph.last_files == ["/photos/passport_scan.jpg"]
        assert graph.last_intent == "files"
        graph._summarizer.answer_stream.assert_not_called()

    def test_graph_stream_falls_back_to_content_when_no_name_matches(self, graph):
        text = "".join(graph.stream("where is my chromadb file?"))
        assert "No file name matches" in text
        assert text.endswith("Memex uses ChromaDB.")
        assert graph.last_files == ["/docs/memex.md"]
        assert graph.last_intent == "content"

    def test_graph_stream_forgets_files_from_the_last_question(self, graph):
        "".join(graph.stream("where is my passport scan?"))
        "".join(graph.stream("hi"))
        assert graph.last_files == []

    def test_graph_run_finds_a_file_by_name(self, graph):
        response = graph.run("where is my passport scan?")
        assert response.files == ["/photos/passport_scan.jpg"]
        graph._summarizer.answer.assert_not_called()

    def test_questions_are_never_written_to_the_log(self, graph):
        """The log file outlives a deleted chat, so it mustn't hold its text."""
        graph._summarizer.rewrite_query.side_effect = lambda q, h: "zebra rewritten"
        lines = []
        sink = logger.add(lines.append, level="DEBUG")
        try:
            graph.run("what is a zebra?")
            "".join(graph.stream("and its zebra?", [{"role": "user", "content": "zebra"}]))
            "".join(graph.stream("where is my zebra file?"))
        finally:
            logger.remove(sink)
        assert lines
        assert not [line for line in lines if "zebra" in line]

    def test_graph_stream_projects(self, graph):
        text = "".join(graph.stream("How many projects do I have?"))
        assert "**1 project**" in text
        assert graph.last_intent == "projects" and graph.last_files == [str(Path("/code/app"))]
        graph._summarizer.answer_stream.assert_not_called()

    def test_graph_stream_recent(self, graph):
        "".join(graph.stream("what have I been working on lately?"))
        assert graph.last_intent == "recent"
        graph._summarizer.answer_stream.assert_not_called()

    def test_graph_run_projects(self, graph):
        assert "project" in graph.run("list my projects").text
        graph._summarizer.answer.assert_not_called()

    def test_graph_stream_counts_a_type(self, graph):
        assert "**1** image" in "".join(graph.stream("how many images do I have?"))

    def test_graph_chitchat_query(self, graph):
        response = graph.run("hi")
        assert isinstance(response, SummarizerResponse)
        assert response.sources == []
        assert len(response.text) > 0


# ── Router / intent classification ─────────

class TestRouter:

    @pytest.mark.parametrize("q", [
        "what did I write about Python decorators?",
        "summarize my notes on CycleGAN",
        "how do I run FrameSmith",
        "what files mention transformers",     # names a topic → content, not meta
    ])
    def test_content_intent(self, q):
        assert classify_intent(q) == QueryIntent.CONTENT

    @pytest.mark.parametrize("q", [
        # Opens with a polite word, but asks something.
        "great expectations summary",
        "cool projects I made",
        "nice way to explain attention?",
        "perfect square code in my notes",
        "Thanks! What does the second one cost?",
        "great, what about its licence?",
        # Opens with a greeting.
        "Hi, what does my contract say about notice?",
        "hello world example in my python notes",
        "what's up with the CycleGAN loss?",
        "how are you supposed to install FrameSmith?",
        # Contains a "how do you work" / "help" / "examples" phrase.
        "help me find my tax document",
        "give me examples of decorators from my notes",
        "how do I use this decorator?",
        "how does this work with multiple GPUs?",
        # Mentions files or the index, but is about what's inside them.
        "which files import torch?",
        "which spreadsheet has the venue price?",
        "what presentations did I give in Lisbon?",
        "how many documents do I need for the visa?",
        "what extensions does VS Code need?",
        "show me the files where I wrote about Raft",
        "what was the last index in the loop?",
    ])
    def test_real_question_is_never_answered_with_a_canned_reply(self, q):
        assert classify_intent(q) == QueryIntent.CONTENT

    def test_message_with_only_symbols_is_not_small_talk(self):
        assert classify_intent("???") == QueryIntent.CONTENT

    @pytest.mark.parametrize("q", [
        "how many files did you index?",
        "how many documents do you have",
        "what files do you know about?",
        "what file types have you indexed",
        "when did you last index",
        "index status",
        "how many files",
        "list my pdf files",
        "show me all your files please",
        "Hi, how many files do you have?",
        "can you tell me how many .md files I have?",
        "which folders are indexed?",
        "what have you indexed so far?",
        "what's indexed?",
        "what's the index status?",
        "when was the last index?",
        "how big is your index",
        "are you up to date?",
        "how many excel files do you have?",
        "how many spreadsheets do I have?",
        "list my presentations",
        "which notebooks have you indexed?",
    ])
    def test_meta_intent(self, q):
        assert classify_intent(q) == QueryIntent.META

    @pytest.mark.parametrize("q", [
        "hi",
        "hello there",
        "what can you do?",
        "who are you",
        "how does memex work",
        "thanks",
        "Thank you so much!",
        "great, thanks",
        "ok cool",
        "nice work",
        "that's perfect, thanks!",
        "good morning Memex",
        "hi, how are you today?",
        "what’s up?",
        "help",
        "help me",
        "what is memex?",
        "hey, what can you do?",
        "give me some examples",
        "what should I ask you?",
    ])
    def test_chitchat_intent(self, q):
        assert classify_intent(q) == QueryIntent.CHITCHAT

    @pytest.mark.parametrize("q", [
        "How many projects do I have?", "HOW MANY PROJECTS DO I HAVE", "how many projects are there",
        "what projects do I have", "which projects do I have?", "list my projects",
        "show me my projects", "which projects are on this computer?",
        "what projects are on my machine", "which projects live on this machine?",
    ])
    def test_projects_intent(self, q):
        assert classify_intent(q) == QueryIntent.PROJECTS

    @pytest.mark.parametrize("q", [
        "What have I been working on lately?", "what have i been working on",
        "what did I work on recently?", "what am I working on?", "show me my recent files",
        "show my latest files", "what files did I change recently?", "recent files",
    ])
    def test_recent_intent(self, q):
        assert classify_intent(q) == QueryIntent.RECENT

    @pytest.mark.parametrize("q", [
        "How many PDFs do I have?", "how many photos do I have", "how many pictures do I have",
        "how many images have you indexed?", "how many python files do I have?",
        "how many word documents do I have?", "how many .csv files are there?",
    ])
    def test_counting_a_type_is_meta(self, q):
        assert classify_intent(q) == QueryIntent.META

    @pytest.mark.parametrize("q", [
        "what have I been working on in the thesis repo?", "what did I work on for the client?",
        "how many projects does the EU fund?", "which projects use pytorch?", "list my project ideas",
        "how many images do I need for training?", "how many PDFs did the client send?",
    ])
    def test_look_alikes_stay_content(self, q):
        assert classify_intent(q) == QueryIntent.CONTENT

    @pytest.mark.parametrize("q, plural, exts", [
        ("How many PDFs do I have?", "PDF files", {".pdf"}),
        ("how many word documents do I have?", "Word documents", {".docx"}),
        ("how many spreadsheets do I have?", "spreadsheets", {".xlsx", ".xlsm", ".csv"}),
        ("how many .csv files are there?", "`.csv` files", {".csv"}),
        ("how many python files do I have?", "Python files", {".py"}),
    ])
    def test_file_type_asked_for(self, q, plural, exts):
        t = parse_file_type(q)
        assert t.plural == plural and t.extensions == exts

    def test_photos_are_images(self):
        assert ".jpg" in parse_file_type("how many photos do I have").extensions

    def test_no_file_type_for_all_files(self):
        assert parse_file_type("how many files do you have?") is None

    def test_every_tile_reaches_its_answer(self):
        from ui.components import STARTER_QUESTIONS
        intents = [classify_intent(q) for _, q in STARTER_QUESTIONS]
        assert intents == [QueryIntent.PROJECTS, QueryIntent.RECENT, QueryIntent.META,
                           QueryIntent.META, QueryIntent.CONTENT, QueryIntent.CHITCHAT]
        assert parse_file_request(STARTER_QUESTIONS[4][1]).explicit

    def test_meta_responder_reports_counts(self, tmp_path):
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        m.upsert_file("/a/notes.md", "h1", 10, ".md", 1)
        m.upsert_file("/a/main.py", "h2", 20, ".py", 2)
        vs = MagicMock(spec=VectorStore)
        resp = MetaResponder(m, vs).answer("how many files did you index?")
        assert "2" in resp.text
        assert resp.sources == []

    @staticmethod
    def _meta(tmp_path, files):
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        for path, chunks in files:
            m.upsert_file(str(Path(path)), "h", 1, Path(path).suffix, chunks)
        return MetaResponder(m, MagicMock(spec=VectorStore))

    def test_counts_the_type_asked_for(self, tmp_path):
        r = self._meta(tmp_path, [("/d/a.pdf", 1), ("/d/b.pdf", 2), ("/d/c.md", 1)]).answer(
            "How many PDFs do I have?")
        assert r.text == "You have **2** PDF files. All of them are in `d`."

    def test_photos_without_text_are_counted(self, tmp_path):
        r = self._meta(tmp_path, [("/p/a.jpg", 0), ("/p/b.png", 0)]).answer(
            "how many photos do I have")
        assert "**2** images" in r.text

    def test_most_common_folders_are_named(self, tmp_path):
        files = [(f"/x/{i}.pdf", 1) for i in range(3)] + [(f"/y/{i}.pdf", 1) for i in range(2)] \
              + [("/z/0.pdf", 1), ("/w/0.pdf", 1)]
        r = self._meta(tmp_path, files).answer("how many pdfs do I have?")
        assert "Most are in `x` (3), `y` (2)" in r.text

    def test_none_of_that_type(self, tmp_path):
        r = self._meta(tmp_path, [("/d/a.md", 1)]).answer("how many PDFs do I have?")
        assert r.text == "You have no PDF files in the index."

    def test_type_count_respects_filters(self, tmp_path):
        r = self._meta(tmp_path, [("/d/a.pdf", 1), ("/e/b.pdf", 1)]).answer(
            "how many PDFs do I have?", RetrievalFilters(folders=(str(Path("/d")),)))
        assert "**1** PDF file" in r.text and "Only files in the current filter" in r.text

    @pytest.mark.parametrize("q", ["What changed?", "What did I change?", "What did I do?",
                                   "What did I edit?"])
    def test_short_follow_ups_stay_content(self, q):
        assert classify_intent(q) == QueryIntent.CONTENT

    @pytest.mark.parametrize("q", ["what changed lately?", "what did I do this week?",
                                   "what did I do yesterday", "what did I edit recently?"])
    def test_a_time_word_makes_them_recent(self, q):
        assert classify_intent(q) == QueryIntent.RECENT

    @pytest.mark.parametrize("q", ["what are my projects?", "list projects", "show projects",
                                   "how many projects do I have on this computer?",
                                   "do I have any projects?"])
    def test_more_projects_phrasings(self, q):
        assert classify_intent(q) == QueryIntent.PROJECTS

    @pytest.mark.parametrize("q", ["what have I worked on lately", "what was I working on",
                                   "what files have I changed recently", "what files changed recently",
                                   "what are my recent files", "what have I been working on this month"])
    def test_more_recent_phrasings(self, q):
        assert classify_intent(q) == QueryIntent.RECENT

    @pytest.mark.parametrize("q, plural, exts", [
        ("how many .png files do I have", "`.png` files", {".png"}),
        ("how many png files do I have", "`.png` files", {".png"}),
        ("how many jpgs do I have", "`.jpg` files", {".jpg"}),
        ("how many json files are there", "`.json` files", {".json"}),
        ("how many slides do I have", "presentations", {".pptx"}),
    ])
    def test_extensions_and_slides_are_counted(self, q, plural, exts):
        assert classify_intent(q) == QueryIntent.META
        t = parse_file_type(q)
        assert t.plural == plural and t.extensions == exts

    def test_file_types_include_files_without_text(self, tmp_path):
        r = self._meta(tmp_path, [("/d/a.md", 1), ("/d/b.md", 1), ("/p/x.jpg", 0),
                                  ("/p/y.jpg", 0), ("/p/z.jpg", 0)]).answer(
            "What kinds of files do I have?")
        assert "**5 files**" in r.text and ".jpg (3)" in r.text and ".md (2)" in r.text

    def test_file_types_say_how_many_more(self, tmp_path):
        r = self._meta(tmp_path, [(f"/d/f{i}.x{i}", 1) for i in range(12)]).answer(
            "What kinds of files do I have?")
        assert "and 2 more types" in r.text

    def test_meta_responder_empty_index(self, tmp_path):
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        vs = MagicMock(spec=VectorStore)
        resp = MetaResponder(m, vs).answer("how many files?")
        assert "haven't indexed" in resp.text.lower()

    def test_replies_name_no_ones_projects(self):
        for reply in (ChitchatResponder._CAPABILITY_REPLY, ChitchatResponder._GREETING_REPLY,
                      ChitchatResponder._THANKS_REPLY):
            assert "FrameSmith" not in reply and "ArxivLens" not in reply

    def test_help_reply_has_no_angle_brackets(self):
        """Markdown reads "<a topic>" as an HTML tag and drops it from the answer."""
        assert "<" not in ChitchatResponder._CAPABILITY_REPLY

    def test_chitchat_responder_capability(self):
        resp = ChitchatResponder().answer("what can you do?")
        assert "Memex" in resp.text
        assert len(resp.text) > 0

    @pytest.mark.parametrize("q, expected", [
        ("thanks!", ChitchatResponder._THANKS_REPLY),
        ("great, thanks", ChitchatResponder._THANKS_REPLY),
        ("hi there", ChitchatResponder._GREETING_REPLY),
        ("help", ChitchatResponder._CAPABILITY_REPLY),
        ("hey, what can you do?", ChitchatResponder._CAPABILITY_REPLY),
        ("cool, what can you do?", ChitchatResponder._CAPABILITY_REPLY),
    ])
    def test_chitchat_reply_fits_the_message(self, q, expected):
        assert ChitchatResponder().answer(q).text == expected


# ── Hybrid retrieval (dense + BM25 + RRF) ──

class TestHybridRetrieval:

    def _manifest_with_chunks(self, tmp_path) -> Manifest:
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        fid = m.upsert_file("/docs/api.md", "h", 100, ".md", 2)
        m.upsert_chunks(
            file_id=fid,
            chroma_ids=["c1", "c2"],
            char_counts=[60, 40],
            texts=[
                "The CycleGAN model uses cycle-consistency loss for image translation.",
                "Bananas are a good source of potassium.",
            ],
        )
        return m

    def test_keyword_search_finds_term(self, tmp_path):
        m = self._manifest_with_chunks(tmp_path)
        ids = [cid for cid, _ in m.keyword_search("cycle-consistency loss", top_k=5)]
        assert "c1" in ids
        assert "c2" not in ids           # unrelated chunk not matched

    def test_keyword_search_empty_on_no_match(self, tmp_path):
        m = self._manifest_with_chunks(tmp_path)
        assert m.keyword_search("xyzzy nonexistentterm", top_k=5) == []

    def test_keyword_search_survives_reindex(self, tmp_path):
        m = self._manifest_with_chunks(tmp_path)
        # Re-index the same file with new content — old FTS rows must be replaced.
        fid = m.upsert_file("/docs/api.md", "h2", 100, ".md", 1)
        m.upsert_chunks(
            file_id=fid, chroma_ids=["c3"], char_counts=[30],
            texts=["Completely new content about quantum computing."],
        )
        assert m.keyword_search("cycle-consistency", 5) == []          # old gone
        assert [c for c, _ in m.keyword_search("quantum computing", 5)] == ["c3"]

    def test_keyword_search_cleared_on_delete(self, tmp_path):
        m = self._manifest_with_chunks(tmp_path)
        m.delete_file("/docs/api.md")
        assert m.keyword_search("cyclegan", 5) == []

    def test_rrf_fuses_ranks(self):
        # "b" is high in both lists → tops the fused ranking; union is preserved.
        fused = QueryAgent._rrf(["a", "b", "c"], ["b", "d"], k=60, limit=10)
        assert fused[0] == "b"
        assert set(fused) == {"a", "b", "c", "d"}

    def test_hybrid_retrieve_fuses_and_hydrates(self, tmp_path):
        m = self._manifest_with_chunks(tmp_path)

        emb = MagicMock(spec=Embedder)
        emb.embed_query.return_value = _random_vector()

        vs = MagicMock(spec=VectorStore)
        vs.top_k = 10
        vs.query.return_value = [
            {"id": "d1", "document": "dense only", "metadata": {"file_name": "d.md"}, "distance": 0.1},
            {"id": "c1", "document": "cyclegan doc", "metadata": {"file_name": "api.md"}, "distance": 0.2},
        ]
        # c2 is found only by keyword search → must be hydrated from the store
        vs.get_by_ids.return_value = {
            "c2": {"document": "banana doc", "metadata": {"file_name": "api.md"}}
        }

        agent = QueryAgent(emb, vs, m)
        assert agent.hybrid is True

        chunks = agent.retrieve("cyclegan potassium")   # matches c1 + c2 in FTS
        ids = {c.id for c in chunks}
        assert {"c1", "d1", "c2"} <= ids
        vs.get_by_ids.assert_called_once()   # the sparse-only chunk was hydrated

    def test_keyword_matches(self, tmp_path):
        manifest = Manifest(db_path=tmp_path / "m.db")
        manifest.init()
        store = VectorStore(chroma_dir=tmp_path / "chroma")
        texts = {"a.md": "monthly cost rent", "b.txt": "monthly cost rent", "c.md": "monthly cost food"}
        for name, text in texts.items():
            store.upsert([name], [[1.0, 2.0]], [text],
                         [{"file_path": f"/d/{name}", "file_name": name, "extension": name[1:]}])
            file_id = manifest.upsert_file(f"/d/{name}", "h", 1, name[1:], 1)
            manifest.upsert_chunks(file_id, [name], [1], [text])
        agent = QueryAgent(MagicMock(), store, manifest)
        assert {c.id for c in agent.keyword_matches("the rent")} == {"a.md", "b.txt"}
        filters = RetrievalFilters(extensions=(".md",))
        assert [c.id for c in agent.keyword_matches("the rent", filters)] == ["a.md"]
        assert QueryAgent(MagicMock(), store, None).keyword_matches("the rent") == []

    def test_dense_only_when_no_manifest(self, tmp_path):
        emb = MagicMock(spec=Embedder)
        emb.embed_query.return_value = _random_vector()
        vs = MagicMock(spec=VectorStore)
        vs.query.return_value = [
            {"id": "d1", "document": "x", "metadata": {"file_name": "d.md"}, "distance": 0.1},
        ]
        agent = QueryAgent(emb, vs, manifest=None)
        assert agent.hybrid is False
        chunks = agent.retrieve("anything")
        assert [c.id for c in chunks] == ["d1"]
        vs.get_by_ids.assert_not_called()


# ── Retrieval filters (type / folder / modified date) ──

def _chunk_at(path: Path, ext: str = ".md", idx: int = 0) -> RetrievedChunk:
    """A chunk pointing at a real file on disk, so mtime filters can be tested."""
    return RetrievedChunk(
        id=f"id-{path.name}-{idx}",
        text="body",
        file_path=str(path),
        file_name=path.name,
        extension=ext,
        chunk_index=idx,
        char_count=4,
        distance=0.1,
    )


class TestRetrievalFilters:

    def test_default_is_inactive(self):
        assert RetrievalFilters().active is False

    @pytest.mark.parametrize("kwargs", [
        {"extensions": (".md",)},
        {"folders": ("/docs",)},
        {"modified_after": 1_700_000_000.0},
    ])
    def test_any_field_activates(self, kwargs):
        assert RetrievalFilters(**kwargs).active is True

    def test_extension_filter_keeps_only_matching(self, tmp_path):
        md, py = tmp_path / "a.md", tmp_path / "b.py"
        md.write_text("x"), py.write_text("y")
        chunks = [_chunk_at(md, ".md"), _chunk_at(py, ".py")]

        kept = _apply_post_filters(chunks, RetrievalFilters(extensions=(".md",)))
        assert [c.file_name for c in kept] == ["a.md"]

    def test_extension_filter_is_case_insensitive(self, tmp_path):
        f = tmp_path / "a.MD"
        f.write_text("x")
        kept = _apply_post_filters([_chunk_at(f, ".MD")], RetrievalFilters(extensions=(".md",)))
        assert len(kept) == 1

    def test_folder_filter_matches_nested_files(self, tmp_path):
        keep_dir = tmp_path / "notes" / "deep"
        keep_dir.mkdir(parents=True)
        other = tmp_path / "other"
        other.mkdir()
        inside, outside = keep_dir / "in.md", other / "out.md"
        inside.write_text("x"), outside.write_text("y")

        kept = _apply_post_filters(
            [_chunk_at(inside), _chunk_at(outside)],
            RetrievalFilters(folders=(str(tmp_path / "notes"),)),
        )
        assert [c.file_name for c in kept] == ["in.md"]

    def test_modified_after_drops_old_files(self, tmp_path):
        old, new = tmp_path / "old.md", tmp_path / "new.md"
        old.write_text("x"), new.write_text("y")
        # Backdate `old` a week; the cutoff sits a day ago.
        week_ago = time.time() - 7 * 86400
        os.utime(old, (week_ago, week_ago))

        kept = _apply_post_filters(
            [_chunk_at(old), _chunk_at(new)],
            RetrievalFilters(modified_after=time.time() - 86400),
        )
        assert [c.file_name for c in kept] == ["new.md"]

    def test_missing_file_fails_date_filter(self, tmp_path):
        """A file deleted since indexing has no mtime — it can't satisfy the filter."""
        ghost = _chunk_at(tmp_path / "gone.md")
        kept = _apply_post_filters([ghost], RetrievalFilters(modified_after=0.0))
        assert kept == []

    def test_filters_preserve_rank_order(self, tmp_path):
        files = []
        for i in range(4):
            f = tmp_path / f"f{i}.md"
            f.write_text("x")
            files.append(f)
        chunks = [_chunk_at(f, ".md", i) for i, f in enumerate(files)]

        kept = _apply_post_filters(chunks, RetrievalFilters(extensions=(".md",)))
        assert [c.chunk_index for c in kept] == [0, 1, 2, 3]

    def test_where_clause_shapes(self):
        assert QueryAgent._where_clause(RetrievalFilters()) is None
        assert QueryAgent._where_clause(
            RetrievalFilters(extensions=(".MD",))
        ) == {"extension": ".md"}
        assert QueryAgent._where_clause(
            RetrievalFilters(extensions=(".md", ".pdf"))
        ) == {"extension": {"$in": [".md", ".pdf"]}}

    def test_active_filters_widen_the_candidate_pool(self, tmp_path):
        """Post-filtering discards results, so retrieval must over-fetch."""
        f = tmp_path / "a.md"
        f.write_text("x")

        emb = MagicMock(spec=Embedder)
        emb.embed_query.return_value = _random_vector()
        vs = MagicMock(spec=VectorStore)
        vs.top_k = 10
        vs.query.return_value = [{
            "id": "d1", "document": "x", "distance": 0.1,
            "metadata": {"file_name": "a.md", "file_path": str(f), "extension": ".md"},
        }]

        agent = QueryAgent(emb, vs, manifest=None)
        agent.retrieve("q", filters=RetrievalFilters(folders=(str(tmp_path),)))

        assert vs.query.call_args.kwargs["top_k"] == 10 * _FILTER_POOL_FACTOR

    def test_result_is_truncated_back_to_top_k(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_text("x")

        emb = MagicMock(spec=Embedder)
        emb.embed_query.return_value = _random_vector()
        vs = MagicMock(spec=VectorStore)
        vs.top_k = 2
        vs.query.return_value = [
            {
                "id": f"d{i}", "document": "x", "distance": 0.1,
                "metadata": {"file_name": "a.md", "file_path": str(f), "extension": ".md"},
            }
            for i in range(8)
        ]

        agent = QueryAgent(emb, vs, manifest=None)
        chunks = agent.retrieve("q", filters=RetrievalFilters(extensions=(".md",)))
        assert len(chunks) == 2

# ── Manifest facets (populate the UI filters) ──

class TestManifestFacets:

    def _manifest(self, tmp_path) -> Manifest:
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        m.upsert_file("/docs/notes/a.md",  "h1", 10, ".md", 1)
        m.upsert_file("/docs/notes/b.md",  "h2", 10, ".md", 1)
        m.upsert_file("/docs/notes/c.md",  "h3", 10, ".md", 1)
        m.upsert_file("/docs/code/main.py", "h4", 10, ".py", 1)
        m.upsert_file("/docs/spec.pdf",     "h5", 10, ".pdf", 1)
        return m

    def test_extensions_ranked_by_count(self, tmp_path):
        assert self._manifest(tmp_path).distinct_extensions() == [
            (".md", 3), (".pdf", 1), (".py", 1),   # ties break alphabetically
        ]

    def test_extensions_empty_index(self, tmp_path):
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        assert m.distinct_extensions() == []

    def test_folders_ranked_by_count(self, tmp_path):
        folders = dict(self._manifest(tmp_path).distinct_folders())
        # PurePath normalises to the running OS's separator.
        assert folders[str(PurePath("/docs/notes"))] == 3
        assert folders[str(PurePath("/docs/code"))] == 1

    def test_folders_respects_limit(self, tmp_path):
        assert len(self._manifest(tmp_path).distinct_folders(limit=2)) == 2


# ── Inline citation rendering (ui/components) ──

class TestCitationRendering:

    @pytest.fixture
    def chunks(self):
        return [_make_chunk("first", 0, "alpha.md"), _make_chunk("second", 1, "beta.md")]

    def test_marker_becomes_chip_with_source_name(self, chunks):
        out = linkify_citations("Chunking uses 800 chars [1].", chunks)
        assert 'class="memex-cite"' in out
        assert 'title="alpha.md"' in out
        assert ">1</sup>" in out

    def test_grouped_markers_expand(self, chunks):
        out = linkify_citations("Both agree [1, 2].", chunks)
        assert out.count('class="memex-cite"') == 2

    def test_out_of_range_marker_left_alone(self, chunks):
        """A number with no matching chunk must not render as a dead citation."""
        out = linkify_citations("As shown [7].", chunks)
        assert "memex-cite" not in out
        assert "[7]" in out

    def test_code_spans_are_untouched(self, chunks):
        out = linkify_citations("Use `arr[1]` here [1].", chunks)
        assert "`arr[1]`" in out                  # indexing, not a citation
        assert out.count('class="memex-cite"') == 1

    def test_fenced_block_untouched(self, chunks):
        text = "Before [1].\n```python\nx = y[1]\n```\nAfter [2]."
        out = linkify_citations(text, chunks)
        assert "x = y[1]" in out
        assert out.count('class="memex-cite"') == 2

    def test_markdown_link_not_treated_as_citation(self, chunks):
        out = linkify_citations("See [1](http://x) for more.", chunks)
        assert "memex-cite" not in out

    def test_no_chunks_returns_text_unchanged(self):
        assert linkify_citations("Nothing here [1].", []) == "Nothing here [1]."
