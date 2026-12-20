# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/summarizer.py
#  Sends re-ranked chunks + user query to the configured LLM backend and
#  returns a grounded, cited answer. Supports conversation history and
#  token-by-token streaming.
#
#  Backend is pluggable (config `llm.provider` / env LLM_PROVIDER):
#    - "ollama"  → local model (private, offline, default)
#    - "claude"  → Anthropic API (higher quality; sends the retrieved chunks
#                  to the cloud, so it is NOT local — requires ANTHROPIC_API_KEY)
# ─────────────────────────────────────────

import os
import re
from collections.abc import Iterator
from pathlib import Path

import yaml

from agents.query_agent import RetrievedChunk
from agents.search import may_ask_several
from utils.logger import get_logger

log = get_logger(__name__)

# A conversation turn: {"role": "user"|"assistant", "content": "..."}.
HistoryTurn = dict[str, str]

# Reasoning models (Qwen3 in think-mode, DeepSeek-R1, …) can wrap their chain of
# thought in <think>…</think>. Strip it so it never leaks into the user's answer.
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        if data is not None:
            return data.get("llm", {})
    return {}


# ── Prompt template (Ollama path) ──────────

_PROMPT_TEMPLATE = """
{system_prompt}
{history}
────────────────────────────────────────
CONTEXT FROM YOUR FILES:
{context}
────────────────────────────────────────

QUESTION:
{question}

ANSWER:
""".strip()

# Instruction used to condense a follow-up into a standalone retrieval query.
_REWRITE_INSTRUCTION = (
    "You rewrite a follow-up question into a standalone search query, using the "
    "conversation only for context. Output ONLY the rewritten query — no quotes, "
    "no explanation. If the question is already standalone, return it unchanged."
)


# Instruction used to look up each thing a question asks about separately.
_SPLIT_INSTRUCTION = """\
Split a question into the separate questions that must be looked up to answer it.
Output one question per line and nothing else. Each must make sense on its own, so
repeat the names, dates and subject in it. Never answer the question, and never add
anything it doesn't ask. If it asks about only one thing, output it unchanged.

Question: What was the rent in 2023 and in 2024?
What was the rent in 2023?
What was the rent in 2024?

Question: Does the Berlin office have more staff than Oslo?
How many staff does the Berlin office have?
How many staff does the Oslo office have?

Question: Where did I write about salt and pepper squid?
Where did I write about salt and pepper squid?"""

_MAX_PARTS = 6
_LIST_MARK_RE = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")


def _build_context(chunks: list[RetrievedChunk]) -> str:
    """Format retrieved chunks into a readable, source-labelled context block."""
    # No other number in the label: the model would sometimes cite that instead.
    parts = [
        f"[{i}] Source: {chunk.file_name}\n{chunk.text.strip()}"
        for i, chunk in enumerate(chunks, start=1)
    ]
    return "\n\n".join(parts)


def _format_history(history: list[HistoryTurn] | None) -> str:
    """Render prior turns as a plain 'User:/Memex:' transcript (or '' if none)."""
    if not history:
        return ""
    lines = [
        f"{'User' if turn['role'] == 'user' else 'Memex'}: {turn['content']}"
        for turn in history
    ]
    return "CONVERSATION SO FAR:\n" + "\n".join(lines) + "\n"


def sources_from_chunks(chunks: list[RetrievedChunk]) -> list[str]:
    """Deduplicated source file names, preserving first-seen order."""
    sources: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.file_name not in seen:
            sources.append(chunk.file_name)
            seen.add(chunk.file_name)
    return sources


def files_from_chunks(chunks: list[RetrievedChunk]) -> list[str]:
    """
    Deduplicated source file paths, preserving first-seen order. Unlike
    `sources_from_chunks`, two files that share a name both stay in.
    """
    return list(dict.fromkeys(chunk.file_path for chunk in chunks if chunk.file_path))


