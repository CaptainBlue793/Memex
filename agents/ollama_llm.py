# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/ollama_llm.py
#  Thin text-generation wrapper over the official Ollama client.
#
#  Used instead of langchain-ollama because the version compatible with our
#  langchain-core pin has no way to send `think`, and reasoning models such as
#  qwen3 think by default. We want that for answers (it measurably improves
#  them) but not for small internal steps, where it only adds delay.
# ─────────────────────────────────────────

from collections.abc import Iterator

import ollama


class OllamaLLM:
    """
    Generates text from a single prompt with a local Ollama model.

    Usage:
        llm = OllamaLLM(host, "qwen3:14b", think=True, options={"num_ctx": 12288})
        text = llm.invoke("...")
        for token in llm.stream("..."): ...
    """

    def __init__(self, host: str, model: str, think: bool, options: dict):
        self.model = model
        self.think = think
        self.options = options
        self._client = ollama.Client(host=host)

    def invoke(self, prompt: str, think: bool | None = None) -> str:
        """Generate the whole reply at once. `think` overrides the default."""
        reply = self._client.generate(
            model=self.model,
            prompt=prompt,
            think=self.think if think is None else think,
            options=self.options,
        )
        return reply.response

    def stream(self, prompt: str) -> Iterator[str]:
        """Yield the reply piece by piece, leaving out any thinking."""
        for part in self._client.generate(
            model=self.model, prompt=prompt, think=self.think, options=self.options,
            stream=True,
        ):
            if part.response:
                yield part.response
