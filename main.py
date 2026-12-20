# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  main.py
#  Application entry point.
#  Runs pre-flight checks (Ollama + models), then launches the Streamlit UI as a
#  subprocess. The UI (ui/app.py) is what actually runs the initial index and
#  starts the background file watcher.
#
#  Usage:
#      python main.py
#  or:
#      streamlit run ui/app.py   (skips pre-flight checks)
# ─────────────────────────────────────────

import subprocess
import sys
import signal
import time
import os
from pathlib import Path

from utils.paths import data_path, env_file, load_env

# Load .env before anything else
load_env()

from utils.logger import setup_logger, get_logger
from utils.model_manager import OllamaManager, EmbeddingManager

setup_logger()
log = get_logger(__name__)


def check_ollama() -> bool:
    """
    Verify Ollama is reachable before starting.
    Gives a clear error instead of a cryptic connection failure later.
    """
    import urllib.request

    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    try:
        with urllib.request.urlopen(host, timeout=3) as resp:
            body = resp.read().decode()
            if "Ollama is running" in body:
                log.info(f"Ollama reachable at {host}")
                return True
    except Exception as e:
        log.error(
            f"Cannot reach Ollama at {host}.\n"
            f"  Make sure Ollama is installed and running.\n"
            f"  Start it with: ollama serve\n"
            f"  Error: {e}"
        )
    return False


def check_models() -> tuple[bool, dict]:
    """
    Check if required models are available.
    Returns (ready, status_dict).
    """
    import yaml

    # Load config to get default models
    config_path = Path(__file__).resolve().parent / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
    else:
        cfg = {}

    llm_model = os.getenv("OLLAMA_MODEL", cfg.get("llm", {}).get("model", "qwen2.5:7b"))
    embed_model = os.getenv("EMBED_MODEL", cfg.get("embedding", {}).get("model", "all-MiniLM-L6-v2"))

    ollama_mgr = OllamaManager()
    embed_mgr = EmbeddingManager()

    status = {
        "llm_model": llm_model,
        "embed_model": embed_model,
        "llm_ready": False,
        "embed_ready": False,
    }

    if ollama_mgr.is_ollama_running():
        status["llm_ready"] = ollama_mgr.is_model_installed(llm_model)

    status["embed_ready"] = embed_mgr.is_model_downloaded(embed_model)

    ready = status["llm_ready"] and status["embed_ready"]
    return ready, status


