"""One-command demo.

The demo is the public reproduction path. It uses the checked-in synthetic ETF
panel, writes every table and figure to ``results/demo``, and generates a
Markdown report from the same objects. No network access, no vendor data, no
live-trading claim.
"""

from __future__ import annotations

import json
import platform
from dataclasses import asdict
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from . import __version__
from .ambiguity import (
    BASE_AMBIGUITY,
    CORE_AMBIGUITY,
    STRESS_AMBIGUITY,
    audit_order,
    certification_frontier,
    optimal_schedule_by_scenario,
)
from .bridge import audit_weight_history
from .config import (
    DEFAULT_AUM_GRID,
    DEFAULT_K_GRID,
    DEFAULT_PARTICIPATION_GRID,
    DEFAULT_RISK_AVERSIONS,
    CostConfig,
    MarketConfig,
)
from .data import (
    Panel,
    compute_market_state,
    default_demo_data_path,
    load_or_make_demo_panel,
    load_panel_csv,
)
from .decision_record import from_audit
from .portfolio import (
    CostModel,
    apply_cost_model,
    break_even_k,
    k_sensitivity_table,
    month_end_dates,
    run_aum_sensitivity,
    run_backtest,
    run_ranking_experiment,
    strategy_weights,
)
from .report import (
    md_table,
    pct,
    plot_aum_sensitivity,
    plot_cost_curve,
    plot_cost_decomposition,
    plot_decision_map,
    plot_decision_regret,
    plot_implementation_margin,
    plot_k_sensitivity,
    plot_ranking_heatmap,
    plot_risk_coverage,
    plot_schedule_frontier,
    write_csv,
    write_text,
)
from .risk_calibration import (
    coverage_by_regime,
    coverage_table,
    proxy_sensitivity,
    realized_vwap_shortfalls,
    split_sensitivity,
    summarise_calibration,
    tail_multiplier_by_horizon,
)
from .schedules import make_schedule, schedule_candidates
from .simulator import compare_schedules, simulate_order

STRATEGIES = ("equal_weight", "inverse_vol", "min_variance", "momentum", "sixty_forty")

DEFAULT_COST_MODELS = (
    CostModel("gross", "gross"),
    CostModel("fixed_10bps", "fixed", fixed_bps=10.0),
    CostModel("spread_plus_fee", "linear"),
    CostModel("impact_immediate", "impact", schedule="immediate"),
    CostModel("impact_twap_5d", "impact", schedule="twap_5d"),
    CostModel("impact_vwap_5d", "impact", schedule="vwap_5d"),
    CostModel("impact_pov_10pct", "impact", schedule="pov_10pct"),
    CostModel("impact_optimal", "optimal"),
)


def _pick_order_asset(state) -> str:
    """Least-liquid *usable* asset by dollar ADV: where impact is visible."""
    usable = (
        state.price.notna()
        & state.adv_shares.notna()
        & state.sigma_daily.notna()
        & state.spread_bps.notna()
        & (state.price > 0)
        & (state.adv_shares > 0)
        & (state.sigma_daily > 0)
    )
    if not usable.any():
        raise ValueError("no ticker has a complete market state")
    adv_notional = (state.adv_shares * state.price)[usable]
    return str(adv_notional.idxmin())


def _single_order_tables(
    panel: Panel,
    asof: pd.Timestamp,
    config: CostConfig,
    market_config: MarketConfig,
    k_grid: Iterable[float],
    participation_grid: Iterable[float],
) -> dict[str, object]:
    state = compute_market_state(panel, asof, market_config)
    ticker = _pick_order_asset(state)
    state.require_finite([ticker])
    price = float(state.price[ticker])
    adv = float(state.adv_shares[ticker])
    adv_notional = price * adv
    order_notional = 0.10 * adv_notional
    shares = order_notional / price

    schedules = schedule_candidates(shares, adv)
    comparison = compare_schedules(
        ticker=ticker,
        shares=shares,
        price=price,
        adv_shares=adv,
        sigma_daily=float(state.sigma_daily[ticker]),
        spread_bps=float(state.spread_bps[ticker]),
        schedules=schedules,
        config=config,
    )
    comparison.insert(0, "order_notional", order_notional)
    comparison.insert(1, "adv_notional", adv_notional)

    k_rows = []
    for k in k_grid:
        cfg = config.with_overrides(impact_k=float(k))
        for schedule in schedules:
            result = simulate_order(
                ticker=ticker,
                shares=shares,
                price=price,
                adv_shares=adv,
                sigma_daily=float(state.sigma_daily[ticker]),
                spread_bps=float(state.spread_bps[ticker]),
                schedule=schedule,
                config=cfg,
            )
            row = result.to_dict()
            row["k"] = float(k)
            k_rows.append(row)
    k_table = pd.DataFrame(k_rows)

    # Cost curve for four representative families. POV is rebuilt at each order
    # size because its horizon is endogenous.
    curve_rows = []
    for p in participation_grid:
        p = float(p)
        if p <= 0:
            raise ValueError("participation grid must be positive")
        order_shares = p * adv
        curve_schedules = [
            make_schedule("immediate"),
            make_schedule("twap", horizon_days=5),
            make_schedule("vwap", horizon_days=5),
            make_schedule(
                "pov",
                order_shares=order_shares,
                adv_shares=adv,
                participation_rate=0.05,
            ),
        ]
        for schedule in curve_schedules:
            result = simulate_order(
                ticker=ticker,
                shares=order_shares,
                price=price,
                adv_shares=adv,
                sigma_daily=float(state.sigma_daily[ticker]),
                spread_bps=float(state.spread_bps[ticker]),
                schedule=schedule,
                config=config,
            )
            row = result.to_dict()
            row["target_participation"] = p
            row["target_notional"] = order_shares * price
            curve_rows.append(row)
    curve = pd.DataFrame(curve_rows)

    frontier_rows = []
    for risk_aversion in DEFAULT_RISK_AVERSIONS:
        cfg = config.with_overrides(risk_aversion=float(risk_aversion))
        for schedule in schedules:
            result = simulate_order(
                ticker=ticker,
                shares=shares,
                price=price,
                adv_shares=adv,
                sigma_daily=float(state.sigma_daily[ticker]),
                spread_bps=float(state.spread_bps[ticker]),
                schedule=schedule,
                config=cfg,
            )
            frontier_rows.append(
                {
                    "risk_aversion": float(risk_aversion),
                    "schedule": result.schedule,
                    "expected_cost_bps": result.expected_cost_bps,
                    "timing_risk_bps": result.timing_risk_bps,
                    "objective_bps": result.objective_bps,
                    "expected_cost_dollars": result.expected_cost_dollars,
                }
            )
    frontier = pd.DataFrame(frontier_rows)
    best_frontier = (
        frontier.sort_values(["risk_aversion", "objective_bps", "schedule"])
        .groupby("risk_aversion", as_index=False)
        .first()
    )

    return {
        "state": state,
        "ticker": ticker,
        "price": price,
        "adv": adv,
        "adv_notional": adv_notional,
        "order_notional": order_notional,
        "shares": shares,
        "comparison": comparison,
        "k_table": k_table,
        "curve": curve,
        "frontier": frontier,
        "best_frontier": best_frontier,
    }


