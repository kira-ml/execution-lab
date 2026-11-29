"""Implementation audit of an external target-weight path.

This module is the bridge to the portfolio-evaluation project. RobustFolio (or any
other weight generator) produces a target-weight history; this module asks the
next question:

    If those weights had to be executed under a decision-reliable rule, does the
    portfolio verdict survive?

The audit is deliberately separate from weight construction. It consumes a wide
``date x ticker`` weight frame, builds the same trade list the portfolio project
would face, and prices every child order under several execution rules:

``fixed_10bps``
    The naive backtest assumption.
``immediate`` / ``vwap_5d``
    Fixed schedules, no decision.
``point``
    The schedule that is best at the reference cost model.
``minimax``
    The schedule with the lowest worst-case loss over the ambiguity set.
``minimax_regret``
    The schedule with the lowest worst-case regret.
``certified``
    The dominated schedule if one exists, otherwise minimax regret. This is the
    recommended rule; the record says whether the choice was certified.

The output is a net-of-cost path per rule, a summary table, and a trade-level
audit. The point is not to claim that one rule earns more. It is to show whether
the implementation decision changes the portfolio ranking, how often the choice
is certifiable, and how much ambiguity the portfolio is carrying at each
rebalance.

Costs are charged after the target shares are sized, matching the existing
backtest convention. That keeps the trade list identical across rules, so the
comparison isolates the execution decision rather than changing the portfolio.
The approximation is that the cost does not feed back into the next rebalance's
size; the report states it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from .ambiguity import (
    BASE_AMBIGUITY,
    AmbiguitySet,
    DecisionAudit,
    audit_order,
)
from .config import CostConfig, MarketConfig
from .data import Panel, compute_market_state
from .portfolio import (
    RebalanceRecord,
    Trade,
    performance_summary,
)
from .schedules import make_schedule, schedule_candidates
from .simulator import simulate_order

__all__ = [
    "ImplementationAudit",
    "WeightPathError",
    "audit_weight_history",
    "load_weight_history",
]


class WeightPathError(ValueError):
    """Raised when a target-weight path cannot be aligned or validated."""


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #


def load_weight_history(path: str | Path) -> pd.DataFrame:
    """Load a wide or long target-weight history.

    Wide: ``date,ticker_a,ticker_b,...`` with one row per rebalance.
    Long: ``date,ticker,weight`` with one row per (date, ticker).

    The returned frame is indexed by date and sorted, with one column per
    ticker. Weights must be non-negative and sum to one on every date. A missing
    ticker on a date is treated as a zero weight, not as a missing observation:
    a target-weight file describes the whole book.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    raw = pd.read_csv(path)
    columns = {str(c).lower(): c for c in raw.columns}

    if {"ticker", "weight"} <= set(columns):
        ticker_col = columns["ticker"]
        weight_col = columns["weight"]
        date_col = columns.get("date")
        frame = raw.copy()
        if date_col is None:
            raise WeightPathError("long weights need a date column")
        frame["date"] = pd.to_datetime(frame[date_col])
        frame["ticker"] = frame[ticker_col].astype(str)
        frame["weight"] = frame[weight_col].astype(float)
        if frame.duplicated(["date", "ticker"]).any():
            raise WeightPathError("duplicate (date, ticker) weights")
        wide = frame.pivot(index="date", columns="ticker", values="weight")
    else:
        frame = raw.copy()
        date_col = columns.get("date", frame.columns[0])
        try:
            parsed_dates = pd.to_datetime(frame[date_col])
        except (ValueError, TypeError) as exc:
            raise WeightPathError(
                "wide weights need a date column or a parseable first column"
            ) from exc
        frame = frame.drop(columns=[date_col])
        frame.insert(0, "date", parsed_dates)
        frame = frame.set_index("date")
        wide = frame.apply(pd.to_numeric, errors="raise")

    wide = wide.sort_index()
    wide.index = pd.DatetimeIndex(wide.index)
    wide.columns = [str(c) for c in wide.columns]
    wide = wide.fillna(0.0)
    # Optimizers can return a weight of -1e-15 for a long-only book. Treat that
    # as numerical zero; a real short position is still rejected.
    negative_tolerance = 1e-10
    if (wide < -negative_tolerance).any().any():
        raise WeightPathError("weights must be non-negative")
    wide = wide.clip(lower=0.0)
    totals = wide.sum(axis=1)
    if not np.allclose(totals.to_numpy(dtype=float), 1.0, atol=1e-6):
        bad = totals[~np.isclose(totals, 1.0, atol=1e-6)]
        raise WeightPathError(
            "weights must sum to 1 on every date; "
            f"first bad date: {bad.index[0].date()} ({bad.iloc[0]:.6f})"
        )
    if wide.index.has_duplicates:
        raise WeightPathError("weight history has duplicate dates")
    return wide


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #


