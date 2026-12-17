# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/model_setup.py
#  First-run model selection page.
# ─────────────────────────────────────────

import os
from pathlib import Path

import streamlit as st

from ui.components import BRAIN_IMG
from utils.model_manager import OllamaManager, EmbeddingManager, validate_models_config
from utils.logger import get_logger

log = get_logger(__name__)


def render_model_setup(callback_on_complete=None) -> bool:
    """Render model setup page. Returns True when models are ready.

    CSS is already injected by app.py right after set_page_config, so this page
    doesn't re-inject it — doing so emitted a second <style> block on every run.
    """
    # Hero
    st.markdown(
        f"""
        <div class="memex-setup-hero">
            <div class="memex-setup-mark">{BRAIN_IMG}</div>
            <div class="memex-setup-title">Welcome to Memex</div>
            <div class="memex-setup-sub">
                Choose your AI models to get started.<br/>
                Everything runs locally — nothing leaves your machine.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Ollama check
    ollama_mgr = OllamaManager()
    if not ollama_mgr.is_ollama_running():
        st.error(
            "**Ollama is not running.**  \n"
            "Start it with `ollama serve` in your terminal, then refresh this page.",
            icon="⚠️",
        )
        st.stop()
        return False

    st.success("Ollama is running")
    st.markdown("<br/>", unsafe_allow_html=True)

    # Two-column layout for model selection
    col_llm, col_embed = st.columns(2, gap="large")

    with col_llm:
        st.markdown(
            """
            <div class="memex-step">
                <div class="memex-step-num">Step 01</div>
                <div class="memex-step-title">Language model</div>
                <div class="memex-step-sub">Generates answers from your files</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        _render_llm_picker(ollama_mgr)

    with col_embed:
        st.markdown(
            """
            <div class="memex-step">
                <div class="memex-step-num">Step 02</div>
                <div class="memex-step-title">Embedding model</div>
                <div class="memex-step-sub">Converts your files into searchable vectors</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        embed_mgr = EmbeddingManager()
        _render_embed_picker(embed_mgr)

    # Launch button
    llm_ready   = st.session_state.get("llm_selected", False)
    embed_ready = st.session_state.get("embedding_selected", False)

    st.markdown("<br/>", unsafe_allow_html=True)

    if llm_ready and embed_ready:
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            if st.button(
                "Launch Index →",
                type="primary",
                use_container_width=True,
            ):
                st.session_state["launch_index_requested"] = True
                if callback_on_complete:
                    callback_on_complete()
                st.rerun()
        return st.session_state.get("launch_index_requested", False)
    else:
        st.markdown(
            '<div class="memex-hint">'
            'Select and confirm both models above to continue'
            '</div>',
            unsafe_allow_html=True,
        )
        return False


def _preselect(key: str, options: list[tuple], wanted: str) -> None:
    """
    Start the selectbox `key` on the model named `wanted`.

    Left alone, a selectbox starts on its first option, which is whichever model
    happens to be listed first rather than the one in use. Seeds session state
    instead of passing `index`: the index would change as the user picks, and
    Streamlit resets a widget whose arguments change. Also re-seeds when the
    current pick has left the list (a model's label changes once it's installed).
    """
    if st.session_state.get(key) in options:
        return
    target = wanted.lower()
    for option in options:
        # Ollama lowercases tags, and a bare "llama3" means "llama3:<tag>".
        name = option[1].lower()
        if name == target or name.startswith(f"{target}:"):
            st.session_state[key] = option
            return


def _render_llm_picker(ollama_mgr: OllamaManager) -> None:
    installed    = ollama_mgr.list_installed_models()
    recommended  = ollama_mgr.get_recommended_models()

    if installed:
        with st.expander(f"{len(installed)} model(s) installed", expanded=False):
            for m in installed:
                st.caption(f"`{m.name}` — {m.size}")

    # Track recommended names so installed ones can be starred
    rec_names = {m["name"] for m in recommended}

    options = []

    # 1. All installed models (always shown, regardless of recommended list)
    for m in installed:
        rec_mark = "⭐ " if m.name in rec_names else ""
        label = f"✓ {rec_mark}{m.name} ({m.size})"
        options.append((label, m.name))

    # 2. Recommended models that are NOT installed yet
    for model in recommended:
        already_listed = any(
            inst.name == model["name"] or inst.name.startswith(model["name"].split(":")[0] + ":")
            for inst in installed
        )
        if not already_listed:
            rec_mark = "⭐ " if model["recommended"] else ""
            label = f"{rec_mark}{model['name']} ({model['size']})"
            options.append((label, model["name"]))

    # 3. The model in use, if it's neither installed nor recommended
    current = get_selected_models()[0]
    if not ollama_mgr.is_model_installed(current) and current not in [o[1] for o in options]:
        options.append((current, current))

    options.append(("+ Custom model", "custom"))

    _preselect("llm_select", options, current)
    selected       = st.selectbox("Model", options, format_func=lambda x: x[0], key="llm_select")
    selected_model = selected[1] if selected else None

    if selected_model == "custom":
        selected_model = st.text_input("Model name", placeholder="e.g. llama3:latest", key="llm_custom")

    if not selected_model or selected_model == "custom":
        return

    is_installed = ollama_mgr.is_model_installed(selected_model)

    if is_installed:
        st.success(f"`{selected_model}` is ready", )
        st.session_state["llm_selected"] = True
        st.session_state["llm_model"]    = selected_model
    else:
        size = next((m["size"] for m in recommended if m["name"] == selected_model), "")
        st.warning(f"Not installed — {size}", icon="⬇")
        if st.button("Install model", key="btn_llm_install", type="primary"):
            bar = st.empty()
            success, msg = ollama_mgr.pull_model(
                selected_model,
                lambda m: bar.caption(f"⬇ {m}"),
            )
            if success:
                st.session_state["llm_selected"] = True
                st.session_state["llm_model"]    = selected_model
                st.rerun()
            else:
                st.error(msg)


def _render_embed_picker(embed_mgr: EmbeddingManager) -> None:
    models  = embed_mgr.get_recommended_models()
    options = []
    for m in models:
        mark     = "✓ " if m["installed"] else ""
        rec_mark = "⭐ " if m["recommended"] else ""
        label    = f"{mark}{rec_mark}{m['name']}"
        options.append((label, m["name"], m["installed"]))

    current = get_selected_models()[1]
    if current not in [o[1] for o in options]:
        installed = embed_mgr.is_model_downloaded(current)
        options.append((f"{'✓ ' if installed else ''}{current}", current, installed))

    _preselect("embed_select", options, current)
    selected = st.selectbox("Model", options, format_func=lambda x: x[0], key="embed_select")

    if not selected:
        return

    selected_model = selected[1]
    is_installed   = selected[2]

    if is_installed:
        info = embed_mgr.get_model_info(selected_model) or {}
        dim  = info.get("dimensions", "?")
        st.success(f"`{selected_model}` · {dim} dim", )
        st.session_state["embedding_selected"] = True
        st.session_state["embedding_model"]    = selected_model
    else:
        info = embed_mgr.get_model_info(selected_model) or {}
        st.warning(f"Needs download · {info.get('dimensions','?')} dim", icon="⬇")
        if st.button("Download model", key="btn_embed_dl", type="primary"):
            bar = st.empty()
            success, msg = embed_mgr.download_model(
                selected_model,
                lambda m: bar.caption(f"⬇ {m}"),
            )
            if success:
                st.session_state["embedding_selected"] = True
                st.session_state["embedding_model"]    = selected_model
                st.rerun()
            else:
                st.error(msg)


def save_model_config(llm_model: str, embed_model: str) -> None:
    """Persist selected models to .env only — never touches config.yaml."""
    os.environ["OLLAMA_MODEL"] = llm_model
    os.environ["EMBED_MODEL"]  = embed_model

    env_path = Path(__file__).resolve().parents[1] / ".env"
    lines    = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updated  = {}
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
    log.info(f"Saved to .env — LLM={llm_model} Embed={embed_model}")


def check_models_configured() -> bool:
    return (
        st.session_state.get("llm_selected", False) and
        st.session_state.get("embedding_selected", False)
    )


def saved_models_ready() -> bool:
    """
    Whether setup can be skipped: the user has chosen models before (launching
    saves them to .env) and both can be used right now.
    """
    llm, embed = os.getenv("OLLAMA_MODEL"), os.getenv("EMBED_MODEL")
    if not (llm and embed):
        return False
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    return validate_models_config(llm, embed, host)["valid"]


def configured_models() -> tuple[str, str]:
    """
    The (LLM, embedding) models named by .env, else config.yaml — the same
    resolution order the Embedder and Summarizer use.
    """
    import yaml
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    llm   = os.getenv("OLLAMA_MODEL") or cfg.get("llm", {}).get("model") or "qwen3:14b"
    embed = os.getenv("EMBED_MODEL") or cfg.get("embedding", {}).get("model") or "BAAI/bge-m3"
    return llm, embed


def get_selected_models() -> tuple[str, str]:
    """
    The models chosen this session, falling back to the configured ones.

    The fallback must never be a hard-coded model. The existing index was built
    by the configured embedder, and loading one with a different vector size
    makes startup reset the vector store — a session that reached this point
    without choosing (one that bypassed setup) once wiped a 43k-chunk index by
    silently falling back to all-MiniLM-L6-v2.
    """
    configured_llm, configured_embed = configured_models()
    llm   = st.session_state.get("llm_model", configured_llm)
    embed = st.session_state.get("embedding_model", configured_embed)
    return llm, embed