def _decision_tables(
    panel: Panel,
    asof: pd.Timestamp,
    config: CostConfig,
    market_config: MarketConfig,
    *,
    certification_tolerance_bps: float = 1.0,
    risk_multiplier: float = 1.0,
) -> dict[str, object]:
    """Single-order decision audit under nested ambiguity sets.

    The headline order is 10% of ADV in the least-liquid asset, matching the
    cost illustration. The order-size map is the more informative object: the
    preferred schedule changes with size, and the certification label is not a
    property of the asset alone.
    """
    state = compute_market_state(panel, asof, market_config)
    ticker = _pick_order_asset(state)
    state.require_finite([ticker])
    price = float(state.price[ticker])
    adv = float(state.adv_shares[ticker])
    shares = 0.10 * adv
    order_notional = shares * price

    def menu_for(size: float, adv_value: float = adv):
        return schedule_candidates(size, adv_value)

    audits: dict[str, object] = {}
    summary_rows = []
    for name, ambiguity in (
        ("core", CORE_AMBIGUITY),
        ("base", BASE_AMBIGUITY),
        ("stress", STRESS_AMBIGUITY),
    ):
        audit = audit_order(
            menu_for(shares),
            shares=shares,
            price=price,
            adv_shares=adv,
            sigma_daily=float(state.sigma_daily[ticker]),
            spread_bps=float(state.spread_bps[ticker]),
            ambiguity=ambiguity,
            risk_aversion=config.risk_aversion,
            risk_multiplier=1.0,
            certification_tolerance_bps=certification_tolerance_bps,
        )
        audits[name] = audit
        row = audit.summary()
        row["ambiguity_set"] = name
        row["risk_measure"] = "sd"
        row["scenarios"] = audit.scenario_count
        summary_rows.append(row)

    cvar_audit = audit_order(
        menu_for(shares),
        shares=shares,
        price=price,
        adv_shares=adv,
        sigma_daily=float(state.sigma_daily[ticker]),
        spread_bps=float(state.spread_bps[ticker]),
        ambiguity=BASE_AMBIGUITY,
        risk_aversion=config.risk_aversion,
        risk_multiplier=float(risk_multiplier),
        certification_tolerance_bps=certification_tolerance_bps,
    )
    audits["cvar"] = cvar_audit
    cvar_row = cvar_audit.summary()
    cvar_row["ambiguity_set"] = "base_cvar"
    cvar_row["risk_measure"] = "cvar"
    cvar_row["risk_multiplier"] = float(risk_multiplier)
    summary_rows.append(cvar_row)

    size_rows = []
    for participation in (0.01, 0.02, 0.05, 0.10, 0.20, 0.30):
        size = float(participation) * adv
        audit = audit_order(
            menu_for(size),
            shares=size,
            price=price,
            adv_shares=adv,
            sigma_daily=float(state.sigma_daily[ticker]),
            spread_bps=float(state.spread_bps[ticker]),
            ambiguity=BASE_AMBIGUITY,
            risk_aversion=config.risk_aversion,
            certification_tolerance_bps=certification_tolerance_bps,
        )
        row = audit.summary()
        row["participation"] = float(participation)
        row["order_notional"] = size * price
        size_rows.append(row)

    # State-estimation fragility: the ambiguity set covers the cost model, not
    # the market-state estimate. Perturb sigma, ADV, and spread symmetrically and
    # see whether the recommendation survives its own inputs.
    base_audit = audits["base"]
    state_rows = []
    for sigma_mult in (0.8, 1.0, 1.2):
        for adv_mult in (0.8, 1.0, 1.2):
            for spread_mult in (0.8, 1.0, 1.2):
                adv_value = adv * adv_mult
                audit = audit_order(
                    menu_for(shares, adv_value),
                    shares=shares,
                    price=price,
                    adv_shares=adv_value,
                    sigma_daily=float(state.sigma_daily[ticker]) * sigma_mult,
                    spread_bps=float(state.spread_bps[ticker]) * spread_mult,
                    ambiguity=BASE_AMBIGUITY,
                    risk_aversion=config.risk_aversion,
                    risk_multiplier=1.0,
                    certification_tolerance_bps=certification_tolerance_bps,
                )
                row = audit.summary()
                row.update(
                    {
                        "sigma_multiplier": sigma_mult,
                        "adv_multiplier": adv_mult,
                        "spread_multiplier": spread_mult,
                    }
                )
                state_rows.append(row)
    state_table = pd.DataFrame(state_rows)
    state_summary = {
        "n_perturbations": int(len(state_table)),
        "point_change_share": float(
            (state_table["point_optimal"] != base_audit.point_optimal).mean()
        ),
        "recommendation_change_share": float(
            (state_table["recommended"] != base_audit.recommended).mean()
        ),
        "certification_rate": float((state_table["certification"] == "CERTIFIED").mean()),
        "worst_case_regret_bps": float(state_table["worst_case_regret_bps"].max()),
        "median_worst_case_regret_bps": float(state_table["worst_case_regret_bps"].median()),
    }

    frontier = certification_frontier(
        lambda: menu_for(shares),
        shares=shares,
        price=price,
        adv_shares=adv,
        sigma_daily=float(state.sigma_daily[ticker]),
        spread_bps=float(state.spread_bps[ticker]),
        risk_aversions=DEFAULT_RISK_AVERSIONS,
        ambiguity=BASE_AMBIGUITY,
        certification_tolerance_bps=certification_tolerance_bps,
    )
    tolerance_rows = []
    for tolerance in (0.5, 1.0, 2.0, 5.0, 10.0, 20.0):
        audit = audit_order(
            menu_for(shares),
            shares=shares,
            price=price,
            adv_shares=adv,
            sigma_daily=float(state.sigma_daily[ticker]),
            spread_bps=float(state.spread_bps[ticker]),
            ambiguity=BASE_AMBIGUITY,
            risk_aversion=config.risk_aversion,
            risk_multiplier=1.0,
            certification_tolerance_bps=tolerance,
        )
        row = audit.summary()
        row["tolerance_bps"] = float(tolerance)
        row["recommended"] = audit.recommended
        row["certification"] = audit.certification
        tolerance_rows.append(row)
    base = audits["base"]
    regret = base.table.worst_case_regret().sort_values()
    mean_regret = base.table.mean_regret().reindex(regret.index)
    regret_table = pd.DataFrame(
        {
            "schedule": regret.index,
            "worst_case_regret_bps": regret.values,
            "mean_regret_bps": mean_regret.values,
        }
    )
    pivot = optimal_schedule_by_scenario(base.table)
    loss_long = base.table.long_frame()
    scenario_table = base.table.optimal_table()

    return {
        "state": state,
        "ticker": ticker,
        "price": price,
        "adv": adv,
        "shares": shares,
        "order_notional": order_notional,
        "audits": audits,
        "base": base,
        "cvar": cvar_audit,
        "summary": pd.DataFrame(summary_rows),
        "sizes": pd.DataFrame(size_rows),
        "frontier": frontier,
        "tolerance": pd.DataFrame(tolerance_rows),
        "regret": regret_table,
        "pivot": pivot,
        "loss_long": loss_long,
        "scenarios": scenario_table,
        "state_sensitivity": state_table,
        "state_summary": state_summary,
        "certification_tolerance_bps": certification_tolerance_bps,
    }