@dataclass
class ImplementationAudit:
    """Net-of-cost paths and diagnostics for one weight history."""

    weights: pd.DataFrame
    gross_pv: pd.Series
    paths: dict[str, pd.Series]
    summaries: pd.DataFrame
    records: pd.DataFrame
    trades: pd.DataFrame
    rebalances: list[RebalanceRecord] = field(default_factory=list)

    def net_returns(self, rule: str) -> pd.Series:
        if rule not in self.paths:
            raise KeyError(rule)
        return self.paths[rule].pct_change().dropna()

    def summary(self, rule: str) -> dict[str, float]:
        subset = self.summaries[self.summaries["rule"] == rule]
        if subset.empty:
            raise KeyError(rule)
        return subset.iloc[0].to_dict()


# --------------------------------------------------------------------------- #
# Alignment and trade construction
# --------------------------------------------------------------------------- #


def _execution_dates(
    panel: Panel, weights: pd.DataFrame
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Map each weight date to the first trading day strictly after it.

    The weights are formed at the weight date; execution is the next trading
    day's close. This one-day lag is deliberate: it makes it impossible for the
    execution close to have informed the weight, even if the caller computed the
    weight from a panel that includes that close. If two weight dates map to the
    same trading day, the later weight wins.
    """
    panel_dates = pd.DatetimeIndex(panel.close.index)
    mapping: dict[pd.Timestamp, pd.Timestamp] = {}
    for weight_date in weights.index:
        position = int(panel_dates.searchsorted(weight_date, side="right"))
        if position >= len(panel_dates):
            raise WeightPathError(f"weight date {weight_date.date()} has no trading day after it")
        mapping[panel_dates[position]] = pd.Timestamp(weight_date)
    return sorted(mapping.items())


def _trade_records(
    panel: Panel,
    weights: pd.DataFrame,
    *,
    initial_value: float,
    market_config: MarketConfig,
    end: str | pd.Timestamp | None = None,
) -> tuple[pd.Series, list[RebalanceRecord]]:
    """Build the gross portfolio path and the trade list.

    The target shares are sized on the pre-cost portfolio value. The gross path
    holds those shares between rebalances. Costs are applied later, one rule at a
    time, so the trade list is identical across rules.

    If ``end`` is None, the path runs for one typical rebalance interval after
    the last weight date. Holding the last weights to the end of a much longer
    price panel would dilute the cost drag and change the evaluation period
    without saying so.
    """
    if initial_value <= 0:
        raise WeightPathError("initial_value must be positive")
    tickers = list(panel.tickers)
    missing = sorted(set(weights.columns) - set(tickers))
    if missing:
        raise WeightPathError(f"weight tickers absent from the panel: {missing}")

    aligned = weights.reindex(columns=tickers).fillna(0.0)
    executions = _execution_dates(panel, aligned)
    if not executions:
        raise WeightPathError("no weight dates fall inside the panel")
    execution_dates = [date for date, _ in executions]
    last_execution = execution_dates[-1]
    if len(execution_dates) > 1:
        gaps = np.diff(np.array(execution_dates, dtype="datetime64[D]")).astype(int)
        typical_gap = max(int(np.median(gaps)), 1)
    else:
        typical_gap = 21
    panel_dates = pd.DatetimeIndex(panel.close.index)

    if end is None:
        end_position = min(
            len(panel_dates) - 1,
            int(panel_dates.get_loc(last_execution)) + typical_gap,
        )
        end_date = panel_dates[end_position]
    else:
        end_date = min(pd.Timestamp(end), panel_dates[-1])
        if end_date < last_execution:
            raise WeightPathError("end is before the last weight date")

    shares = pd.Series(0.0, index=tickers)
    records: list[RebalanceRecord] = []
    pv_values: dict[pd.Timestamp, float] = {}
    rebalance_by_date = {date: weight_date for date, weight_date in executions}
    first_date = executions[0][0]

    for date in panel_dates:
        if date < first_date or date > end_date:
            continue
        if date in rebalance_by_date:
            weight_date = rebalance_by_date[date]
            position = int(panel_dates.get_loc(date))
            if position == 0:
                raise WeightPathError("need one trading day of history before the first rebalance")
            previous = panel_dates[position - 1]
            prices = panel.close.loc[date].astype(float)
            if prices.isna().any() or (prices <= 0).any():
                raise WeightPathError(f"non-positive or missing execution price on {date.date()}")

            pv_pre = float((shares * prices).sum())
            if pv_pre <= 0:
                # The first rebalance is funded from cash.
                pv_pre = float(initial_value)
            current_weights = shares * prices / pv_pre
            target = aligned.loc[weight_date].reindex(tickers).fillna(0.0)
            target_shares = target * pv_pre / prices
            delta = target_shares - shares

            state = compute_market_state(panel, previous, market_config)
            state.require_finite(tickers)
            trades = [
                Trade(
                    ticker=ticker,
                    shares=float(delta[ticker]),
                    price=float(prices[ticker]),
                    adv_shares=float(state.adv_shares[ticker]),
                    sigma_daily=float(state.sigma_daily[ticker]),
                    spread_bps=float(state.spread_bps[ticker]),
                )
                for ticker in tickers
                if abs(float(delta[ticker])) > 1e-9
            ]
            records.append(
                RebalanceRecord(
                    date=date,
                    pv_pre=pv_pre,
                    current_weights=current_weights,
                    target_weights=target,
                    trades=trades,
                )
            )
            shares = target_shares
            pv_values[date] = float((shares * prices).sum())
        else:
            pv_values[date] = float((shares * panel.close.loc[date]).sum())

    if not records:
        raise WeightPathError("no rebalances were built")
    gross_pv = pd.Series(pv_values).sort_index()
    # The first point is the funded portfolio value, not zero.
    if len(gross_pv) > 0:
        gross_pv.iloc[0] = float(initial_value)
    return gross_pv, records


# --------------------------------------------------------------------------- #
# Cost rules
# --------------------------------------------------------------------------- #


_RULE_ALIASES = {
    "fixed": "fixed_10bps",
    "fixed_10bps": "fixed_10bps",
    "immediate": "immediate",
    "vwap_5d": "vwap_5d",
    "point": "point",
    "minimax": "minimax",
    "minimax_regret": "minimax_regret",
    "certified": "certified",
}


def _normalise_rules(rules: Iterable[str]) -> tuple[str, ...]:
    out = []
    for rule in rules:
        key = str(rule).lower().strip()
        if key not in _RULE_ALIASES:
            raise WeightPathError(f"unknown execution rule: {rule}")
        out.append(_RULE_ALIASES[key])
    if len(out) != len(set(out)):
        raise WeightPathError("duplicate execution rules")
    return tuple(out)


def _fixed_schedule_cost(
    trade: Trade,
    *,
    schedule_name: str,
    config: CostConfig,
    charge: str,
    risk_multiplier: float,
) -> tuple[float, float, float, str]:
    """Expected cost, risk, charge, and schedule label for a fixed schedule."""
    if schedule_name == "immediate":
        schedule = make_schedule("immediate")
    elif schedule_name == "vwap_5d":
        schedule = make_schedule("vwap", horizon_days=5)
    else:  # pragma: no cover - guarded by caller
        raise WeightPathError(f"unsupported fixed schedule: {schedule_name}")
    result = simulate_order(
        ticker=trade.ticker,
        shares=trade.shares,
        price=trade.price,
        adv_shares=trade.adv_shares,
        sigma_daily=trade.sigma_daily,
        spread_bps=trade.spread_bps,
        schedule=schedule,
        config=config,
    )
    charge_bps = result.expected_cost_bps
    if charge == "risk_adjusted":
        charge_bps += config.risk_aversion * risk_multiplier * result.timing_risk_bps
    return (
        float(result.expected_cost_bps),
        float(result.timing_risk_bps),
        float(charge_bps / 1e4 * trade.notional),
        schedule.name,
    )


def _schedule_cost_from_audit(
    audit: DecisionAudit,
    *,
    schedule_name: str,
    trade: Trade,
    config: CostConfig,
    charge: str,
    risk_multiplier: float,
) -> tuple[float, float, float]:
    """Expected cost, risk, and charge for a schedule already in the audit."""
    index = audit.table.schedule_names.index(schedule_name)
    expected = float(audit.table.expected_cost_bps[index, audit.table.reference_index])
    risk = float(audit.table.timing_risk_bps[index, audit.table.reference_index])
    charge_bps = expected
    if charge == "risk_adjusted":
        charge_bps += config.risk_aversion * risk_multiplier * risk
    return expected, risk, float(charge_bps / 1e4 * trade.notional)


def _choose_rule_schedule(audit: DecisionAudit, rule: str) -> str:
    if rule == "point":
        return audit.point_optimal
    if rule == "minimax":
        return audit.minimax
    if rule == "minimax_regret":
        return audit.minimax_regret
    if rule == "certified":
        return audit.recommended
    raise WeightPathError(f"rule {rule!r} does not use the ambiguity audit")


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #


def audit_weight_history(
    panel: Panel,
    weights: pd.DataFrame,
    *,
    initial_value: float = 250e6,
    rules: Sequence[str] = ("fixed_10bps", "point", "minimax_regret", "certified"),
    ambiguity: AmbiguitySet = BASE_AMBIGUITY,
    risk_aversion: float = 0.05,
    risk_multiplier: float | pd.Series = 1.0,
    certification_tolerance_bps: float = 1.0,
    charge: str = "expected",
    market_config: MarketConfig | None = None,
    cost_config: CostConfig | None = None,
    end: str | pd.Timestamp | None = None,
) -> ImplementationAudit:
    """Audit one target-weight history under several execution rules.

    ``charge="expected"`` charges only expected cost, which is the standard
    implementation-shortfall accounting. ``charge="risk_adjusted"`` also charges
    the decision rule's risk penalty as if it were a cash cost; it is a
    conservative sensitivity, not the primary net return.

    ``certified_share`` and ``max_regret_bps`` are properties of the execution
    audit, not of the rule. They repeat across rules in ``records``; the report
    uses the ``certified`` rule row for the certification summary.
    """
    if charge not in {"expected", "risk_adjusted"}:
        raise WeightPathError("charge must be 'expected' or 'risk_adjusted'")
    market_config = market_config or MarketConfig()
    cost_config = cost_config or CostConfig(risk_aversion=risk_aversion)
    if cost_config.risk_aversion != risk_aversion:
        cost_config = cost_config.with_overrides(risk_aversion=risk_aversion)
    normalised = _normalise_rules(rules)
    needs_audit = bool(set(normalised) & {"point", "minimax", "minimax_regret", "certified"})

    if isinstance(risk_multiplier, pd.Series):
        multiplier_series = risk_multiplier.copy().sort_index()
        multiplier_series.index = pd.DatetimeIndex(multiplier_series.index)
        if multiplier_series.empty:
            raise WeightPathError("risk_multiplier series is empty")
        if not np.isfinite(multiplier_series.to_numpy(dtype=float)).all():
            raise WeightPathError("risk_multiplier series contains non-finite values")
        if (multiplier_series <= 0).any():
            raise WeightPathError("risk_multiplier series must be positive")
    else:
        multiplier_series = None
        scalar_multiplier = float(risk_multiplier)
        if not np.isfinite(scalar_multiplier) or scalar_multiplier <= 0:
            raise WeightPathError("risk_multiplier must be finite and positive")

    gross_pv, records = _trade_records(
        panel,
        weights,
        initial_value=initial_value,
        market_config=market_config,
        end=end,
    )

    cost_by_rule: dict[str, dict[pd.Timestamp, float]] = {rule: {} for rule in normalised}
    records_rows: list[dict[str, object]] = []
    trade_rows: list[dict[str, object]] = []

    for record in records:
        if multiplier_series is None:
            record_multiplier = scalar_multiplier
        else:
            eligible = multiplier_series.loc[: record.date]
            if eligible.empty:
                raise WeightPathError(f"no risk multiplier available at {record.date.date()}")
            record_multiplier = float(eligible.iloc[-1])
        rule_charges = {rule: 0.0 for rule in normalised}
        rule_expected = {rule: 0.0 for rule in normalised}
        rule_risk = {rule: 0.0 for rule in normalised}
        rule_schedules: dict[str, list[str]] = {rule: [] for rule in normalised}
        certified_flags: list[bool] = []
        regrets: list[float] = []
        point_schedules: list[str] = []

        for trade in record.trades:
            audit: DecisionAudit | None = None
            if needs_audit:
                menu = schedule_candidates(
                    abs(trade.shares),
                    trade.adv_shares,
                    horizons=(1, 3, 5),
                    pov_rates=(0.05, 0.10, 0.20),
                )
                audit = audit_order(
                    menu,
                    shares=abs(trade.shares),
                    price=trade.price,
                    adv_shares=trade.adv_shares,
                    sigma_daily=trade.sigma_daily,
                    spread_bps=trade.spread_bps,
                    ambiguity=ambiguity,
                    risk_aversion=risk_aversion,
                    risk_multiplier=record_multiplier,
                    certification_tolerance_bps=certification_tolerance_bps,
                    config=cost_config,
                )
                certified_flags.append(audit.regret_certified)
                regrets.append(audit.worst_case_regret_bps)
                point_schedules.append(audit.point_optimal)

            for rule in normalised:
                if rule == "fixed_10bps":
                    charge_bps = cost_config.fixed_bps
                    expected = charge_bps
                    risk = 0.0
                    schedule = f"fixed_{charge_bps:g}bps"
                    dollars = charge_bps / 1e4 * trade.notional
                elif rule in {"immediate", "vwap_5d"}:
                    expected, risk, dollars, schedule = _fixed_schedule_cost(
                        trade,
                        schedule_name=rule,
                        config=cost_config,
                        charge=charge,
                        risk_multiplier=record_multiplier,
                    )
                    charge_bps = dollars / trade.notional * 1e4
                else:
                    assert audit is not None
                    schedule = _choose_rule_schedule(audit, rule)
                    expected, risk, dollars = _schedule_cost_from_audit(
                        audit,
                        schedule_name=schedule,
                        trade=trade,
                        config=cost_config,
                        charge=charge,
                        risk_multiplier=record_multiplier,
                    )
                    charge_bps = dollars / trade.notional * 1e4

                rule_charges[rule] += dollars
                rule_expected[rule] += expected / 1e4 * trade.notional
                rule_risk[rule] += risk / 1e4 * trade.notional
                rule_schedules[rule].append(schedule)
                trade_rows.append(
                    {
                        "date": record.date,
                        "ticker": trade.ticker,
                        "side": trade.side,
                        "notional": trade.notional,
                        "rule": rule,
                        "schedule": schedule,
                        "expected_bps": expected,
                        "timing_risk_bps": risk,
                        "charge_bps": charge_bps,
                        "charge_dollars": dollars,
                        "risk_multiplier": record_multiplier,
                    }
                )

        for rule in normalised:
            cost_by_rule[rule][record.date] = float(rule_charges[rule])
            records_rows.append(
                {
                    "date": record.date,
                    "rule": rule,
                    "pv_pre": record.pv_pre,
                    "n_trades": len(record.trades),
                    "traded_notional": record.traded_notional,
                    "cost_dollars": float(rule_charges[rule]),
                    "cost_bps": (
                        float(rule_charges[rule]) / record.pv_pre * 1e4
                        if record.pv_pre > 0
                        else float("nan")
                    ),
                    "expected_dollars": float(rule_expected[rule]),
                    "risk_dollars": float(rule_risk[rule]),
                    "risk_multiplier": record_multiplier,
                    "schedules": ";".join(sorted(set(rule_schedules[rule]))),
                    "certified_share": (
                        float(np.mean(certified_flags)) if certified_flags else float("nan")
                    ),
                    "max_regret_bps": (float(np.max(regrets)) if regrets else float("nan")),
                    "mean_regret_bps": (float(np.mean(regrets)) if regrets else float("nan")),
                    "point_optimal": (
                        ";".join(sorted(set(point_schedules))) if point_schedules else ""
                    ),
                }
            )

    paths: dict[str, pd.Series] = {}
    summary_rows: list[dict[str, object]] = []
    for rule in normalised:
        net_values: list[float] = []
        previous_net: float | None = None
        for position, (date, gross) in enumerate(gross_pv.items()):
            charge = cost_by_rule[rule].get(pd.Timestamp(date), 0.0)
            if position == 0:
                net = float(gross) - charge
            else:
                previous_gross = float(gross_pv.iloc[position - 1])
                gross_return = float(gross) / previous_gross - 1.0
                net = float(previous_net) * (1.0 + gross_return) - charge
            net_values.append(net)
            previous_net = net
        net_pv = pd.Series(net_values, index=gross_pv.index)
        paths[rule] = net_pv
        total_cost = float(sum(cost_by_rule[rule].values()))
        summary = performance_summary(net_pv.pct_change().dropna(), net_pv, records, total_cost)
        summary = {"rule": rule, **summary}
        summary_rows.append(summary)

    summaries = pd.DataFrame(summary_rows)
    records_frame = pd.DataFrame(records_rows)
    trades_frame = pd.DataFrame(trade_rows)
    return ImplementationAudit(
        weights=weights,
        gross_pv=gross_pv,
        paths=paths,
        summaries=summaries,
        records=records_frame,
        trades=trades_frame,
        rebalances=records,
    )
