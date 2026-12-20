"""Download Memex's models and report progress in bytes, one JSON line at a time.

The setup wizard runs this inside the freshly built environment:

    python -m utils.fetch_models llm      --model qwen3:14b [--ollama-host URL]
    python -m utils.fetch_models embedder --model BAAI/bge-m3
    python -m utils.fetch_models reranker --model BAAI/bge-reranker-v2-m3

Every line on stdout is one JSON object:
    {"event": "progress", "done": <bytes>, "total": <bytes, 0 if unknown>}
    {"event": "done"}
    {"event": "error", "message": "..."}
Exit code 0 on success, 1 on failure.

The search models are fetched by loading them the way Memex does, so only
the files Memex uses land in HF_HOME (the bge-m3 repository also carries
ONNX copies of its weights that Memex never reads).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from huggingface_hub import HfApi

Emit = Callable[[dict], None]
READ_TIMEOUT_S = 60          # a pull that sends nothing for this long has stalled
_EMIT_EVERY_S = 0.25


# ── Ollama ───────────────────────────────────────────────────────

def pull_progress(lines: Iterable[dict]) -> Iterator[tuple[int, int]]:
    """(done, total) bytes over every layer seen so far in an /api/pull stream."""
    layers: dict[str, tuple[int, int]] = {}
    for line in lines:
        if "error" in line:
            raise RuntimeError(line["error"])
        digest = line.get("digest")
        if digest and "total" in line:
            layers[digest] = (int(line.get("completed") or 0), int(line["total"]))
            yield (sum(d for d, _ in layers.values()), sum(t for _, t in layers.values()))


def _base_url(host: str) -> str:
    host = host.strip().rstrip("/")
    if "://" not in host:
        host = "http://" + host
    host = host.replace("://0.0.0.0", "://127.0.0.1")
    if host.count(":") < 2:          # no port given: Ollama's own default, as Ollama does
        host += ":11434"
    return host


def pull_ollama(model: str, host: str, emit: Emit) -> None:
    """Pull `model` through Ollama's API, emitting progress and then done."""
    request = urllib.request.Request(
        _base_url(host) + "/api/pull",
        data=json.dumps({"model": model, "stream": True}).encode(),
        headers={"Content-Type": "application/json"},
    )
    finished = False

    def lines(response) -> Iterator[dict]:
        nonlocal finished
        for raw in response:
            if not raw.strip():
                continue
            line = json.loads(raw)
            if line.get("status") == "success":
                finished = True
            yield line

    with urllib.request.urlopen(request, timeout=READ_TIMEOUT_S) as response:
        last = 0.0
        latest = None
        for latest in pull_progress(lines(response)):
            now = time.monotonic()
            if now - last >= _EMIT_EVERY_S:
                emit({"event": "progress", "done": latest[0], "total": latest[1]})
                last = now
    if not finished:
        raise RuntimeError(f"the download of {model} stopped before it finished")
    if latest:
        emit({"event": "progress", "done": latest[1], "total": latest[1]})
    emit({"event": "done"})


# ── Hugging Face ─────────────────────────────────────────────────

def _skipped(path: str) -> bool:
    return (path.startswith(("onnx/", "openvino/"))
            or path.endswith((".onnx", ".onnx_data")))


def hf_expected_bytes(repo: str) -> int:
    """Bytes that loading `repo` downloads, or 0 if the Hub can't say."""
    try:
        siblings = HfApi().model_info(repo, files_metadata=True).siblings or []
    except Exception:  # noqa: BLE001 — progress is a nicety; never fail on it
        return 0
    names = {s.rfilename for s in siblings}
    has_safetensors = any(n.endswith(".safetensors") for n in names)
    total = 0
    for s in siblings:
        name = s.rfilename
        if _skipped(name):
            continue
        if has_safetensors and name.endswith(".bin") and "pytorch_model" in name:
            continue        # transformers fetches the safetensors copy instead
        total += int(s.size or 0)
    return total


def _folder_bytes(folder: Path) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _load(key: str, repo: str) -> None:
    if key == "embedder":
        from sentence_transformers import SentenceTransformer
        SentenceTransformer(repo, device="cpu")
    else:
        from sentence_transformers import CrossEncoder
        CrossEncoder(repo, device="cpu")


def fetch_hf(key: str, repo: str, emit: Emit, *, load: Callable[[str], None] | None = None,
             cache: Path | None = None, expected: int | None = None,
             interval: float = 0.5) -> None:
    """Load `repo` (downloading it into the HF cache) while reporting the cache's growth."""
    if cache is None:
        from huggingface_hub import constants
        cache = Path(constants.HF_HUB_CACHE)
    folder = Path(cache) / ("models--" + repo.replace("/", "--"))
    total = hf_expected_bytes(repo) if expected is None else expected
    load = load or (lambda r: _load(key, r))
    failure: list[BaseException] = []

    def work():
        try:
            load(repo)
        except BaseException as e:  # noqa: BLE001 — re-raised on the main thread
            failure.append(e)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    while worker.is_alive():
        done = _folder_bytes(folder)
        if total:
            done = min(done, int(total * 0.99))
        emit({"event": "progress", "done": done, "total": total})
        worker.join(interval)
    if failure:
        raise failure[0]
    final = total or _folder_bytes(folder)
    emit({"event": "progress", "done": final, "total": final})
    emit({"event": "done"})


# ── command line ─────────────────────────────────────────────────

def _print(event: dict) -> None:
    print(json.dumps(event), flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download a Memex model with JSON progress.")
    parser.add_argument("key", choices=("llm", "embedder", "reranker"))
    parser.add_argument("--model", required=True)
    parser.add_argument("--ollama-host",
                        default=os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434")
    args = parser.parse_args(argv)
    try:
        if args.key == "llm":
            pull_ollama(args.model, args.ollama_host, _print)
        else:
            fetch_hf(args.key, args.model, _print)
    except Exception as e:  # noqa: BLE001 — every failure becomes an error line
        _print({"event": "error", "message": str(e) or type(e).__name__})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
