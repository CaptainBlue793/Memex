# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/search.py
#  Finds the passages to answer from: retrieve, then re-rank. A question that
#  asks about several things gets one search per thing, because the best eight
#  passages for "rent in 2023 and 2024" can easily all be about 2024.
# ─────────────────────────────────────────

import re
from itertools import zip_longest

from agents.query_agent import QueryAgent, RetrievalFilters, RetrievedChunk
from agents.reranker import ReRanker
from utils.logger import get_logger

log = get_logger(__name__)

# Passages given to the LLM when several searches are combined: more than for a
# single question, as each part needs its own.
_COMBINED_PASSAGES = 12
# Passages used if the re-ranker, which normally decides this, fails.
_FALLBACK_PASSAGES = 8

_SEVERAL_RE = re.compile(
    r"\b(?:and|or|vs|versus|both|than|between|respectively|compar\w+|differ\w*)\b"
    r"|,|\?.*\w",
    re.I | re.S,
)


def may_ask_several(question: str) -> bool:
    """
    Whether it's worth having the LLM look for separate questions in this one.
    Deliberately generous: a needless look costs half a second.
    """
    return bool(_SEVERAL_RE.search(question))


def find_passages(
    questions: list[str],
    query_agent: QueryAgent,
    reranker: ReRanker,
    filters: RetrievalFilters | None = None,
) -> list[RetrievedChunk]:
    """
    The passages most relevant to the questions, best first.

    Several questions (see Summarizer.split_question: the parts, then the whole)
    are searched for separately, and take turns in supplying a passage, so that
    none of them crowds out the others. Keyword matches for the whole question
    get a turn too: in tables of similar rows, the re-ranker sometimes puts the
    one row with the right word below its neighbours.
    """
    rankings = [_search(question, query_agent, reranker, filters) for question in questions]
    if len(rankings) == 1:
        return rankings[0]
    rankings.append(query_agent.keyword_matches(questions[-1], filters))

    combined: dict[str, RetrievedChunk] = {}
    for turn in zip_longest(*rankings):
        for chunk in turn:
            if chunk is not None:
                combined.setdefault(chunk.id, chunk)
    log.info(f"Combined {len(questions)} searches")
    return list(combined.values())[:_COMBINED_PASSAGES]


def _search(
    question: str,
    query_agent: QueryAgent,
    reranker: ReRanker,
    filters: RetrievalFilters | None,
) -> list[RetrievedChunk]:
    chunks = query_agent.retrieve(question, filters=filters)
    if not chunks:
        return []
    try:
        return reranker.rerank(question, chunks)
    except Exception as e:
        # Retrieval order is worse, but far better than no answer.
        log.error(f"Re-ranking failed, using the retrieval order: {e}")
        return chunks[:_FALLBACK_PASSAGES]
