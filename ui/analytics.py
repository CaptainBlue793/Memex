# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/analytics.py
#  The Analytics page: index growth, query latency, and retrieval quality
#  over time. Data shaping lives at the top as plain functions (unit-tested);
#  the Streamlit/Altair rendering sits below them.
# ─────────────────────────────────────────

import json
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from storage.manifest import Manifest
from storage.vector_store import VectorStore
from ui.styles import css_token

EVAL_RESULTS_DIR = Path(__file__).resolve().parents[1] / "eval" / "results"

# Past this many points, per-point markers turn a line into a smear.
_MAX_MARKED_POINTS = 60

# Question numbers start at 1, not 0, and the padding keeps the first and last
# markers from being clipped in half at the plot edge.
_QUESTION_SCALE = alt.Scale(zero=False, padding=14)


# ── Data shaping ───────────────────────────

def _to_local(timestamps: pd.Series) -> pd.Series:
    """UTC ISO-8601 strings from the manifest → naive local datetimes for axes."""
    local_tz = datetime.now().astimezone().tzinfo
    return pd.to_datetime(timestamps, utc=True).dt.tz_convert(local_tz).dt.tz_localize(None)


def growth_frame(rows: list[dict]) -> pd.DataFrame:
    """Per-day additions from Manifest.index_growth(), plus running totals."""
    df = pd.DataFrame(rows, columns=["day", "files", "chunks"])
    df["day"] = pd.to_datetime(df["day"])
    df["total_files"] = df["files"].cumsum()
    df["total_chunks"] = df["chunks"].cumsum()
    return df


def composition_frame(rows: list[dict], top: int = 8) -> pd.DataFrame:
    """
    Chunks per file type, the long tail folded into one "Other" bar.

    Fixed at `top` bars so a profile with forty rare extensions still reads as
    a ranking rather than a comb.
    """
    df = pd.DataFrame(rows, columns=["extension", "files", "chunks", "bytes"])
    if len(df) <= top:
        return df
    head, tail = df.iloc[:top], df.iloc[top:]
    other = pd.DataFrame([{
        "extension": f"Other ({len(tail)} Types)",
        "files": tail["files"].sum(),
        "chunks": tail["chunks"].sum(),
        "bytes": tail["bytes"].sum(),
    }])
    return pd.concat([head, other], ignore_index=True)


_QUERY_COLUMNS = [
    "id", "asked_at", "intent", "latency_s", "first_token_s", "retrieval_s",
    "chunks_used", "top_score", "filtered", "model",
]


def query_frame(rows: list[dict]) -> pd.DataFrame:
    """
    Manifest.query_log() rows that searched the user's files, numbered in order
    and with local timestamps.

    Greetings and index-stat questions never retrieve, so their near-zero
    latencies would only drag the percentiles down. The columns are fixed, so
    an empty log still yields a frame the charts can filter on.
    """
    df = pd.DataFrame(rows, columns=_QUERY_COLUMNS)
    df = df[df["intent"] == "content"].reset_index(drop=True)
    df["asked_at"] = _to_local(df["asked_at"])
    df.insert(0, "n", range(1, len(df) + 1))
    return df


def latency_summary(df: pd.DataFrame) -> dict:
    """Median and 90th-percentile latency over the questions in a query_frame()."""
    if df.empty:
        return {"count": 0, "p50": None, "p90": None, "first_token_p50": None}
    first_token = df["first_token_s"].dropna()
    return {
        "count": len(df),
        "p50": float(df["latency_s"].median()),
        "p90": float(df["latency_s"].quantile(0.9)),
        "first_token_p50": float(first_token.median()) if not first_token.empty else None,
    }


