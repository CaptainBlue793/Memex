# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_search.py
#  Questions that ask about several things at once: splitting them up, and
#  giving each part its own passages.
# ─────────────────────────────────────────

from unittest.mock import MagicMock

import pytest

from agents.query_agent import RetrievalFilters, RetrievedChunk
from agents.search import find_passages, may_ask_several
from agents.summarizer import Summarizer


def _chunk(name: str) -> RetrievedChunk:
    return RetrievedChunk(
        id=name, text=name, file_path=f"/d/{name}", file_name=name, extension=".md",
        chunk_index=0, char_count=1, distance=0.1,
    )


class FakeSearch:
    """Query agent and re-ranker in one: a fixed ranking per question."""

    def __init__(self, rankings: dict[str, list[str]], keywords: dict[str, list[str]] | None = None):
        self.rankings, self.asked, self.filters = rankings, [], []
        self.keywords = keywords or {}

    def retrieve(self, query, filters=None):
        self.asked.append(query)
        self.filters.append(filters)
        return [_chunk(name) for name in self.rankings.get(query, [])]

    def keyword_matches(self, query, filters=None):
        self.filters.append(filters)
        return [_chunk(name) for name in self.keywords.get(query, [])]

    def rerank(self, query, chunks):
        return chunks[:8]


def _names(chunks) -> list[str]:
    return [chunk.id for chunk in chunks]


class TestFindPassages:

    def test_single_question_is_one_search(self):
        fake = FakeSearch({"q": ["a", "b"]})
        assert _names(find_passages(["q"], fake, fake)) == ["a", "b"]
        assert fake.asked == ["q"]

    def test_no_part_is_crowded_out(self):
        """The failure this exists for: eight passages about 2024, none about 2023."""
        fake = FakeSearch({
            "both": [f"2024-{i}" for i in range(8)],
            "2023": ["rent-2023", "x1", "x2", "x3"],
            "2024": [f"2024-{i}" for i in range(8)],
        })
        found = _names(find_passages(["2023", "2024", "both"], fake, fake))
        assert found[:2] == ["rent-2023", "2024-0"]
        assert len(found) == 12

    def test_passage_the_reranker_misjudges_gets_in_by_its_keywords(self):
        fake = FakeSearch(
            {q: [f"{q}-{i}" for i in range(8)] for q in ("2023", "2024", "both")},
            keywords={"both": ["rent-2023", "rent-2024"]},
        )
        found = _names(find_passages(["2023", "2024", "both"], fake, fake))
        assert {"rent-2023", "rent-2024"} <= set(found)

    def test_shared_passage_appears_once(self):
        fake = FakeSearch({"a": ["s", "a1"], "b": ["s", "b1"], "ab": ["s"]})
        assert sorted(_names(find_passages(["a", "b", "ab"], fake, fake))) == ["a1", "b1", "s"]

    def test_part_without_results_leaves_room_for_the_rest(self):
        fake = FakeSearch({"a": [], "b": [f"b{i}" for i in range(8)], "ab": []})
        assert len(find_passages(["a", "b", "ab"], fake, fake)) == 8

    def test_filters_apply_to_every_part(self):
        fake = FakeSearch({})
        filters = RetrievalFilters(extensions=(".md",))
        assert find_passages(["a", "b", "ab"], fake, fake, filters) == []
        assert fake.filters == [filters] * 4


class TestWhichQuestionsAreLookedAt:

    @pytest.mark.parametrize("q", [
        "What was the rent in 2023 and in 2024?",
        "Raft vs Paxos", "compare CycleGAN with pix2pix",
        "What's the difference between v1 and v2?",
        "Is Berlin bigger than Oslo?", "rent, food, insurance in 2024?",
        "Who is Ann? Who is Ben?", "Which is cheaper, the desk or the chair?",
    ])
    def test_may_ask_several(self, q):
        assert may_ask_several(q)

    @pytest.mark.parametrize("q", [
        "What was the rent in 2023?", "How does Raft elect a leader?",
        "summarise my notes on Android", "what did I write about brand colours?",
    ])
    def test_plain_question_costs_nothing_extra(self, q):
        assert not may_ask_several(q)


class TestSplitQuestion:

    @pytest.fixture
    def summarizer(self):
        made = Summarizer.__new__(Summarizer)
        made.provider, made._llm = "ollama", MagicMock()
        return made

    def _split(self, summarizer, reply, question="rent in 2023 and 2024?"):
        summarizer._llm.invoke.return_value = reply
        return summarizer.split_question(question)

    def test_parts_come_first_and_the_whole_question_last(self, summarizer):
        assert self._split(summarizer, "1. Rent in 2023?\n- Rent in 2024?\n") == [
            "Rent in 2023?", "Rent in 2024?", "rent in 2023 and 2024?",
        ]

    def test_numbers_that_belong_to_the_question_stay(self, summarizer):
        assert self._split(summarizer, "2023 rent?\n2024 rent?")[:2] == ["2023 rent?", "2024 rent?"]

    @pytest.mark.parametrize("reply", [
        "", "rent in 2023 and 2024?", "Rent in 2023 and 2024?\n", "x" * 5000 + "\n" + "y" * 5000,
    ])
    def test_nothing_to_split(self, summarizer, reply):
        assert self._split(summarizer, reply) == ["rent in 2023 and 2024?"]

    def test_many_parts_are_limited(self, summarizer):
        assert len(self._split(summarizer, "\n".join(f"part {i}?" for i in range(40)))) == 7

    def test_plain_question_never_reaches_the_model(self, summarizer):
        assert summarizer.split_question("What was the rent in 2023?") == ["What was the rent in 2023?"]
        summarizer._llm.invoke.assert_not_called()

    def test_does_not_think(self, summarizer):
        self._split(summarizer, "a?\nb?")
        assert summarizer._llm.invoke.call_args.kwargs["think"] is False

    def test_failure_falls_back_to_the_question(self, summarizer):
        summarizer._llm.invoke.side_effect = ConnectionError("no Ollama")
        assert summarizer.split_question("a and b?") == ["a and b?"]
