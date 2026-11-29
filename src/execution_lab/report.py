"""Report tables, Markdown, and figures.

The report is generated, not hand-edited. Figures use the non-interactive Agg
backend so the one-command demo works on a headless CI runner.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams.update(
    {
        "figure.dpi": 130,
        "savefig.dpi": 160,
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
    }
)


def _path(value: str | Path) -> Path:
    path = Path(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def md_table(frame: pd.DataFrame, *, floatfmt: str = ".3f", max_rows: int = 40) -> str:
    """Render a compact GitHub-flavoured Markdown table without tabulate."""
    if frame.empty:
        return "_No rows._"
    view = frame.head(max_rows).copy()
    include_index = view.index.name is not None and view.index.name not in view.columns
    if include_index:
        view = view.reset_index()
    else:
        view = view.reset_index(drop=True)
    columns = [str(c) for c in view.columns]
    lines = ["| " + " | ".join(columns) + " |"]
    lines.append("| " + " | ".join("---" for _ in columns) + " |")
    for _, row in view.iterrows():
        cells = []
        for value in row:
            if isinstance(value, (float, np.floating)):
                if np.isnan(value):
                    cells.append("—")
                else:
                    cells.append(format(float(value), floatfmt))
            elif isinstance(value, (int, np.integer)):
                cells.append(str(int(value)))
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    if len(frame) > max_rows:
        lines.append(f"\n_Showing {max_rows} of {len(frame)} rows._")
    return "\n".join(lines)


def pct(value: float, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "—"
    return f"{100.0 * value:.{digits}f}%"


def write_csv(frame: pd.DataFrame, path: str | Path) -> Path:
    path = _path(path)
    frame.to_csv(path, index=False)
    return path


def write_text(text: str, path: str | Path) -> Path:
    path = _path(path)
    path.write_text(text, encoding="utf-8")
    return path


def plot_cost_curve(frame: pd.DataFrame, path: str | Path) -> Path:
    """Expected cost vs participation for each schedule."""
    path = _path(path)
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    for schedule, group in frame.groupby("schedule", sort=False):
        group = group.sort_values("target_participation")
        ax.plot(
            group["target_participation"] * 100.0,
            group["expected_cost_bps"],
            marker="o",
            markersize=3,
            linewidth=1.4,
            label=str(schedule),
        )
    ax.set_xscale("log")
    ax.set_xlabel("Order size (% of average daily volume, log scale)")
    ax.set_ylabel("Expected cost (bps of notional)")
    ax.set_title("Cost curve: spread + commission + square-root impact")
    ax.legend(fontsize=7, ncol=2, frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_schedule_frontier(frame: pd.DataFrame, path: str | Path) -> Path:
    """Expected cost vs timing risk for the schedule menu."""
    path = _path(path)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    ax.scatter(
        frame["timing_risk_bps"],
        frame["expected_cost_bps"],
        s=38,
        color="#1f4e79",
        zorder=3,
    )
    for _, row in frame.iterrows():
        ax.annotate(
            str(row["schedule"]),
            (row["timing_risk_bps"], row["expected_cost_bps"]),
            textcoords="offset points",
            xytext=(4, 4),
            fontsize=7,
        )
    ax.set_xlabel("Timing risk (std. dev., bps of notional)")
    ax.set_ylabel("Expected cost (bps of notional)")
    ax.set_title("The execution trade-off: impact falls, timing risk rises")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_ranking_heatmap(sharpes: pd.DataFrame, path: str | Path) -> Path:
    """Strategy x cost-model net Sharpe heatmap."""
    path = _path(path)
    values = sharpes.to_numpy(dtype=float)
    fig, ax = plt.subplots(figsize=(max(6.5, 1.1 * sharpes.shape[1]), 3.6))
    image = ax.imshow(values, aspect="auto", cmap="RdYlGn")
    ax.set_xticks(np.arange(sharpes.shape[1]))
    ax.set_xticklabels(sharpes.columns, rotation=30, ha="right", fontsize=7)
    ax.set_yticks(np.arange(sharpes.shape[0]))
    ax.set_yticklabels(sharpes.index, fontsize=8)
    for i in range(values.shape[0]):
        for j in range(values.shape[1]):
            value = values[i, j]
            text = "—" if not np.isfinite(value) else f"{value:.2f}"
            ax.text(j, i, text, ha="center", va="center", fontsize=7)
    ax.set_title("Net Sharpe by strategy and cost assumption")
    fig.colorbar(image, ax=ax, shrink=0.8, label="Sharpe")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_k_sensitivity(frame: pd.DataFrame, path: str | Path) -> Path:
    """Net Sharpe vs impact coefficient for each strategy."""
    path = _path(path)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for strategy, group in frame.groupby("strategy", sort=False):
        group = group.sort_values("k")
        ax.plot(group["k"], group["sharpe"], marker="o", markersize=3, label=str(strategy))
    ax.set_xscale("log")
    ax.set_xlabel("Impact coefficient k (log scale)")
    ax.set_ylabel("Net Sharpe")
    ax.set_title("How much impact is too much?")
    ax.legend(fontsize=7, frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_aum_sensitivity(frame: pd.DataFrame, path: str | Path) -> Path:
    """Net Sharpe vs AUM for each strategy."""
    path = _path(path)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for strategy, group in frame.groupby("strategy", sort=False):
        group = group.sort_values("aum")
        ax.plot(group["aum"] / 1e6, group["sharpe"], marker="o", markersize=3, label=str(strategy))
    ax.set_xscale("log")
    ax.set_xlabel("Assets under management ($ millions, log scale)")
    ax.set_ylabel("Net Sharpe")
    ax.set_title("The capacity question: when does the ranking break?")
    ax.legend(fontsize=7, frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_spread_sensitivity(frame: pd.DataFrame, path: str | Path) -> Path:
    """Net Sharpe vs spread multiplier for each strategy.

    ``frame`` must have ``spread_multiplier``, ``strategy``, and ``sharpe``
    columns, already filtered to one cost model.
    """
    path = _path(path)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for strategy, group in frame.groupby("strategy", sort=False):
        group = group.sort_values("spread_multiplier")
        ax.plot(
            group["spread_multiplier"],
            group["sharpe"],
            marker="o",
            markersize=3,
            label=str(strategy),
        )
    ax.axvline(1.0, color="black", linewidth=0.8, linestyle="--", alpha=0.6)
    ax.set_xlabel("Spread multiplier applied to the Corwin-Schultz proxy")
    ax.set_ylabel("Net Sharpe (5-day VWAP impact)")
    ax.set_title("Does the ranking survive a different spread assumption?")
    ax.legend(fontsize=7, frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_decision_regret(frame: pd.DataFrame, path: str | Path) -> Path:
    """Worst-case and mean regret by schedule."""
    path = _path(path)
    ordered = frame.sort_values("worst_case_regret_bps", ascending=True)
    y = np.arange(len(ordered))
    fig, ax = plt.subplots(figsize=(6.4, max(3.2, 0.32 * len(ordered))))
    ax.barh(
        y,
        ordered["worst_case_regret_bps"],
        color="#b03a2e",
        alpha=0.85,
        label="worst-case regret",
    )
    ax.barh(
        y,
        ordered["mean_regret_bps"],
        color="#1f4e79",
        alpha=0.85,
        label="mean regret",
    )
    ax.set_yticks(y)
    ax.set_yticklabels(ordered["schedule"], fontsize=7)
    ax.set_xlabel("Regret versus the best schedule (bps)")
    ax.set_title("What does the wrong model cost?")
    ax.legend(fontsize=7, frameon=False)
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_decision_map(pivot: pd.DataFrame, path: str | Path) -> Path:
    """Categorical heatmap of the optimal schedule over (k, spread)."""
    path = _path(path)
    values = pivot.to_numpy()
    labels = sorted({str(value) for value in values.ravel()})
    codes = {label: i for i, label in enumerate(labels)}
    matrix = np.array([[codes[str(value)] for value in row] for row in values])
    fig, ax = plt.subplots(figsize=(max(6.0, 1.2 * pivot.shape[1]), max(3.2, 0.6 * pivot.shape[0])))
    image = ax.imshow(matrix, aspect="auto", cmap="tab10", vmin=-0.5, vmax=len(labels) - 0.5)
    ax.set_xticks(np.arange(pivot.shape[1]))
    ax.set_xticklabels([f"{float(c):g}x" for c in pivot.columns], fontsize=8)
    ax.set_yticks(np.arange(pivot.shape[0]))
    ax.set_yticklabels([f"{float(i):g}" for i in pivot.index], fontsize=8)
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            ax.text(
                j,
                i,
                str(values[i, j]).replace(";", "/"),
                ha="center",
                va="center",
                fontsize=6,
            )
    ax.set_xlabel("Spread multiplier applied to the proxy")
    ax.set_ylabel("Impact coefficient k")
    ax.set_title("Where does the optimal schedule change?")
    fig.colorbar(image, ax=ax, shrink=0.8, ticks=[])
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_risk_coverage(frame: pd.DataFrame, path: str | Path) -> Path:
    """Empirical coverage against nominal coverage for three intervals."""
    path = _path(path)
    fig, ax = plt.subplots(figsize=(5.6, 4.0))
    for method, group in frame.groupby("method", sort=False):
        group = group.sort_values("level")
        ax.plot(
            group["level"],
            group["coverage"],
            marker="o",
            markersize=4,
            label=str(method),
        )
    limits = [0.4, 1.0]
    ax.plot(limits, limits, color="black", linewidth=0.8, linestyle="--", alpha=0.6)
    ax.set_xlim(*limits)
    ax.set_ylim(*limits)
    ax.set_xlabel("Nominal coverage")
    ax.set_ylabel("Empirical coverage on the later window")
    ax.set_title("Is the execution-risk interval calibrated?")
    ax.legend(fontsize=7, frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_implementation_margin(frame: pd.DataFrame, path: str | Path) -> Path:
    """Cost drag by strategy and execution rule."""
    path = _path(path)
    view = frame.pivot(index="strategy", columns="rule", values="cost_drag_bps")
    order = ["fixed_10bps", "point", "minimax_regret", "certified"]
    columns = [c for c in order if c in view.columns] + [c for c in view.columns if c not in order]
    view = view[columns]
    x = np.arange(len(view.index))
    width = 0.8 / max(len(columns), 1)
    fig, ax = plt.subplots(figsize=(7.0, 3.8))
    for position, column in enumerate(columns):
        ax.bar(
            x + (position - (len(columns) - 1) / 2) * width,
            view[column],
            width=width,
            label=str(column),
        )
    ax.set_xticks(x)
    ax.set_xticklabels(view.index, fontsize=8)
    ax.set_ylabel("Annualised cost drag (bps)")
    ax.set_title("Implementation margin by execution rule")
    ax.legend(fontsize=7, frameon=False, ncol=2)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_cost_decomposition(frame: pd.DataFrame, path: str | Path) -> Path:
    """Stacked average cost decomposition by strategy for one model."""
    path = _path(path)
    if frame.empty:
        return path
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    bottom = np.zeros(len(frame))
    for column, label in (
        ("weighted_spread_bps", "half-spread"),
        ("weighted_commission_bps", "commission"),
        ("weighted_impact_bps", "impact"),
    ):
        values = frame[column].to_numpy(dtype=float)
        ax.bar(frame["strategy"], values, bottom=bottom, label=label)
        bottom += values
    ax.set_ylabel("Weighted average cost (bps)")
    ax.set_title("Cost decomposition by strategy")
    ax.tick_params(axis="x", rotation=20)
    ax.legend(fontsize=7, frameon=False)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def table_rows(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    """Select and copy columns, preserving order, for report tables."""
    available = [c for c in columns if c in frame.columns]
    return frame[available].copy()