def load_eval_history(results_dir: Path = EVAL_RESULTS_DIR) -> pd.DataFrame:
    """
    Aggregate scores from every saved eval run, oldest first.

    The run time comes from the filename run_eval.py writes
    (eval_YYYYmmdd_HHMMSS.json); files that don't match, or don't parse, are
    skipped rather than breaking the page. `n_cases` is carried along because a
    score is only comparable to another run over the same golden set.
    """
    records = []
    for path in sorted(results_dir.glob("eval_*.json")):
        try:
            run_at = datetime.strptime(path.stem, "eval_%Y%m%d_%H%M%S")
            aggregate = json.loads(path.read_text(encoding="utf-8"))["aggregate"]
            records.append({
                "run_at": run_at,
                "n_cases": int(aggregate["n_cases"]),
                "hit@1": float(aggregate["hit@1"]),
                "mrr": float(aggregate["mrr"]),
            })
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            continue
    return pd.DataFrame(records, columns=["run_at", "n_cases", "hit@1", "mrr"])


# ── Chart styling ──────────────────────────

def _style(chart: alt.TopLevelMixin, height: int = 240) -> alt.TopLevelMixin:
    """Recessive axes and grid in the Memex ink tokens, on a transparent ground."""
    muted, border = css_token("text-muted"), css_token("border")
    font = "Inter, 'Segoe UI', system-ui, sans-serif"
    return (
        chart.properties(height=height, background="transparent")
        .configure_view(strokeWidth=0)
        .configure_axis(
            labelColor=muted, titleColor=muted, labelFont=font, titleFont=font,
            gridColor=border, domainColor=css_token("border-strong"),
            tickColor=border, labelFontSize=11, titleFontSize=11,
            titleFontWeight="normal",
        )
        .configure_legend(
            labelColor=css_token("text-dim"), titleColor=muted, labelFont=font,
            orient="top", title=None, symbolStrokeWidth=2,
        )
    )


def _series_scale(names: list[str]) -> alt.Scale:
    """Pin each series name to its slot so a colour follows the series, not its rank."""
    return alt.Scale(domain=names, range=[css_token("series-1"), css_token("series-2")])


def _hover_rule(x: str, tooltip: list, data: pd.DataFrame | None = None) -> list:
    """
    Crosshair layers for a line chart: a rule that snaps to the nearest x, plus
    invisible wide points that carry the tooltip — a 2px line is too thin to
    hover on its own.
    """
    nearest = alt.selection_point(on="pointerover", nearest=True, fields=[x.split(":")[0]], empty=False)
    base = alt.Chart(data) if data is not None else alt.Chart()
    targets = base.mark_point(size=400, opacity=0).encode(x=x, tooltip=tooltip).add_params(nearest)
    rule = base.mark_rule(color=css_token("border-strong"), strokeWidth=1).encode(x=x).transform_filter(nearest)
    return [targets, rule]


def _empty(message: str) -> None:
    st.markdown(f'<div class="memex-chart-empty">{message}</div>', unsafe_allow_html=True)


def _chart_title(text: str) -> None:
    st.markdown(f'<div class="memex-chart-title">{text}</div>', unsafe_allow_html=True)


def _stat(label: str, value: str, sub: str = "") -> str:
    sub_html = f'<div class="memex-stat-sub">{sub}</div>' if sub else ""
    return (
        f'<div class="memex-stat"><div class="memex-stat-label">{label}</div>'
        f'<div class="memex-stat-value">{value}</div>{sub_html}</div>'
    )


def _section(title: str, note: str) -> None:
    st.markdown(
        f'<div class="memex-page-section">{title}</div>'
        f'<div class="memex-page-note">{note}</div>',
        unsafe_allow_html=True,
    )


# ── Charts ─────────────────────────────────

