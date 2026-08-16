# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/model_manager.py
#  Model management utilities for selecting, checking, and installing LLM and embedding models.
# ─────────────────────────────────────────

import subprocess
import json
import time
from pathlib import Path
from typing import Any
from dataclasses import dataclass

import requests
from sentence_transformers import SentenceTransformer

from utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class ModelInfo:
    """Information about a model."""
    name: str
    size: str
    modified: str
    installed: bool = False


class OllamaManager:
    """Manages Ollama LLM models — listing, checking, and installing."""

    def __init__(self, host: str = "http://localhost:11434"):
        self.host = host.rstrip("/")
        self.api_tags = f"{self.host}/api/tags"
        self.api_pull = f"{self.host}/api/pull"

    def is_ollama_running(self) -> bool:
        """Check if Ollama server is reachable."""
        try:
            response = requests.get(self.host, timeout=5)
            if response.status_code == 200 and "Ollama is running" in response.text:
                return True
            return False
        except Exception as e:
            log.debug(f"Ollama not reachable: {e}")
            return False

    def list_installed_models(self) -> list[ModelInfo]:
        """Get list of installed Ollama models."""
        try:
            response = requests.get(self.api_tags, timeout=10)
            response.raise_for_status()
            data = response.json()

            return [
                ModelInfo(
                    name=model.get("name", ""),
                    size=self._format_size(model.get("size", 0)),
                    modified=model.get("modified_at", ""),
                    installed=True,
                )
                for model in data.get("models", [])
            ]
        except Exception as e:
            log.error(f"Failed to list Ollama models: {e}")
            return []

    def is_model_installed(self, model_name: str) -> bool:
        """Check if a specific model is installed.

        Matching is case-insensitive because Ollama normalises tags to lowercase
        (e.g. a pull of 'qwen3.6:35B' is stored as 'qwen3.6:35b'), so an exact
        comparison against a mixed-case name in .env / config would fail.
        """
        installed_models = self.list_installed_models()

        target = model_name.lower()
        for model in installed_models:
            name = model.name.lower()
            # Match the full name, or a bare repo name against a tagged install
            # ('qwen3.6' should match installed 'qwen3.6:35b').
            if name == target or name.startswith(f"{target}:"):
                return True

        return False

    def pull_model(self, model_name: str, progress_callback=None) -> tuple[bool, str]:
        """
        Pull/download an Ollama model.

        Args:
            model_name: Name of the model to pull (e.g., 'qwen2.5:latest')
            progress_callback: Optional callback function(status_message)

        Returns:
            Tuple of (success, message)
        """
        log.info(f"Pulling Ollama model: {model_name}")

        try:
            response = requests.post(
                self.api_pull,
                json={"name": model_name, "stream": True},
                stream=True,
                timeout=300
            )
            response.raise_for_status()

            last_status = ""
            for line in response.iter_lines():
                if line:
                    try:
                        data = json.loads(line)
                        status = data.get("status", "")

                        if status != last_status:
                            last_status = status
                            if progress_callback:
                                progress_callback(status)
                            log.debug(f"Pull progress: {status}")

                        # Check for completion
                        if status == "success":
                            return True, f"Successfully installed {model_name}"

                    except json.JSONDecodeError:
                        continue
            return True, f"Model {model_name} downloaded"

        except requests.exceptions.Timeout:
            return False, f"Timeout while downloading {model_name}. Try again later."
        
        except Exception as e:
            log.error(f"Failed to pull model {model_name}: {e}")
            return False, f"Error: {str(e)}"

    def get_recommended_models(self) -> list[dict[str, Any]]:
        """
        Recommended local LLMs for Memex — modern models that fit a ~16GB GPU.

        Deliberately excludes downgrades / poor fits: mixtral (~26GB, won't fit),
        llama3.3 (70B, won't fit), qwen2.5:14b (superseded by qwen3:14b),
        llama3.2 / mistral:7b (older, weaker than qwen2.5:7b), and deepseek-r1
        (reasoning-tuned — over-thinks for grounded RAG answers).
        """
        return [
            {
                "name": "qwen3:14b",
                "description": "Best for RAG — strong grounding & instruction-following",
                "size": "~9.3GB",
                "recommended": True,
            },
            {
                "name": "gemma3:12b",
                "description": "Efficient and faithful; a touch faster than qwen3:14b",
                "size": "~8.1GB",
                "recommended": False,
            },
            {
                "name": "phi4:14b",
                "description": "Strong reasoning for its size",
                "size": "~9.1GB",
                "recommended": False,
            },
            {
                "name": "qwen2.5:7b",
                "description": "Lightweight and fast — good for lower-VRAM machines",
                "size": "~4.7GB",
                "recommended": False,
            },
        ]

    def _format_size(self, size_bytes: int) -> str:
        """Format bytes to human-readable string."""
        value: float = size_bytes
        for unit in ["B", "KB", "MB", "GB"]:
            if value < 1024:
                return f"{value:.1f} {unit}"
            value = value / 1024
        return f"{value:.1f} TB"