class Summarizer:
    """
    Synthesizes a grounded answer from re-ranked chunks — the final stage of
    the query pipeline (QueryAgent → ReRanker → Summarizer).

    The generation backend is chosen at construction time from config
    (`llm.provider`, overridable with LLM_PROVIDER):
        - "ollama" (default): a local model via the official `ollama` client
        - "claude": Anthropic's API via the official `anthropic` SDK

    Both backends support:
        - `answer()`        — non-streaming, returns a SummarizerResponse
        - `answer_stream()` — yields answer tokens for live UI streaming
        - `rewrite_query()` — condenses a follow-up + history into a standalone
                              query for retrieval
    All accept optional conversation `history` for multi-turn coherence.
    """

    def __init__(self):
        cfg = _load_config()

        default_system_prompt = (
            "You are Memex, a personal knowledge assistant. "
            "Answer using only the provided context. "
            "Cite the bracketed block numbers inline, e.g. [2]. "
            "If context is insufficient, say so."
        )
        self.system_prompt = cfg.get("system_prompt", default_system_prompt)
        self.provider = os.getenv("LLM_PROVIDER", cfg.get("provider", "ollama")).lower()

        if self.provider == "claude":
            self._init_claude(cfg)
        else:
            self.provider = "ollama"
            self._init_ollama(cfg)

        log.info(f"Summarizer ready — provider={self.provider}")

    # ── Backend initialisation ─────────────

    def _init_ollama(self, cfg: dict) -> None:
        from agents.ollama_llm import OllamaLLM

        host = os.getenv("OLLAMA_HOST", cfg.get("host", "http://localhost:11434"))
        model = os.getenv("OLLAMA_MODEL", cfg.get("model", "qwen2.5:7b"))
        temperature = cfg.get("temperature", 0.2)
        max_tokens = cfg.get("max_tokens", 1024)
        num_ctx = cfg.get("num_ctx", 12288)
        env_ctx = os.getenv("OLLAMA_NUM_CTX")
        if env_ctx:
            # Written by the installer for the GPU's tier, like OLLAMA_MODEL.
            try:
                num_ctx = int(env_ctx)
            except ValueError:
                log.warning(f"OLLAMA_NUM_CTX={env_ctx!r} is not a number — using {num_ctx}")
        think = bool(cfg.get("think", True))

        log.info(
            f"Summarizer backend: Ollama — host={host} model={model} "
            f"think={think} num_ctx={num_ctx}"
        )
        self._llm = OllamaLLM(
            host=host,
            model=model,
            think=think,
            options={
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": num_ctx,
            },
        )

    def _init_claude(self, cfg: dict) -> None:
        # Lazy import: only needed when the Claude backend is selected, so a
        # purely-local install never requires the `anthropic` package.
        import anthropic

        claude_cfg = cfg.get("claude", {}) or {}
        self._model = os.getenv("CLAUDE_MODEL", claude_cfg.get("model", "claude-opus-4-8"))
        self._max_tokens = claude_cfg.get("max_tokens", 2048)
        self._client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
        log.info(f"Summarizer backend: Claude API — model={self._model}")

    # ── Prompt building (per backend) ──────

    def _ollama_prompt(self, context: str, query: str, history) -> str:
        # str.format substitutes values literally (braces inside file content are
        # not re-parsed), so this is safe for arbitrary chunk text.
        return _PROMPT_TEMPLATE.format(
            system_prompt=self.system_prompt,
            history=_format_history(history),
            context=context,
            question=query,
        )

    def _claude_system(self) -> str:
        # A final-answer instruction keeps the response clean (with thinking
        # omitted, Opus can otherwise narrate its reasoning inline).
        return (
            self.system_prompt
            + "\n\nReturn only the final answer — no preamble and no commentary "
            "about your reasoning."
        )

    def _claude_messages(self, context: str, query: str, history) -> list[dict]:
        # Prior turns replay natively; the retrieved context rides on the final
        # user turn alongside the question.
        messages = list(history or [])
        messages.append(
            {
                "role": "user",
                "content": f"CONTEXT FROM YOUR FILES:\n{context}\n\nQUESTION:\n{query}",
            }
        )
        return messages

    # ── Generation (per backend) ───────────

    def _generate_ollama(self, context: str, query: str, history) -> str:
        return self._llm.invoke(self._ollama_prompt(context, query, history))

    def _stream_ollama(self, context: str, query: str, history) -> Iterator[str]:
        yield from self._llm.stream(self._ollama_prompt(context, query, history))

    def _generate_claude(self, context: str, query: str, history) -> str:
        message = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=self._claude_system(),
            messages=self._claude_messages(context, query, history),
        )
        return "".join(block.text for block in message.content if block.type == "text")

    def _stream_claude(self, context: str, query: str, history) -> Iterator[str]:
        with self._client.messages.stream(
            model=self._model,
            max_tokens=self._max_tokens,
            system=self._claude_system(),
            messages=self._claude_messages(context, query, history),
        ) as stream:
            yield from stream.text_stream

    # ── Public API ─────────────────────────

    def answer(
        self,
        query: str,
        chunks: list[RetrievedChunk],
        history: list[HistoryTurn] | None = None,
    ) -> "SummarizerResponse":
        """Generate a grounded answer (non-streaming)."""
        if not chunks:
            log.warning("Summarizer called with no chunks — returning fallback")
            return SummarizerResponse(
                text="I couldn't find any relevant content in your files to answer that question.",
                sources=[],
            )

        context = _build_context(chunks)
        sources = sources_from_chunks(chunks)
        log.info(
            f"Summarizer ({self.provider}) generating answer from "
            f"{len(chunks)} chunks across {len(sources)} file(s)"
        )

        try:
            if self.provider == "claude":
                response_text = self._generate_claude(context, query, history)
            else:
                response_text = self._generate_ollama(context, query, history)

            # Strip any leaked chain-of-thought; keep the raw text if stripping
            # would empty it (e.g. a malformed reply that is only <think>…).
            cleaned = _THINK_RE.sub("", response_text).strip() or response_text.strip()
            log.info(f"Summarizer response: {len(cleaned)} chars")
            return SummarizerResponse(text=cleaned, sources=sources, chunks=chunks)

        except Exception as e:
            log.error(f"Summarizer LLM call failed ({self.provider}): {e}")
            return SummarizerResponse(
                text=f"An error occurred while generating the answer: {e}",
                sources=sources,
            )

    def answer_stream(
        self,
        query: str,
        chunks: list[RetrievedChunk],
        history: list[HistoryTurn] | None = None,
    ) -> Iterator[str]:
        """
        Yield answer tokens as they are generated, for live UI streaming.

        Note: unlike answer(), this does not strip <think> blocks (they arrive
        token-by-token). Ollama returns thinking in a separate field, which
        OllamaLLM drops, so they only appear with a model that writes the tags
        into its reply; use answer() or add a streaming filter for those.
        """
        if not chunks:
            yield "I couldn't find any relevant content in your files to answer that question."
            return

        context = _build_context(chunks)
        log.info(f"Summarizer ({self.provider}) streaming answer from {len(chunks)} chunks")
        try:
            if self.provider == "claude":
                yield from self._stream_claude(context, query, history)
            else:
                yield from self._stream_ollama(context, query, history)
        except Exception as e:
            log.error(f"Summarizer stream failed ({self.provider}): {e}")
            yield f"\n\n[Error generating answer: {e}]"

    def split_question(self, question: str) -> list[str]:
        """
        The separate questions in one that asks about several things, followed by
        the question itself. Just the question if it asks about one thing, or on
        any error.
        """
        if not may_ask_several(question):
            return [question]
        try:
            out = self._ask_quickly(
                _SPLIT_INSTRUCTION, f"Question: {question}", max_tokens=300
            )
        except Exception as e:
            log.warning(f"Could not split the question, searching for it as a whole: {e}")
            return [question]

        lines = [_LIST_MARK_RE.sub("", line).strip() for line in _THINK_RE.sub("", out).splitlines()]
        parts = list(dict.fromkeys(
            line for line in lines
            # A longer line isn't a question but the model getting carried away.
            if line and len(line) <= 300 and line.casefold() != question.casefold()
        ))
        if len(parts) < 2:
            return [question]
        log.info(f"Question split into {len(parts)} parts")
        return [*parts[:_MAX_PARTS], question]

    def _ask_quickly(self, instruction: str, text: str, max_tokens: int) -> str:
        """A small side task for the LLM, without letting it think first."""
        if self.provider == "claude":
            message = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                system=instruction,
                messages=[{"role": "user", "content": text}],
            )
            return "".join(b.text for b in message.content if b.type == "text")
        return self._llm.invoke(f"{instruction}\n\n{text}", think=False)

    def rewrite_query(self, query: str, history: list[HistoryTurn] | None) -> str:
        """
        Condense a follow-up question + conversation into a standalone query,
        so retrieval works even when the question relies on prior context
        ("what about the second one?"). Returns the original query on any error.
        """
        if not history:
            return query

        convo = _format_history(history)
        user_turn = f"{convo}\nFollow-up: {query}\n\nStandalone query:"
        try:
            out = self._ask_quickly(_REWRITE_INSTRUCTION, user_turn, max_tokens=128)

            rewritten = _THINK_RE.sub("", out).strip().strip('"').strip()
            return rewritten or query
        except Exception as e:
            log.warning(f"Query rewrite failed, using original: {e}")
            return query


class SummarizerResponse:
    """
    The output of the Summarizer agent.

    Attributes:
        text:      The generated answer string.
        sources:   Deduplicated list of source file names cited.
        chunks:    The raw chunks used to generate the answer (for UI display).
        latency_s: Wall-clock seconds the answer took, or None if untimed.
        model:     The model that generated it, for the UI's answer footer.
        files:     Paths of the files behind the answer, for the UI to open.
                   Taken from the chunks unless given.
    """

    def __init__(
        self,
        text: str,
        sources: list[str],
        chunks: list[RetrievedChunk] | None = None,
        latency_s: float | None = None,
        model: str | None = None,
        files: list[str] | None = None,
    ):
        self.text = text
        self.sources = sources
        self.chunks = chunks or []
        self.files = files if files is not None else files_from_chunks(self.chunks)
        self.latency_s = latency_s
        self.model = model

    def __repr__(self) -> str:
        return f"SummarizerResponse(chars={len(self.text)}, sources={self.sources})"