def install_models_interactive():
    """
    Interactive CLI mode for installing models before starting.
    """
    from utils.model_manager import OllamaManager, EmbeddingManager
    import yaml

    print("\n" + "=" * 60)
    print("  Memex Model Setup")
    print("=" * 60)

    # Load current config
    config_path = Path(__file__).resolve().parent / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
    else:
        cfg = {}

    default_llm = cfg.get("llm", {}).get("model", "qwen2.5:7b")
    default_embed = cfg.get("embedding", {}).get("model", "all-MiniLM-L6-v2")

    ollama_mgr = OllamaManager()
    embed_mgr = EmbeddingManager()

    # Check Ollama
    print("\n📡 Checking Ollama...")
    if not ollama_mgr.is_ollama_running():
        print("❌ Ollama is not running!")
        print("   Please start it with: ollama serve")
        return False
    print("✅ Ollama is running")

    # Check/Install LLM
    print(f"\n🤖 LLM Model (default: {default_llm}):")
    llm_model = input(f"   Enter model name [{default_llm}]: ").strip() or default_llm

    if ollama_mgr.is_model_installed(llm_model):
        print(f"✅ Model '{llm_model}' is already installed")
    else:
        print(f"⬇️  Model '{llm_model}' needs to be installed")
        install = input("   Install now? [Y/n]: ").strip().lower() != "n"

        if install:
            print(f"   Downloading {llm_model}... (this may take a few minutes)")
            success, msg = ollama_mgr.pull_model(llm_model, lambda m: print(f"      {m}"))
            if success:
                print(f"   ✅ {msg}")
            else:
                print(f"   ❌ {msg}")
                return False
        else:
            print("   Skipped. Cannot continue without LLM model.")
            return False

    # Check/Install Embedding
    print(f"\n📊 Embedding Model (default: {default_embed}):")
    embed_model = input(f"   Enter model name [{default_embed}]: ").strip() or default_embed

    if embed_mgr.is_model_downloaded(embed_model):
        print(f"✅ Model '{embed_model}' is already downloaded")
    else:
        print(f"⬇️  Model '{embed_model}' needs to be downloaded")
        print("   Downloading... (this may take a minute)")
        success, msg = embed_mgr.download_model(embed_model, lambda m: print(f"      {m}"))
        if success:
            print(f"   ✅ {msg}")
        else:
            print(f"   ❌ {msg}")
            return False

    # Save to .env (never touch config.yaml — yaml.dump strips all comments)
    print("\n💾 Saving configuration...")
    os.environ["OLLAMA_MODEL"] = llm_model
    os.environ["EMBED_MODEL"] = embed_model

    env_path = env_file()
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updated: dict[str, bool] = {}
    new_lines = []
    for line in lines:
        if line.startswith("OLLAMA_MODEL="):
            new_lines.append(f"OLLAMA_MODEL={llm_model}")
            updated["OLLAMA_MODEL"] = True
        elif line.startswith("EMBED_MODEL="):
            new_lines.append(f"EMBED_MODEL={embed_model}")
            updated["EMBED_MODEL"] = True
        else:
            new_lines.append(line)
    if "OLLAMA_MODEL" not in updated:
        new_lines.append(f"OLLAMA_MODEL={llm_model}")
    if "EMBED_MODEL" not in updated:
        new_lines.append(f"EMBED_MODEL={embed_model}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    print("✅ Configuration saved!")
    return True


def check_data_dirs() -> None:
    """Create data directories if they don't exist."""
    import yaml
    config_path = Path(__file__).resolve().parent / "config.yaml"
    project_root = config_path.parent
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        cfg = data.get("storage", {}) if data else {}
    else:
        cfg = {}

    dirs = [
        project_root / data_path(cfg.get("chroma_dir",      "data/chroma")),
        project_root / data_path(cfg.get("chunk_cache_dir", "data/chunks")),
        (project_root / data_path(cfg.get("manifest_db",    "data/manifest.db"))).parent,
    ]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        log.debug(f"Ensured directory: {d}")


def launch_streamlit() -> subprocess.Popen:
    """
    Launch Streamlit as a subprocess.
    Returns the process so we can terminate it on shutdown.
    """
    cmd = [
        sys.executable, "-m", "streamlit", "run",
        "ui/app.py",
        "--server.headless", "true",
        "--server.port", "8501",
        "--browser.gatherUsageStats", "false",
    ]

    log.info("Launching Streamlit on http://localhost:8501")

    # Run from the project root: that's where Streamlit looks for
    # .streamlit/config.toml, which keeps the UI off the network.
    process = subprocess.Popen(
        cmd,
        cwd=Path(__file__).resolve().parent,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    return process


def doctor() -> int:
    """
    Print the system check for this computer — what the installer checks —
    and return 1 if anything stops Memex from running, else 0.
    """
    from utils import system_check
    from utils.paths import PROJECT_ROOT, memex_home

    checks = system_check.run_checks(memex_home() or PROJECT_ROOT)
    gpu = system_check.best_gpu(system_check.detect_gpus())
    tier = system_check.choose_tier(gpu.memory_mb) if gpu else None
    print(system_check.format_report(checks, tier))
    return 1 if system_check.blocked(checks) else 0


def main(argv: list[str] | None = None) -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Memex — personal AI second brain")
    parser.add_argument("--doctor", action="store_true",
                        help="check this computer can run Memex, then exit")
    args = parser.parse_args(argv)
    if args.doctor:
        sys.exit(doctor())

    log.info("=" * 50)
    log.info("  Memex — Personal AI Second Brain")
    log.info("=" * 50)

    # 1. Pre-flight checks
    log.info("Running pre-flight checks...")

    if not check_ollama():
        log.error("Ollama is not running. Please start it and try again.")
        sys.exit(1)

    # 2. Check models (CLI interactive mode if needed)
    models_ready, status = check_models()
    if not models_ready:
        log.warning("Models not configured. Starting interactive setup...")
        print("\n")
        print("-" * 50)
        print("Some models are missing or not configured.")
        print("Let's set them up now (or you can use the web UI).")
        print("-" * 50)

        if not install_models_interactive():
            log.error("Model setup failed. Please configure models via web UI:")
            log.error("  streamlit run ui/app.py")
            sys.exit(1)

        # Re-check
        models_ready, status = check_models()
        if not models_ready:
            log.error("Model check still failing after setup.")
            sys.exit(1)

    log.info(f"Using LLM model: {status['llm_model']}")
    log.info(f"Using embedding model: {status['embed_model']}")

    check_data_dirs()

    # 3. Launch Streamlit
    streamlit_proc = launch_streamlit()

    # 4. Graceful shutdown on Ctrl+C or SIGTERM
    def shutdown(signum, frame):
        log.info("Shutting down Memex...")
        streamlit_proc.terminate()
        try:
            streamlit_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            streamlit_proc.kill()
        log.info("Memex stopped.")
        sys.exit(0)

    signal.signal(signal.SIGINT,  shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    log.info("Memex is running → http://localhost:8501")
    log.info("Press Ctrl+C to stop.")

    # 5. Keep alive — wait for Streamlit process to exit
    try:
        while True:
            ret = streamlit_proc.poll()
            if ret is not None:
                log.warning(f"Streamlit exited with code {ret}")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown(None, None)


if __name__ == "__main__":
    main()