def _growth_chart(df: pd.DataFrame) -> alt.TopLevelMixin:
    x = alt.X("day:T", title=None, axis=alt.Axis(format="%b %d", tickCount=6))
    tooltip = [
        alt.Tooltip("day:T", title="Day", format="%b %d, %Y"),
        alt.Tooltip("files:Q", title="Files Added", format=","),
        alt.Tooltip("total_files:Q", title="Total Files", format=","),
        alt.Tooltip("total_chunks:Q", title="Total Chunks", format=","),
    ]
    y = alt.Y("total_chunks:Q", title="Chunks", axis=alt.Axis(format="~s"))
    series = css_token("series-1")
    area = alt.Chart().mark_area(color=series, opacity=0.14, interpolate="step-after").encode(x=x, y=y)
    line = alt.Chart().mark_line(color=series, strokeWidth=2, interpolate="step-after").encode(x=x, y=y)
    layers = [area, line]
    if len(df) == 1:
        # A line needs two points: on the first day there is nothing to draw.
        layers.append(alt.Chart().mark_point(color=series, size=90, filled=True, opacity=1).encode(x=x, y=y))
    return _style(alt.layer(*layers, *_hover_rule("day:T", tooltip), data=df))


def _composition_chart(df: pd.DataFrame) -> alt.TopLevelMixin:
    bars = alt.Chart(df).mark_bar(
        color=css_token("series-1"), cornerRadiusEnd=4, height={"band": 0.72},
    ).encode(
        x=alt.X("chunks:Q", title="Chunks", axis=alt.Axis(format="~s")),
        y=alt.Y("extension:N", title=None, sort=None),
        tooltip=[
            alt.Tooltip("extension:N", title="Type"),
            alt.Tooltip("files:Q", title="Files", format=","),
            alt.Tooltip("chunks:Q", title="Chunks", format=","),
        ],
    )
    return _style(bars, height=max(160, 30 * len(df)))


def _latency_chart(df: pd.DataFrame) -> alt.TopLevelMixin:
    names = ["Full Answer", "First Token"]
    long = df.melt(
        id_vars=["n", "asked_at", "chunks_used"],
        value_vars=["latency_s", "first_token_s"],
        var_name="series", value_name="seconds",
    ).dropna(subset=["seconds"])
    long["series"] = long["series"].map({"latency_s": names[0], "first_token_s": names[1]})

    colour = alt.Color("series:N", scale=_series_scale(names), legend=alt.Legend())
    x = alt.X("n:Q", title="Question", scale=_QUESTION_SCALE, axis=alt.Axis(tickMinStep=1, format="d"))
    y = alt.Y("seconds:Q", title="Seconds")
    lines = alt.Chart().mark_line(strokeWidth=2).encode(x=x, y=y, color=colour)
    layers = [lines]
    if len(df) <= _MAX_MARKED_POINTS:
        layers.append(alt.Chart().mark_point(size=64, filled=True, opacity=1).encode(x=x, y=y, color=colour))

    # Direct labels at each line's last point, in text ink — the colour is
    # carried by the mark beside it, and the legend backs both up.
    last = long.sort_values("n").groupby("series").tail(1)
    labels = alt.Chart(last).mark_text(
        align="left", dx=8, fontSize=11, color=css_token("text-dim"),
    ).encode(x=x, y=y, text="series:N")

    tooltip = [
        alt.Tooltip("n:Q", title="Question"),
        alt.Tooltip("asked_at:T", title="Asked", format="%b %d, %H:%M"),
        alt.Tooltip("latency_s:Q", title="Full Answer (s)", format=".2f"),
        alt.Tooltip("first_token_s:Q", title="First Token (s)", format=".2f"),
        alt.Tooltip("chunks_used:Q", title="Chunks"),
    ]
    hover = _hover_rule("n:Q", tooltip, data=df)
    chart = _style(alt.layer(*layers, data=long) + labels + alt.layer(*hover))
    # The end labels run past the plot; without this the panel's edge clips them.
    return chart.properties(padding={"right": 24})