class EmbeddingManager:
    """Manages sentence-transformers embedding models."""

    RECOMMENDED_MODELS = [
        {
            "name": "BAAI/bge-m3",
            "description": "BGE-M3 (1024 dim) - Top-tier retrieval, 8K context, GPU (~2.3GB)",
            "dimensions": 1024,
            "recommended": True,
        },
        {
            "name": "all-mpnet-base-v2",
            "description": "MPNet (768 dim) - Solid quality, no GPU needed (~420MB)",
            "dimensions": 768,
            "recommended": False,
        },
        {
            "name": "all-MiniLM-L6-v2",
            "description": "MiniLM (384 dim) - Fast, lightweight baseline (~80MB)",
            "dimensions": 384,
            "recommended": False,
        },
        {
            "name": "all-MiniLM-L12-v2",
            "description": "MiniLM Large (384 dim) - Better than L6 (~120MB)",
            "dimensions": 384,
            "recommended": False,
        },
        {
            "name": "multi-qa-MiniLM-L6-cos-v1",
            "description": "Optimized for Q&A tasks (384 dim) (~80MB)",
            "dimensions": 384,
            "recommended": False,
        },
    ]

    def is_model_downloaded(self, model_name: str) -> bool:
        """Check if an embedding model is already in local cache (no download triggered)."""
        try:
            from huggingface_hub import try_to_load_from_cache
            
            if "/" not in model_name:
                repo_id = f"sentence-transformers/{model_name}"
            else:  
                repo_id = model_name
            
            result = try_to_load_from_cache(repo_id, "config.json")
            if result is not None and str(result) != "":
                return True
            
            # fallback check
            SentenceTransformer(model_name, device="cpu", local_files_only=True)
            
            return True
        
        except Exception as e:
            log.debug(f"Embedding model {model_name} not in cache: {e}")
            return False

    def download_model(self, model_name: str, progress_callback=None) -> tuple[bool, str]:
        """
        Download an embedding model.

        Args:
            model_name: HuggingFace model name
            progress_callback: Optional callback function(status_message)

        Returns:
            Tuple of (success, message)
        """
        log.info(f"Downloading embedding model: {model_name}")

        try:
            if progress_callback:
                progress_callback(f"Downloading {model_name}...")

            # This will download the model if not present
            model = SentenceTransformer(model_name, device="cpu")
            dim = model.get_sentence_embedding_dimension()
            
            return True, f"Model {model_name} ready ({dim} dimensions)"

        except Exception as e:
            log.error(f"Failed to download embedding model {model_name}: {e}")
            return False, f"Error: {str(e)}"

    def get_recommended_models(self) -> list[dict[str, Any]]:
        """Get list of recommended embedding models."""
        models = []
        for model in self.RECOMMENDED_MODELS:
            model_info = model.copy()
            model_info["installed"] = self.is_model_downloaded(model["name"])
            models.append(model_info)
        return models

    def get_model_info(self, model_name: str) -> dict[str, Any] | None:
        """Get info about a specific model."""
        for model in self.RECOMMENDED_MODELS:
            if model["name"] == model_name:
                return model
        return None


def validate_models_config(llm_model: str, embed_model: str, ollama_host: str) -> dict[str, Any]:
    """
    Validate model configuration and return status.

    Returns dict with:
        - valid: bool
        - llm_ready: bool
        - embedding_ready: bool
        - messages: list of status messages
    """
    result = {
        "valid": False,
        "llm_ready": False,
        "embedding_ready": False,
        "ollama_running": False,
        "messages": []
    }

    # Check Ollama
    ollama_mgr = OllamaManager(ollama_host)
    if not ollama_mgr.is_ollama_running():
        result["messages"].append("❌ Ollama is not running. Start it with: ollama serve")
        return result

    result["ollama_running"] = True
    result["messages"].append("✅ Ollama is running")

    # Check LLM model
    if ollama_mgr.is_model_installed(llm_model):
        result["llm_ready"] = True
        result["messages"].append(f"✅ LLM model '{llm_model}' is installed")
    else:
        result["messages"].append(f"❌ LLM model '{llm_model}' is not installed")

    # Check embedding model
    embed_mgr = EmbeddingManager()
    if embed_mgr.is_model_downloaded(embed_model):
        result["embedding_ready"] = True
        result["messages"].append(f"✅ Embedding model '{embed_model}' is ready")
    else:
        result["messages"].append(f"❌ Embedding model '{embed_model}' needs to be downloaded")

    result["valid"] = result["llm_ready"] and result["embedding_ready"]
    return result