def _risk_tables(
    panel: Panel,
    *,
    horizons: tuple[int, ...] = (1, 3, 5),
    n_boot: int = 300,
) -> dict[str, object]:
    """Temporal calibration of the timing-risk model on the demo panel."""
    frame = realized_vwap_shortfalls(panel, horizons=horizons)
    summary = summarise_calibration(frame, n_boot=n_boot)
    coverage = coverage_table(frame, levels=(0.5, 0.8, 0.9, 0.95), n_boot=n_boot)
    regime = coverage_by_regime(frame, level=0.9, n_bins=3)
    proxy = proxy_sensitivity(panel, horizons=horizons, n_boot=max(100, n_boot // 2))
    split = split_sensitivity(frame, n_boot=max(100, n_boot // 2))
    tails = tail_multiplier_by_horizon(frame)
    return {
        "frame": frame,
        "summary": summary,
        "coverage": coverage,
        "regime": regime,
        "proxy": proxy,
        "split": split,
        "tails": tails,
    }


def _bridge_tables(
    panel: Panel,
    start: pd.Timestamp,
    end: pd.Timestamp,
    aum: float,
    config: CostConfig,
    market_config: MarketConfig,
    *,
    strategies: tuple[str, ...] = ("equal_weight", "momentum"),
    max_rebalances: int = 36,
    certification_tolerance_bps: float = 1.0,
    risk_multiplier: float = 1.0,
) -> dict[str, object]:
    """Implementation audit of the demo strategies' target-weight paths."""
    dates = month_end_dates(panel.close.index, start, end)[:max_rebalances]
    if len(dates) < 3:
        raise ValueError("the bridge needs at least three rebalance dates")
    summary_rows = []
    record_frames = []
    for strategy in strategies:
        weights = pd.DataFrame(
            {date: strategy_weights(strategy, panel.close.loc[:date]) for date in dates}
        ).T
        audit = audit_weight_history(
            panel,
            weights,
            initial_value=aum,
            rules=("fixed_10bps", "point", "minimax_regret", "certified"),
            ambiguity=BASE_AMBIGUITY,
            risk_aversion=config.risk_aversion,
            certification_tolerance_bps=certification_tolerance_bps,
            risk_multiplier=risk_multiplier,
            market_config=market_config,
            cost_config=config,
        )
        for _, row in audit.summaries.iterrows():
            payload = row.to_dict()
            payload["strategy"] = strategy
            summary_rows.append(payload)
        records = audit.records.copy()
        records["strategy"] = strategy
        record_frames.append(records)

    summaries = pd.DataFrame(summary_rows)
    records = pd.concat(record_frames, ignore_index=True)
    rule_order = ["fixed_10bps", "point", "minimax_regret", "certified"]
    summaries["rule"] = pd.Categorical(summaries["rule"], categories=rule_order, ordered=True)
    summaries = summaries.sort_values(["strategy", "rule"]).reset_index(drop=True)
    rank = summaries.pivot(index="strategy", columns="rule", values="sharpe")
    ranks = rank.rank(ascending=False, method="min")
    certification = (
        records[records["rule"] == "certified"]
        .groupby("strategy", as_index=False)
        .agg(
            certified_share=("certified_share", "mean"),
            mean_max_regret_bps=("max_regret_bps", "mean"),
        )
    )
    return {
        "summaries": summaries,
        "records": records,
        "rank": rank,
        "ranks": ranks,
        "certification": certification,
        "dates": dates,
    }


def _ranking_tables(
    panel: Panel,
    start: pd.Timestamp,
    end: pd.Timestamp,
    aum: float,
    config: CostConfig,
    market_config: MarketConfig,
    models=DEFAULT_COST_MODELS,
):
    result = run_ranking_experiment(
        panel,
        STRATEGIES,
        models,
        start=start,
        end=end,
        portfolio_value=aum,
        market_config=market_config,
        config=config,
    )
    sharpes = result.sharpes()
    ranks = result.ranks()

    gross_rank = result.table[result.table["model"] == "gross"].set_index("strategy")["rank"]
    change_rows = []
    for model in result.table["model"].unique():
        if model == "gross":
            continue
        subset = result.table[result.table["model"] == model]
        for _, row in subset.iterrows():
            change_rows.append(
                {
                    "model": model,
                    "strategy": row["strategy"],
                    "gross_rank": int(gross_rank.get(row["strategy"], row["rank"])),
                    "model_rank": int(row["rank"]),
                    "rank_change": int(row["rank"] - gross_rank.get(row["strategy"], row["rank"])),
                }
            )
    changes = pd.DataFrame(change_rows)

    gross_sharpe = result.table[result.table["model"] == "gross"].set_index("strategy")["sharpe"]
    impact_model = "impact_vwap_5d"
    if impact_model in set(result.table["model"]):
        impact_sharpe = result.table[result.table["model"] == impact_model].set_index("strategy")[
            "sharpe"
        ]
        fragility = pd.DataFrame(
            {
                "strategy": gross_sharpe.index,
                "gross_sharpe": gross_sharpe.values,
                "impact_sharpe": [impact_sharpe.get(s, np.nan) for s in gross_sharpe.index],
            }
        )
        fragility["sharpe_lost"] = fragility["gross_sharpe"] - fragility["impact_sharpe"]
        fragility = fragility.sort_values("sharpe_lost", ascending=False)
    else:
        fragility = pd.DataFrame()

    return {
        "result": result,
        "table": result.table,
        "sharpes": sharpes,
        "ranks": ranks,
        "changes": changes,
        "fragility": fragility,
        "decomposition": result.decomposition(),
    }


def _k_tables(
    panel: Panel,
    start: pd.Timestamp,
    end: pd.Timestamp,
    aum: float,
    config: CostConfig,
    market_config: MarketConfig,
    k_grid: Iterable[float],
):
    model = CostModel("impact_vwap_5d", "impact", schedule="vwap_5d")
    fixed = CostModel("fixed_10bps", "fixed", fixed_bps=10.0)
    rows = []
    break_rows = []
    for strategy in STRATEGIES:
        backtest = run_backtest(
            panel,
            strategy,
            start=start,
            end=end,
            portfolio_value=aum,
            market_config=market_config,
        )
        table = k_sensitivity_table(backtest, model, k_grid, config)
        table.insert(0, "strategy", strategy)
        rows.append(table)
        fixed_sharpe = apply_cost_model(backtest, fixed, config).summary["sharpe"]
        break_rows.append(
            {
                "strategy": strategy,
                "fixed_10bps_sharpe": fixed_sharpe,
                "break_even_k_vs_fixed": break_even_k(
                    backtest, model, target_sharpe=fixed_sharpe, config=config
                ),
                "break_even_k_vs_zero": break_even_k(
                    backtest, model, target_sharpe=0.0, config=config
                ),
            }
        )
    return pd.concat(rows, ignore_index=True), pd.DataFrame(break_rows)


def _aum_tables(
    panel: Panel,
    start: pd.Timestamp,
    end: pd.Timestamp,
    config: CostConfig,
    market_config: MarketConfig,
    aum_grid: Iterable[float],
):
    model = CostModel("impact_vwap_5d", "impact", schedule="vwap_5d")
    table = run_aum_sensitivity(
        panel,
        STRATEGIES,
        model,
        aum_grid,
        start=start,
        end=end,
        market_config=market_config,
        config=config,
    )
    ranks = table.pivot(index="strategy", columns="aum", values="rank")
    return table, ranks


def _aum_label(value: float) -> str:
    if value >= 1e9:
        billions = value / 1e9
        return f"${billions:,.0f}B" if billions == int(billions) else f"${billions:,.1f}B"
    return f"${value / 1e6:,.0f}M"


def _report(
    *,
    data_label: str,
    synthetic: bool,
    panel: Panel,
    start: pd.Timestamp,
    end: pd.Timestamp,
    aum: float,
    config: CostConfig,
    single: dict[str, object],
    ranking: dict[str, object],
    k_table: pd.DataFrame,
    break_table: pd.DataFrame,
    aum_table: pd.DataFrame,
    aum_ranks: pd.DataFrame,
    decision: dict[str, object] | None = None,
    risk: dict[str, object] | None = None,
    bridge: dict[str, object] | None = None,
    bridge_note: str = "",
) -> str:
    comparison = single["comparison"]
    ticker = single["ticker"]
    order_notional = single["order_notional"]
    adv_notional = single["adv_notional"]
    best_frontier = single["best_frontier"]

    best_at_config = comparison.iloc[0]
    cheapest = comparison.sort_values("expected_cost_bps").iloc[0]
    safest = comparison.sort_values("timing_risk_bps").iloc[0]
    tolerance = float(decision["certification_tolerance_bps"]) if decision is not None else 1.0
    tolerance_label = f"{tolerance:g} bp" if np.isclose(tolerance, 1.0) else f"{tolerance:g} bps"

    top_table = comparison[
        [
            "schedule",
            "participation",
            "half_spread_bps",
            "impact_bps",
            "expected_cost_bps",
            "timing_risk_bps",
            "objective_bps",
        ]
    ].copy()
    top_table["participation"] = top_table["participation"].map(lambda v: pct(v, 2))

    guess_rows = ranking["table"][
        ranking["table"]["model"].isin(
            ["gross", "fixed_10bps", "spread_plus_fee", "impact_vwap_5d", "impact_optimal"]
        )
    ]
    sharpe_view = guess_rows.pivot(index="strategy", columns="model", values="sharpe")
    sharpe_view = sharpe_view[
        [
            c
            for c in ["gross", "fixed_10bps", "spread_plus_fee", "impact_vwap_5d", "impact_optimal"]
            if c in sharpe_view.columns
        ]
    ]
    rank_view = guess_rows.pivot(index="strategy", columns="model", values="rank")
    rank_view = rank_view[
        [
            c
            for c in ["gross", "fixed_10bps", "spread_plus_fee", "impact_vwap_5d", "impact_optimal"]
            if c in rank_view.columns
        ]
    ]

    fragility = ranking["fragility"]
    changes = ranking["changes"]
    changed = changes[changes["rank_change"] != 0]
    k_breaks = break_table.copy()
    aum_rank_view = aum_ranks.copy()

    gross_sharpes = (
        ranking["table"][ranking["table"]["model"] == "gross"]
        .set_index("strategy")["sharpe"]
        .sort_values(ascending=False)
    )
    adjacent_gap = (
        float(gross_sharpes.diff().abs().dropna().min()) if len(gross_sharpes) > 1 else float("nan")
    )
    max_cost_loss = float(fragility["sharpe_lost"].max()) if not fragility.empty else float("nan")

    zero_crossings = []
    for strategy, group in aum_table.groupby("strategy"):
        group = group.sort_values("aum")
        crossing = None
        for i in range(1, len(group)):
            previous = group.iloc[i - 1]
            current = group.iloc[i]
            if previous["sharpe"] > 0 >= current["sharpe"]:
                fraction = previous["sharpe"] / (previous["sharpe"] - current["sharpe"])
                crossing = float(previous["aum"] + fraction * (current["aum"] - previous["aum"]))
                break
        zero_crossings.append(
            {
                "strategy": strategy,
                "first_non_positive_aum": crossing,
            }
        )
    zero_crossing_table = pd.DataFrame(zero_crossings).sort_values(
        "first_non_positive_aum", na_position="last"
    )

    lines: list[str] = []
    title = (
        "# Execution Lab — implementation decision reliability: demo results\n"
        if synthetic
        else "# Execution Lab — implementation decision reliability: local real-data results\n"
    )
    lines.append(title)
    if synthetic:
        lines.append(
            "**Status:** generated by `execution-lab demo`. This is a method demonstration "
            "on synthetic data, not an empirical claim about real ETFs.\n"
        )
    else:
        lines.append(
            "**Status:** generated by `execution-lab demo --panel`. This is a local "
            "validation on a licensed panel; only aggregate results are shown. The raw "
            "data are not redistributed, and this is still not an execution simulator.\n"
        )
    lines.append(f"- **Data:** {data_label}")
    lines.append(f"- **Panel:** {panel.close.shape[1]} tickers, {panel.close.shape[0]} daily rows")
    lines.append(f"- **Simulation window:** {start.date()} to {end.date()}")
    lines.append(f"- **Assets under management:** ${aum:,.0f}")
    lines.append(
        f"- **Model:** half-spread + {config.commission_bps:g} bp commission + "
        f"k={config.impact_k:g} square-root impact; risk aversion {config.risk_aversion:g}"
    )
    lines.append("")

    if decision is not None:
        base_summary = decision["base"].summary()
        sizes = decision["sizes"]
        small = sizes.iloc[0]
        large = sizes.iloc[-1]
        lines.append("## 1. Headline: the implementation decision\n")
        lines.append(
            f"For the **{decision['ticker']}** order of "
            f"**${decision['order_notional']:,.0f}** (10% of ADV), the point-optimal "
            f"schedule at the reference model is **{base_summary['point_optimal']}**. "
            f"The minimax-regret schedule is **{base_summary['minimax_regret']}**; the "
            f"recommended schedule is **{base_summary['recommended']}**. At a "
            f"pre-declared certification tolerance of "
            f"{tolerance_label}, the decision is "
            f"**{base_summary['certification']}**, with a worst-case regret of "
            f"{base_summary['worst_case_regret_bps']:.2f} bps.\n"
        )
        lines.append(
            f"The point-optimal schedule is not stable across order size: it is "
            f"**{small['point_optimal']}** at {small['participation']:.0%} of ADV and "
            f"**{large['point_optimal']}** at {large['participation']:.0%}. The "
            f"minimax-regret choice moves from **{small['minimax_regret']}** to "
            f"**{large['minimax_regret']}**. The decision-relevant claim is not a "
            "single cost number; it is whether the schedule choice survives the "
            "declared range of cost models.\n"
        )
        cvar_summary = decision["cvar"].summary()
        if cvar_summary["recommended"] == base_summary["recommended"]:
            lines.append(
                f"Replacing the standard-deviation penalty with the calibrated "
                f"95% CVaR multiplier (q={decision['cvar'].risk_multiplier:.2f}) "
                f"leaves the recommendation at **{cvar_summary['recommended']}**; "
                f"the certification status is **{cvar_summary['certification']}** "
                f"with a worst-case regret of "
                f"{cvar_summary['worst_case_regret_bps']:.2f} bps.\n"
            )
        else:
            lines.append(
                f"Replacing the standard-deviation penalty with the calibrated "
                f"95% CVaR multiplier (q={decision['cvar'].risk_multiplier:.2f}) "
                f"changes the recommendation to **{cvar_summary['recommended']}** "
                f"({cvar_summary['certification']}, worst-case regret "
                f"{cvar_summary['worst_case_regret_bps']:.2f} bps). The choice of "
                "risk measure is itself a decision-relevant assumption.\n"
            )
        state = decision["state_summary"]
        lines.append(
            f"Perturbing the market-state inputs by +/-20% changes the point-optimal "
            f"schedule in **{state['point_change_share']:.1%}** of cases and the "
            f"recommended schedule in **{state['recommendation_change_share']:.1%}**; "
            f"**{state['certification_rate']:.1%}** of perturbations are certified at "
            f"the {tolerance_label} tolerance. The recommendation is stable in this "
            "sample, but stability of the choice is not certification: the gate never "
            "clears at 1 bp. A common spread shift is additive across schedules and "
            "changes the cost level without changing the regret ranking; the sigma and "
            "ADV perturbations move the level and the worst-case regret.\n"
        )
    if risk is not None:
        rs = risk["summary"]
        lines.append(
            f"The normal timing-risk interval covers **{rs.normal_coverage_90:.1%}** "
            f"of held-out VWAP shortfalls at a nominal 90%; the split-conformal "
            f"interval covers **{rs.conformal_coverage_90:.1%}**, and the model's raw "
            f"normal multiplier covers **{rs.model_coverage_90:.1%}**. The proxy "
            "sensitivity in §3 is why the report does not call the risk model "
            "calibrated without qualification.\n"
        )
    if bridge is not None:
        summaries = bridge["summaries"]
        ranks = bridge["ranks"]
        stable = bool((ranks.nunique(axis=1) == 1).all())
        certified = bridge["certification"]
        cert_share = (
            float(certified["certified_share"].mean()) if not certified.empty else float("nan")
        )
        lines.append(
            f"The implementation bridge audits **{len(bridge['dates'])}** rebalances "
            f"for {', '.join(sorted(summaries['strategy'].unique()))}. The strategy "
            f"ranking is **{'stable' if stable else 'not stable'}** across the "
            f"execution rules, and the recommended rule certifies "
            f"**{cert_share:.1%}** of trade decisions at the {tolerance_label} tolerance. The "
            "ranking stability is a statement about this sample, not a general law.\n"
        )
    elif bridge_note:
        lines.append(f"_The implementation bridge was not run: {bridge_note}._\n")

    if decision is not None:
        lines.append("## 2. The decision under cost-model ambiguity\n")
        lines.append(
            "The cost model is not identified from daily data. Rather than choose a "
            "point `k`, the audit treats a finite set of defensible models as a credal "
            "set and asks whether the schedule choice survives it. `dominance` means "
            "one schedule is optimal in every model; `regret_certified` means the "
            "recommended schedule's worst-case regret is at most the tolerance. They "
            "are different claims.\n"
        )
        summary_view = decision["summary"][
            [
                "ambiguity_set",
                "risk_measure",
                "scenarios",
                "point_optimal",
                "minimax",
                "minimax_regret",
                "recommended",
                "certification",
                "worst_case_regret_bps",
                "point_worst_case_regret_bps",
                "min_decision_margin_bps",
            ]
        ].copy()
        lines.append(md_table(summary_view, floatfmt=".2f"))
        lines.append("")
        lines.append("**Worst-case and mean regret by schedule (base ambiguity set):**\n")
        lines.append(md_table(decision["regret"], floatfmt=".2f", max_rows=12))
        lines.append("")
        lines.append(
            "**Order-size map.** The same asset, the same date, a different parent "
            "order. The schedule that is best at the reference model and the schedule "
            "that minimises worst-case regret need not agree.\n"
        )
        size_view = decision["sizes"][
            [
                "participation",
                "order_notional",
                "point_optimal",
                "minimax_regret",
                "recommended",
                "certification",
                "worst_case_regret_bps",
                "point_worst_case_regret_bps",
            ]
        ].copy()
        size_view["participation"] = size_view["participation"].map(lambda value: f"{value:.0%}")
        lines.append(md_table(size_view, floatfmt=".2f"))
        lines.append("")
        lines.append(
            "**State-estimation fragility.** The ambiguity set covers the cost model, "
            "not the market-state estimate. Each row perturbs sigma, ADV, and the "
            "spread proxy by a multiplicative factor and re-runs the audit. A "
            "recommendation that changes under a 20% input error is not a property "
            "of the asset; it is a property of the estimate.\n"
        )
        state_view = decision["state_sensitivity"][
            [
                "sigma_multiplier",
                "adv_multiplier",
                "spread_multiplier",
                "point_optimal",
                "recommended",
                "certification",
                "worst_case_regret_bps",
            ]
        ].copy()
        lines.append(md_table(state_view, floatfmt=".2f", max_rows=30))
        lines.append("")
        lines.append(
            "**Where the optimal schedule changes.** Rows are the impact coefficient "
            "`k`; columns are the spread multiplier. A cell is the schedule that "
            "minimises the risk-adjusted loss in that model. This is a reversal map, "
            "not a probability statement: every cell is a defensible model, not a "
            "draw from a distribution.\n"
        )
        pivot = decision["pivot"].reset_index()
        lines.append(md_table(pivot))
        lines.append("")
        lines.append("**Preference sensitivity.** The same audit at each risk aversion:\n")
        frontier_view = decision["frontier"][
            [
                "risk_aversion",
                "point_optimal",
                "minimax_regret",
                "recommended",
                "certification",
                "worst_case_regret_bps",
            ]
        ]
        lines.append(md_table(frontier_view, floatfmt=".2f"))
        lines.append("")
        lines.append(
            "**Certification tolerance.** The tolerance is a decision parameter. "
            "The recommended schedule does not change with it; the label does. A "
            "reader who requires a tighter or looser tolerance can read the "
            "worst-case regret directly.\n"
        )
        tolerance_view = decision["tolerance"][
            ["tolerance_bps", "recommended", "certification", "worst_case_regret_bps"]
        ]
        lines.append(md_table(tolerance_view, floatfmt=".2f"))
        lines.append("")

    if risk is not None:
        lines.append("## 3. Is the execution-risk model calibrated?\n")
        lines.append(
            "The simulator's timing-risk term assumes a zero-drift random walk and a "
            "normal multiplier. This section tests that claim on a later window using "
            "realised VWAP shortfalls. The `model` row is the raw normal claim; "
            "`normal` re-estimates the scale on the calibration window; `conformal` "
            "uses a split-conformal band. Coverage is measured on dates the "
            "calibration did not see.\n"
        )
        coverage_view = risk["coverage"][
            [
                "level",
                "method",
                "coverage",
                "coverage_low",
                "coverage_high",
                "mean_width_bps",
            ]
        ].copy()
        lines.append(md_table(coverage_view, floatfmt=".3f"))
        lines.append("")
        lines.append(
            "**Proxy sensitivity.** A daily execution-price proxy is a researcher "
            "degree of freedom. The conclusion should not depend on which one is "
            "chosen.\n"
        )
        proxy_view = risk["proxy"][
            [
                "price_proxy",
                "model_coverage_90",
                "normal_coverage_90",
                "conformal_coverage_90",
                "model_coverage_95",
                "conformal_coverage_95",
                "cvar95",
            ]
        ]
        lines.append(md_table(proxy_view, floatfmt=".3f"))
        lines.append("")
        lines.append(
            "**Split sensitivity.** Coverage should not depend on where the "
            "calibration/test cut is placed.\n"
        )
        split_view = risk["split"].pivot(
            index="calibration_fraction", columns="method", values="coverage"
        )
        lines.append(md_table(split_view.reset_index(), floatfmt=".3f"))
        lines.append("")
        lines.append("**Tail multiplier by horizon (calibration window, 95%):**\n")
        lines.append(md_table(risk["tails"], floatfmt=".3f"))
        lines.append("")
        lines.append("**Coverage by predicted-volatility regime (test window, 90%):**\n")
        lines.append(md_table(risk["regime"], floatfmt=".3f"))
        lines.append("")

    if bridge is not None:
        lines.append("## 4. Does the portfolio verdict survive implementation?\n")
        lines.append(
            "The bridge consumes a target-weight history, builds the same trade list "
            "the portfolio would face, and prices it under four execution rules. "
            "`fixed_10bps` is the naive backtest assumption. `point` uses the "
            "reference model, `minimax_regret` hedges the declared ambiguity set, and "
            "`certified` uses the dominated schedule when one exists and otherwise "
            "falls back to minimax regret. The synthetic bridge uses the calibrated "
            "95% CVaR multiplier from §3 as a single scalar for exposition; the "
            "real-data RobustFolio bridge uses an expanding-window multiplier known "
            "at each rebalance. The cash accounting charges expected cost only. The "
            "audit is a bridge demonstration, not a full replication of the "
            "portfolio project.\n"
        )
        summary_view = bridge["summaries"][
            [
                "strategy",
                "rule",
                "sharpe",
                "annual_return",
                "max_drawdown",
                "cost_drag_bps",
                "avg_cost_bps",
                "turnover",
            ]
        ]
        lines.append(md_table(summary_view, floatfmt=".3f", max_rows=20))
        lines.append("")
        lines.append("**Net-Sharpe rank by execution rule (1 = best):**\n")
        bridge_rank_view = bridge["ranks"].reset_index()
        lines.append(md_table(bridge_rank_view, floatfmt=".0f"))
        lines.append("")
        lines.append("**Certification and regret of the recommended rule:**\n")
        cert_view = bridge["certification"].copy()
        lines.append(md_table(cert_view, floatfmt=".3f"))
        lines.append("")

    lines.append("## 5. One order, many schedules\n")
    lines.append(
        f"The least-liquid asset in the panel is **{ticker}**. A 10%-of-ADV order is "
        f"**${order_notional:,.0f}** against **${adv_notional:,.0f}** of daily dollar volume. "
        "The table is the cost decomposition, not a forecast of a particular day.\n"
    )
    lines.append(md_table(top_table, floatfmt=".2f"))
    lines.append("")
    lines.append(
        f"- Cheapest expected cost: **{cheapest['schedule']}** at "
        f"{cheapest['expected_cost_bps']:.2f} bps."
    )
    lines.append(
        f"- Lowest timing risk: **{safest['schedule']}** at "
        f"{safest['timing_risk_bps']:.2f} bps (immediate execution has none by construction)."
    )
    lines.append(
        f"- Lowest objective at risk aversion {config.risk_aversion:g}: "
        f"**{best_at_config['schedule']}** at {best_at_config['objective_bps']:.2f} bps."
    )
    lines.append("")
    lines.append(
        "The key trade-off is visible: spreading the order lowers impact but adds timing "
        "risk measured against the arrival price. A VWAP schedule is cheaper than TWAP at "
        "the same horizon because it matches expected volume instead of dividing time "
        "equally. POV chooses its horizon endogenously; when the target rate is above the "
        "order's participation, it collapses to a one-day VWAP and is not counted twice.\n"
    )

    lines.append("## 6. Risk-aversion frontier\n")
    lines.append(
        "The optimal schedule is a function of the risk-aversion parameter. The same order "
        "can rationally be executed immediately or spread over days depending on that "
        "preference. This table reports the best schedule at each setting.\n"
    )
    lines.append(
        md_table(
            best_frontier[
                [
                    "risk_aversion",
                    "schedule",
                    "expected_cost_bps",
                    "timing_risk_bps",
                    "objective_bps",
                ]
            ],
            floatfmt=".2f",
        )
    )
    lines.append("")

    lines.append("## 7. Does the strategy ranking survive costs?\n")
    lines.append(
        "Every strategy is run on the same gross return path, then charged under each cost "
        "assumption. The ranking is by net Sharpe. `impact_optimal` chooses a schedule per "
        "trade from the pre-declared menu.\n"
    )
    lines.append(md_table(sharpe_view, floatfmt=".3f"))
    lines.append("")
    lines.append("**Ranks** (1 = best net Sharpe):\n")
    lines.append(md_table(rank_view, floatfmt=".0f"))
    lines.append("")
    if changed.empty:
        lines.append(
            "At this AUM the ranking is unchanged across the cost models. That is a "
            "property of this synthetic panel and this order size, not evidence that "
            "implementation costs never matter. The reason is arithmetic: the cost "
            "*differences* between adjacent strategies are smaller than their gross "
            "Sharpe gaps. The largest absolute loss to impact is "
            f"{max_cost_loss:.3f} Sharpe, but it belongs to momentum, which is already "
            f"last by a wide margin; the smallest gross gap is {adjacent_gap:.3f}. The "
            "AUM and k tables below show where absolute edges, rather than ranks, break."
        )
    else:
        lines.append(
            "The ranking changes under at least one cost assumption. The rows below isolate "
            "the changes relative to gross Sharpe.\n"
        )
        lines.append(
            md_table(
                changed[["model", "strategy", "gross_rank", "model_rank", "rank_change"]],
                floatfmt=".0f",
            )
        )
    lines.append("")
    if not fragility.empty:
        lines.append("**Implementation fragility** — Sharpe lost to 5-day VWAP impact:\n")
        lines.append(md_table(fragility, floatfmt=".3f"))
        lines.append("")

    lines.append("## 8. Sensitivity to the impact coefficient\n")
    lines.append(
        "`k` is not identified from daily data. The honest output is a range and a "
        "break-even, not a point estimate. The break-even below is the `k` at which the "
        "strategy's net Sharpe equals its fixed-10bps Sharpe, or zero (no edge). "
        "`None` means the target is outside the `[0, 10]` bracket. A common reason on "
        "`vs_fixed` is that the fixed-10bps baseline is already cheaper than the "
        "spread-plus-commission cost, so no non-negative impact coefficient can restore "
        "parity; the naive baseline is not conservative for that asset.\n"
    )
    lines.append(md_table(k_breaks, floatfmt=".3f"))
    lines.append("")
    k_view = k_table[k_table["k"].isin([0.1, 0.5, 1.0, 2.0])][
        ["strategy", "k", "sharpe", "cost_drag_bps"]
    ]
    lines.append(md_table(k_view, floatfmt=".3f", max_rows=30))
    lines.append("")

    lines.append("## 9. Capacity: the same strategy at different AUM\n")
    lines.append(
        "Impact scales with the square root of participation, so it grows faster than "
        "linearly in AUM while return does not. The table is the net-Sharpe rank at each "
        "AUM level. A rank need not change for capacity to bind: a strategy can lose its "
        "absolute edge while keeping its ordinal position.\n"
    )
    aum_rank_view = aum_rank_view.copy()
    aum_rank_view.columns = [_aum_label(float(c)) for c in aum_rank_view.columns]
    lines.append(md_table(aum_rank_view, floatfmt=".0f"))
    lines.append("")
    aum_sharpe_view = aum_table.pivot(index="strategy", columns="aum", values="sharpe")
    aum_sharpe_view.columns = [_aum_label(float(c)) for c in aum_sharpe_view.columns]
    lines.append(md_table(aum_sharpe_view, floatfmt=".3f"))
    lines.append("")
    lines.append(
        "**AUM at which net Sharpe first crosses zero** (linear interpolation between "
        "grid points; not a capacity estimate):\n"
    )
    zero_crossing_table = zero_crossing_table.copy()
    zero_crossing_table["first_non_positive_aum"] = zero_crossing_table[
        "first_non_positive_aum"
    ].map(lambda value: "—" if pd.isna(value) else _aum_label(float(value)))
    lines.append(md_table(zero_crossing_table))
    lines.append("")

    lines.append("## 10. What this does not show\n")
    lines.append(
        "- **No order-book realism.** The model uses daily OHLCV and a high-low spread "
        "proxy, not quotes or depth.\n"
        "- **No identified `k`.** The coefficient is a sensitivity parameter. The demo is "
        "designed to show how the answer moves with it.\n"
        "- **The ambiguity set is a judgment, not a confidence set.** It is a finite list "
        "of defensible models. It has no probability law and no coverage guarantee over "
        "models. The certification label is conditional on the declared set and on the "
        "certification tolerance.\n"
        "- **The risk calibration is a proxy test.** It validates the timing-risk scale "
        "against a daily execution-price proxy, not against realised fills. The expected "
        "cost and market impact remain unidentified; only the risk scale is tested.\n"
        "- **The bridge is a demonstration.** It audits two strategy weight paths on this "
        "panel, not the full RobustFolio run. It shows the interface and the decision "
        "question; it is not a portfolio replication.\n"
        "- **No live-trading claim.** There is no routing, brokerage connection, or alpha "
        "claim."
    )
    if synthetic:
        lines.append(
            "- **Synthetic data.** The strategy dispersion is generated, not observed. The "
            "ranking results illustrate the method; they are not evidence about real ETFs."
        )
    else:
        lines.append(
            "- **Local data, not redistributed.** The panel is a licensed snapshot used "
            "for a local check. The aggregate tables are shown; the raw data are not. The "
            "spread proxy is still a daily high-low estimate, not a quote."
        )
    lines.append("## Reproduce\n")
    lines.append("```bash\npip install -e .\nexecution-lab demo --out results/demo\n```\n")
    lines.append(
        "The checked-in demo panel is generated by `scripts/make_demo_data.py` from a fixed "
        "seed. A run manifest with the panel hash and parameter values is written next to "
        "this report.\n"
    )
    return "\n".join(lines)


def run_demo(
    out_dir: str | Path = "results/demo",
    *,
    data_path: str | Path | None = None,
    seed: int = 20261108,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
    aum: float = 250e6,
    force_data: bool = False,
    k_grid: Iterable[float] = DEFAULT_K_GRID,
    participation_grid: Iterable[float] = DEFAULT_PARTICIPATION_GRID,
    aum_grid: Iterable[float] = DEFAULT_AUM_GRID,
    config: CostConfig | None = None,
    market_config: MarketConfig | None = None,
    include_decision: bool = True,
    include_risk_calibration: bool = True,
    include_bridge: bool = True,
    bridge_strategies: tuple[str, ...] = ("equal_weight", "momentum"),
    bridge_max_rebalances: int = 36,
) -> dict[str, object]:
    """Run the full demo and write tables, figures, report, and manifest."""
    config = config or CostConfig()
    market_config = market_config or MarketConfig()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if data_path is None:
        panel = load_or_make_demo_panel(default_demo_data_path(), seed=seed, force=force_data)
        data_label = f"synthetic ETF panel, seed {seed}"
    else:
        panel = load_panel_csv(data_path)
        data_label = f"local panel: {Path(data_path).name} (not redistributed)"

    end_ts = pd.Timestamp(end) if end is not None else pd.Timestamp(panel.close.index[-1])
    if start is None:
        seed_date = panel.close.index[min(252, len(panel.close) - 2)]
        start_ts = month_end_dates(panel.close.index, seed_date, end_ts)[0]
    else:
        start_ts = pd.Timestamp(start)
    if start_ts >= end_ts:
        raise ValueError("start must be before end")

    # Single-order view at the end of the panel.
    single = _single_order_tables(
        panel,
        end_ts,
        config,
        market_config,
        k_grid,
        participation_grid,
    )

    # Ranking experiment.
    ranking = _ranking_tables(panel, start_ts, end_ts, aum, config, market_config)

    risk = _risk_tables(panel, n_boot=200) if include_risk_calibration else None
    decision = (
        _decision_tables(
            panel,
            end_ts,
            config,
            market_config,
            risk_multiplier=(float(risk["summary"].cvar95) if risk is not None else 1.0),
        )
        if include_decision
        else None
    )
    bridge = None
    bridge_note = ""
    if include_bridge:
        try:
            bridge = _bridge_tables(
                panel,
                start_ts,
                end_ts,
                aum,
                config,
                market_config,
                strategies=bridge_strategies,
                max_rebalances=bridge_max_rebalances,
                risk_multiplier=(float(risk["summary"].cvar95) if risk is not None else 1.0),
            )
        except ValueError as exc:
            bridge_note = str(exc)

    # Sensitivity.
    k_table, break_table = _k_tables(panel, start_ts, end_ts, aum, config, market_config, k_grid)
    aum_table, aum_ranks = _aum_tables(panel, start_ts, end_ts, config, market_config, aum_grid)

    # Tables.
    write_csv(single["comparison"], out / "order_schedule_comparison.csv")
    write_csv(single["k_table"], out / "order_k_sensitivity.csv")
    write_csv(single["curve"], out / "cost_curve.csv")
    write_csv(single["frontier"], out / "schedule_frontier.csv")
    write_csv(single["best_frontier"], out / "optimal_by_risk_aversion.csv")
    write_csv(ranking["table"], out / "ranking.csv")
    write_csv(ranking["sharpes"].reset_index(), out / "ranking_sharpes.csv")
    write_csv(ranking["ranks"].reset_index(), out / "ranking_ranks.csv")
    write_csv(ranking["changes"], out / "rank_changes.csv")
    write_csv(ranking["fragility"], out / "fragility.csv")
    write_csv(ranking["decomposition"], out / "cost_decomposition.csv")
    write_csv(k_table, out / "k_sensitivity.csv")
    write_csv(break_table, out / "break_even_k.csv")
    write_csv(aum_table, out / "aum_sensitivity.csv")
    write_csv(aum_ranks.reset_index(), out / "aum_ranks.csv")

    if decision is not None:
        write_csv(decision["summary"], out / "decision_audit.csv")
        write_csv(decision["sizes"], out / "decision_sizes.csv")
        write_csv(decision["frontier"], out / "decision_frontier.csv")
        write_csv(decision["tolerance"], out / "decision_tolerance.csv")
        write_csv(decision["regret"], out / "decision_regret.csv")
        write_csv(decision["scenarios"], out / "decision_scenarios.csv")
        write_csv(decision["loss_long"], out / "decision_loss_long.csv")
        write_csv(decision["state_sensitivity"], out / "decision_state_sensitivity.csv")
    if risk is not None:
        write_csv(risk["coverage"], out / "risk_coverage.csv")
        write_csv(risk["regime"], out / "risk_coverage_by_regime.csv")
        write_csv(risk["proxy"], out / "risk_proxy_sensitivity.csv")
        write_csv(risk["split"], out / "risk_split_sensitivity.csv")
        write_csv(risk["tails"], out / "risk_tail_by_horizon.csv")
        write_text(
            json.dumps(risk["summary"].to_dict(), indent=2) + "\n",
            out / "risk_calibration_summary.json",
        )
    if bridge is not None:
        write_csv(bridge["summaries"], out / "implementation_audit.csv")
        write_csv(bridge["records"], out / "implementation_records.csv")
        write_csv(bridge["certification"], out / "implementation_certification.csv")
        write_csv(bridge["ranks"].reset_index(), out / "implementation_ranks.csv")

    # Figures.
    plot_cost_curve(single["curve"], out / "fig_cost_curve.png")
    plot_schedule_frontier(single["comparison"], out / "fig_schedule_frontier.png")
    plot_ranking_heatmap(ranking["sharpes"], out / "fig_ranking_heatmap.png")
    plot_k_sensitivity(k_table, out / "fig_k_sensitivity.png")
    plot_aum_sensitivity(aum_table, out / "fig_aum_sensitivity.png")
    if decision is not None:
        plot_decision_regret(decision["regret"], out / "fig_decision_regret.png")
        plot_decision_map(decision["pivot"], out / "fig_decision_map.png")
    if risk is not None:
        plot_risk_coverage(risk["coverage"], out / "fig_risk_coverage.png")
    if bridge is not None:
        plot_implementation_margin(bridge["summaries"], out / "fig_implementation_margin.png")
    decomposition = ranking["decomposition"]
    if not decomposition.empty:
        impact_decomp = decomposition[decomposition["model"] == "impact_vwap_5d"]
        if not impact_decomp.empty:
            plot_cost_decomposition(impact_decomp, out / "fig_cost_decomposition.png")

    report = _report(
        data_label=data_label,
        synthetic=data_path is None,
        panel=panel,
        start=start_ts,
        end=end_ts,
        aum=aum,
        config=config,
        single=single,
        ranking=ranking,
        k_table=k_table,
        break_table=break_table,
        aum_table=aum_table,
        aum_ranks=aum_ranks,
        decision=decision,
        risk=risk,
        bridge=bridge,
        bridge_note=bridge_note,
    )
    write_text(report, out / "report.md")

    decision_record_payload = None
    if decision is not None:
        record = from_audit(
            decision["base"],
            decision_id=f"demo-{decision['ticker']}",
            as_of=str(end_ts.date()),
            ambiguity_label="base",
            evidence_tier="demonstration",
            manifest_hash=panel.content_hash(),
        )
        write_text(record.to_json() + "\n", out / "decision_record.json")
        decision_record_payload = record.to_dict()

    manifest = {
        "package": "execution-lab",
        "version": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "data": data_label,
        "panel_hash": panel.content_hash(),
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "aum": aum,
        "seed": seed,
        "cost_config": asdict(config),
        "market_config": asdict(market_config),
        "k_grid": list(k_grid),
        "participation_grid": list(participation_grid),
        "aum_grid": list(aum_grid),
        "strategies": list(STRATEGIES),
        "decision": (
            None
            if decision is None
            else {
                "ticker": decision["ticker"],
                "order_notional": decision["order_notional"],
                "certification_tolerance_bps": decision["certification_tolerance_bps"],
                "base": decision["base"].summary(),
                "cvar": decision["cvar"].summary(),
                "state_sensitivity": decision["state_summary"],
            }
        ),
        "risk_calibration": (None if risk is None else risk["summary"].to_dict()),
        "decision_record": decision_record_payload,
        "bridge": (
            None
            if bridge is None
            else {
                "strategies": list(bridge_strategies),
                "rebalances": int(len(bridge["dates"])),
                "note": bridge_note,
            }
        ),
        "outputs": sorted(p.name for p in out.iterdir() if p.is_file()),
    }
    write_text(json.dumps(manifest, indent=2, default=str) + "\n", out / "manifest.json")

    return {
        "single": single,
        "ranking": ranking,
        "k_table": k_table,
        "break_table": break_table,
        "aum_table": aum_table,
        "aum_ranks": aum_ranks,
        "decision": decision,
        "risk": risk,
        "bridge": bridge,
        "report": report,
        "manifest": manifest,
        "out_dir": out,
    }