def _eval_chart(df: pd.DataFrame) -> alt.TopLevelMixin:
    names = ["Hit@1", "MRR"]
    long = df.melt(
        id_vars=["run_at", "n_cases"], value_vars=["hit@1", "mrr"],
        var_name="metric", value_name="score",
    )
    long["metric"] = long["metric"].map({"hit@1": names[0], "mrr": names[1]})
    # Evaluate-tweak-evaluate means runs arrive minutes apart and then not for
    # weeks; on a time axis those land on the same pixel. One evenly spaced slot
    # per run keeps each readable — the label still says when it happened.
    long["run"] = long["run_at"].dt.strftime("%b %d %H:%M")

    colour = alt.Color("metric:N", scale=_series_scale(names), legend=alt.Legend())
    x = alt.X("run:O", title=None, sort=list(df["run_at"].dt.strftime("%b %d %H:%M")),
              scale=alt.Scale(padding=0.5), axis=alt.Axis(labelAngle=0))
    y = alt.Y("score:Q", title=None, scale=alt.Scale(domain=[0, 1.02]),
              axis=alt.Axis(format="%", values=[0, 0.2, 0.4, 0.6, 0.8, 1]))
    tooltip = [
        alt.Tooltip("run_at:T", title="Run", format="%b %d, %H:%M"),
        alt.Tooltip("metric:N", title="Metric"),
        alt.Tooltip("score:Q", title="Score", format=".1%"),
        alt.Tooltip("n_cases:Q", title="Golden Questions"),
    ]
    # `detail` splits each line by golden-set size, so a run over the 8-question
    # set is never joined to one over the 42-question set as if it were a trend.
    base = alt.Chart(long).encode(x=x, y=y, color=colour, detail="n_cases:N")
    lines = base.mark_line(strokeWidth=2)
    # Hit@1 and MRR are often equal (both 100%), so the second series is drawn
    # smaller with a ring in the page colour: the first stays visible around it.
    hit = base.mark_point(size=110, filled=True, opacity=1).encode(tooltip=tooltip) \
        .transform_filter(alt.datum.metric == names[0])
    mrr = base.mark_point(size=50, filled=True, opacity=1, stroke=css_token("bg"), strokeWidth=2) \
        .encode(tooltip=tooltip).transform_filter(alt.datum.metric == names[1])
    return _style(lines + hit + mrr)


def _score_chart(df: pd.DataFrame) -> alt.TopLevelMixin:
    scored = df.dropna(subset=["top_score"]).copy()
    window = min(10, len(scored))
    scored["rolling"] = scored["top_score"].rolling(window, min_periods=1).median()
    series = css_token("series-1")
    x = alt.X("n:Q", title="Question", scale=_QUESTION_SCALE, axis=alt.Axis(tickMinStep=1, format="d"))
    y = alt.Scale(domain=[0, 1.02])
    points = alt.Chart(scored).mark_point(size=64, filled=True, color=series, opacity=0.6).encode(
        x=x,
        y=alt.Y("top_score:Q", title=None, scale=y, axis=alt.Axis(format="%")),
        tooltip=[
            alt.Tooltip("n:Q", title="Question"),
            alt.Tooltip("asked_at:T", title="Asked", format="%b %d, %H:%M"),
            alt.Tooltip("top_score:Q", title="Best Match", format=".0%"),
            alt.Tooltip("rolling:Q", title=f"Median Of Last {window}", format=".0%"),
        ],
    )
    trend = alt.Chart(scored).mark_line(color=series, strokeWidth=2).encode(
        x=x, y=alt.Y("rolling:Q", scale=y),
    )
    return _style(points + trend)


# ── Page ───────────────────────────────────

# Headings of the data tables, which otherwise show the raw column names.
_COLUMN_TITLES = {
    "extension": "File Type", "files": "Files", "chunks": "Chunks", "bytes": "Bytes",
    "started_at": "Started At", "trigger": "Trigger", "status": "Status",
    "files_scanned": "Files Scanned", "files_indexed": "Files Indexed",
    "files_skipped": "Files Skipped", "files_failed": "Files Failed",
    "n": "Question", "asked_at": "Asked At", "latency_s": "Full Answer (s)",
    "first_token_s": "First Token (s)", "retrieval_s": "Retrieval (s)",
    "chunks_used": "Chunks Used", "top_score": "Best Match", "filtered": "Filtered",
    "model": "Model", "run_at": "Run At", "n_cases": "Golden Questions",
    "hit@1": "Hit@1", "mrr": "MRR",
}


def _table(df: pd.DataFrame) -> None:
    st.dataframe(df.rename(columns=_COLUMN_TITLES), hide_index=True, use_container_width=True)


def _format_seconds(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}s"


def render_analytics(manifest: Manifest, vector_store: VectorStore) -> None:
    """
    Draw the Analytics tab where it's called (the left panel).

    The panel is too narrow for charts side by side, so every chart takes
    the full width, one under another. The tab's name is its heading.
    """
    stats = manifest.stats()
    queries = query_frame(manifest.query_log())
    latency = latency_summary(queries)
    evals = load_eval_history()

    latest_eval = evals.iloc[-1] if not evals.empty else None
    tiles = [
        _stat("Searchable Files", f"{stats['total_files']:,}"),
        _stat("Chunks", f"{vector_store.count():,}"),
        _stat("Questions Answered", f"{latency['count']:,}"),
        _stat("Median Answer", _format_seconds(latency["p50"]),
              f"P90 {_format_seconds(latency['p90'])} · First Token "
              f"{_format_seconds(latency['first_token_p50'])}" if latency["count"] else ""),
        _stat("Eval Hit@1",
              "—" if latest_eval is None else f"{latest_eval['hit@1']:.1%}",
              "" if latest_eval is None
              else f"MRR {latest_eval['mrr']:.3f} · {int(latest_eval['n_cases'])} Questions"),
    ]
    st.markdown(f'<div class="memex-stat-grid">{"".join(tiles)}</div>', unsafe_allow_html=True)

    # ── Index ──
    _section("Index Growth", "Searchable chunks by the day each file was first indexed.")
    growth = growth_frame(manifest.index_growth())
    composition = composition_frame(manifest.index_composition())
    _chart_title("Total Chunks")
    if growth.empty:
        _empty("Nothing indexed yet")
    else:
        st.altair_chart(_growth_chart(growth), use_container_width=True, theme=None)
    _chart_title("Chunks By File Type")
    if composition.empty:
        _empty("Nothing indexed yet")
    else:
        st.altair_chart(_composition_chart(composition), use_container_width=True, theme=None)

    runs = pd.DataFrame(manifest.index_runs(limit=20))
    with st.expander("Index Data"):
        _table(composition)
        if not runs.empty:
            runs["started_at"] = _to_local(runs["started_at"])
            _table(runs[["started_at", "trigger", "status", "files_scanned",
                         "files_indexed", "files_skipped", "files_failed"]].iloc[::-1])

    # ── Latency ──
    _section(
        "Query Latency",
        "Per question that searched your files: time to the first streamed token "
        "and to the finished answer.",
    )
    if len(queries) < 2:
        _empty("Ask a couple of questions in the chat and their timings appear here")
    else:
        st.altair_chart(_latency_chart(queries), use_container_width=True, theme=None)

    # ── Quality ──
    _section(
        "Retrieval Quality",
        "First: offline scores from <code>python eval/run_eval.py</code> against the golden "
        "question set — the real measure. Then: the re-ranker's confidence in its best "
        "chunk for each live question — a proxy, since live questions have no answer key.",
    )
    _chart_title("Eval Runs")
    if evals.empty:
        _empty("No eval runs saved yet — run <code>python eval/run_eval.py</code>")
    else:
        st.altair_chart(_eval_chart(evals), use_container_width=True, theme=None)
    _chart_title("Best-Match Score Per Question")
    if queries["top_score"].dropna().empty:
        _empty("Ask a question in the chat to start this chart")
    else:
        st.altair_chart(_score_chart(queries), use_container_width=True, theme=None)

    with st.expander("Query And Eval Data"):
        if not queries.empty:
            _table(queries[["n", "asked_at", "latency_s", "first_token_s", "retrieval_s",
                            "chunks_used", "top_score", "filtered", "model"]])
        if not evals.empty:
            _table(evals)
