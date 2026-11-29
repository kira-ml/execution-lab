"""Product service layer: run the decision engine and persist the audit.

The Streamlit app talks to this module, not directly to the algorithm modules.
That keeps the audit, persistence, and reproducibility contract in one place.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from . import __version__
from .ambiguity import (
    BASE_AMBIGUITY,
    CORE_AMBIGUITY,
    STRESS_AMBIGUITY,
    AmbiguitySet,
    DecisionAudit,
    audit_order,
)
from .bridge import ImplementationAudit, audit_weight_history
from .db import Database, NotFoundError
from .decision_record import from_audit
from .risk_calibration import realized_vwap_shortfalls, summarise_calibration
from .schedules import schedule_candidates

__all__ = [
    "AMBIGUITY_SETS",
    "OrderDecisionResult",
    "PortfolioAuditResult",
    "ReproductionResult",
    "calibrate_risk_multiplier",
    "reproduce_order_run",
    "run_order_decision",
    "run_portfolio_audit",
]


AMBIGUITY_SETS: dict[str, AmbiguitySet] = {
    "core": CORE_AMBIGUITY,
    "base": BASE_AMBIGUITY,
    "stress": STRESS_AMBIGUITY,
}


@dataclass
class OrderDecisionResult:
    run_id: int
    run_hash: str
    audit: DecisionAudit
    record: dict[str, Any]
    summary: dict[str, Any]
    parameters: dict[str, Any]


@dataclass
class PortfolioAuditResult:
    run_id: int
    run_hash: str
    audit: ImplementationAudit
    summary: dict[str, Any]
    parameters: dict[str, Any]


@dataclass
class ReproductionResult:
    original_run_id: int
    replayed: OrderDecisionResult
    original_run_hash: str
    matches: bool


def _as_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    return pd.Timestamp(value).date()


def _ambiguity(name: str) -> AmbiguitySet:
    try:
        return AMBIGUITY_SETS[name]
    except KeyError as exc:
        raise ValueError(f"unknown ambiguity set: {name}") from exc


def _scenario_records(audit: DecisionAudit) -> list[dict[str, Any]]:
    records = []
    reference_index = audit.table.reference_index
    for index, scenario in enumerate(audit.table.scenarios):
        records.append(
            {
                "scenario_id": int(index),
                "impact_k": float(scenario.impact_k),
                "spread_multiplier": float(scenario.spread_multiplier),
                "impact_exponent": float(scenario.impact_exponent),
                "is_reference": bool(index == reference_index),
            }
        )
    return records


def _loss_records(audit: DecisionAudit) -> list[dict[str, Any]]:
    table = audit.table
    regret = table.regret_bps()
    optimal = table.optimal_by_scenario()
    records = []
    for i, schedule in enumerate(table.schedule_names):
        for j, _scenario in enumerate(table.scenarios):
            records.append(
                {
                    "scenario_id": int(j),
                    "schedule": schedule,
                    "expected_cost_bps": float(table.expected_cost_bps[i, j]),
                    "timing_risk_bps": float(table.timing_risk_bps[i, j]),
                    "loss_bps": float(table.loss_bps[i, j]),
                    "regret_bps": float(regret[i, j]),
                    "is_optimal": bool(schedule in optimal[j]),
                }
            )
    return records


def _clean_record(record: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, (pd.Timestamp,)):
            clean[key] = value.date()
        elif isinstance(value, (np.integer,)):
            clean[key] = int(value)
        elif isinstance(value, (np.floating,)):
            value = float(value)
            clean[key] = None if not math.isfinite(value) else value
        elif isinstance(value, float):
            clean[key] = None if not math.isfinite(value) else value
        elif pd.isna(value) if not isinstance(value, (list, tuple, dict)) else False:
            clean[key] = None
        else:
            clean[key] = value
    return clean


def _rebalance_records(audit: ImplementationAudit) -> list[dict[str, Any]]:
    if audit.records.empty:
        return []
    frame = audit.records.rename(columns={"date": "rebalance_date"})
    columns = [
        "rebalance_date",
        "rule",
        "pv_pre",
        "n_trades",
        "traded_notional",
        "cost_dollars",
        "cost_bps",
        "risk_multiplier",
        "certified_share",
        "max_regret_bps",
        "point_optimal",
        "schedules",
    ]
    return [_clean_record(record) for record in frame[columns].to_dict("records")]


def _trade_records(audit: ImplementationAudit) -> list[dict[str, Any]]:
    if audit.trades.empty:
        return []
    frame = audit.trades.rename(columns={"date": "rebalance_date"})
    columns = [
        "rebalance_date",
        "rule",
        "ticker",
        "side",
        "schedule",
        "notional",
        "expected_bps",
        "timing_risk_bps",
        "charge_bps",
        "risk_multiplier",
    ]
    return [_clean_record(record) for record in frame[columns].to_dict("records")]


def _evidence_tier(dataset: dict[str, Any]) -> str:
    source = str(dataset.get("source", "")).lower()
    return "demonstration" if "synthetic" in source else "local-validation"


def run_order_decision(
    db: Database,
    dataset_id: int,
    *,
    ticker: str,
    as_of: str | date,
    shares: float,
    price: float,
    adv_shares: float,
    sigma_daily: float,
    spread_bps: float,
    ambiguity: str = "base",
    risk_aversion: float = 0.05,
    risk_multiplier: float = 1.0,
    certification_tolerance_bps: float = 1.0,
    label: str | None = None,
    parent_run_id: int | None = None,
) -> OrderDecisionResult:
    """Run one order audit, persist the run, and return the audit object."""
    dataset = db.get_dataset(dataset_id)
    panel = db.load_panel(dataset_id)
    if ticker not in panel.tickers:
        raise ValueError(f"ticker {ticker!r} is not in dataset {dataset_id}")
    as_of_ts = pd.Timestamp(as_of)
    if as_of_ts not in panel.close.index:
        raise ValueError(f"{as_of_ts.date()} is not a trading date in the dataset")
    if shares <= 0 or price <= 0 or adv_shares <= 0 or sigma_daily <= 0:
        raise ValueError("shares, price, ADV, and sigma must be positive")
    if spread_bps < 0:
        raise ValueError("spread_bps must be non-negative")
    if certification_tolerance_bps < 0:
        raise ValueError("certification_tolerance_bps must be non-negative")
    if risk_multiplier <= 0:
        raise ValueError("risk_multiplier must be positive")

    ambiguity_set = _ambiguity(ambiguity)
    menu = schedule_candidates(shares, adv_shares)
    audit = audit_order(
        menu,
        shares=shares,
        price=price,
        adv_shares=adv_shares,
        sigma_daily=sigma_daily,
        spread_bps=spread_bps,
        ambiguity=ambiguity_set,
        risk_aversion=risk_aversion,
        risk_multiplier=risk_multiplier,
        certification_tolerance_bps=certification_tolerance_bps,
    )
    summary = audit.summary()
    parameters = {
        "ticker": ticker,
        "as_of": str(as_of_ts.date()),
        "shares": float(shares),
        "price": float(price),
        "adv_shares": float(adv_shares),
        "sigma_daily": float(sigma_daily),
        "spread_bps": float(spread_bps),
        "ambiguity": ambiguity,
        "risk_aversion": float(risk_aversion),
        "risk_multiplier": float(risk_multiplier),
        "certification_tolerance_bps": float(certification_tolerance_bps),
        "schedule_menu": [schedule.name for schedule in menu],
        "dataset_hash": dataset["content_hash"],
    }
    record = from_audit(
        audit,
        decision_id=f"order-{dataset_id}-{ticker}-{as_of_ts.date()}-{uuid.uuid4().hex[:8]}",
        as_of=str(as_of_ts.date()),
        ambiguity_label=ambiguity,
        evidence_tier=_evidence_tier(dataset),
        manifest_hash=dataset["content_hash"],
    ).to_dict()
    run_hash = db.compute_run_hash(
        dataset_hash=dataset["content_hash"],
        parameters=parameters,
        package_version=__version__,
    )
    run_id = db.insert_order_run(
        dataset_id=dataset_id,
        parameters=parameters,
        summary=summary,
        decision_record=record,
        manifest_hash=dataset["content_hash"],
        run_hash=run_hash,
        package_version=__version__,
        label=label,
        parent_run_id=parent_run_id,
        scenarios=_scenario_records(audit),
        losses=_loss_records(audit),
    )
    return OrderDecisionResult(
        run_id=run_id,
        run_hash=run_hash,
        audit=audit,
        record=record,
        summary=summary,
        parameters=parameters,
    )


def run_portfolio_audit(
    db: Database,
    dataset_id: int,
    weight_history_id: int,
    *,
    aum: float = 250e6,
    rules: tuple[str, ...] = (
        "fixed_10bps",
        "point",
        "minimax_regret",
        "certified",
    ),
    ambiguity: str = "base",
    risk_aversion: float = 0.05,
    risk_multiplier: float = 1.0,
    certification_tolerance_bps: float = 1.0,
    label: str | None = None,
    parent_run_id: int | None = None,
) -> PortfolioAuditResult:
    """Run the implementation bridge on a stored weight history and persist it."""
    if aum <= 0:
        raise ValueError("AUM must be positive")
    if not rules:
        raise ValueError("at least one execution rule is required")
    dataset = db.get_dataset(dataset_id)
    weight_meta = db.list_weight_histories()
    match = weight_meta[weight_meta["weight_history_id"] == weight_history_id]
    if match.empty:
        raise NotFoundError(f"weight history {weight_history_id} not found")
    weight_hash = str(match.iloc[0]["content_hash"])
    panel = db.load_panel(dataset_id)
    weights = db.load_weight_history(weight_history_id)
    ambiguity_set = _ambiguity(ambiguity)
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=aum,
        rules=rules,
        ambiguity=ambiguity_set,
        risk_aversion=risk_aversion,
        risk_multiplier=risk_multiplier,
        certification_tolerance_bps=certification_tolerance_bps,
        charge="expected",
    )
    summaries = audit.summaries.copy()
    certified = audit.records[audit.records["rule"] == "certified"]
    certified_share = (
        float(certified["certified_share"].mean()) if not certified.empty else float("nan")
    )
    certified_row = summaries[summaries["rule"] == "certified"]
    if certified_row.empty:
        certified_row = summaries.iloc[[0]]
    headline = certified_row.iloc[0].to_dict()
    summary = {
        "rules": summaries.to_dict(orient="records"),
        "recommended_rule": "certified" if not certified.empty else str(headline["rule"]),
        "sharpe": float(headline["sharpe"]),
        "annual_return": float(headline["annual_return"]),
        "max_drawdown": float(headline["max_drawdown"]),
        "cost_drag_bps": float(headline["cost_drag_bps"]),
        "avg_cost_bps": float(headline["avg_cost_bps"]),
        "turnover": float(headline["turnover"]),
        "certified_share": certified_share,
        "n_rebalances": int(len(audit.rebalances)),
        "dataset_hash": dataset["content_hash"],
        "weight_hash": weight_hash,
    }
    parameters = {
        "aum": float(aum),
        "rules": list(rules),
        "ambiguity": ambiguity,
        "risk_aversion": float(risk_aversion),
        "risk_multiplier": float(risk_multiplier),
        "certification_tolerance_bps": float(certification_tolerance_bps),
        "dataset_hash": dataset["content_hash"],
        "weight_hash": weight_hash,
    }
    run_hash = db.compute_run_hash(
        dataset_hash=dataset["content_hash"],
        weight_hash=weight_hash,
        parameters=parameters,
        package_version=__version__,
    )
    run_id = db.insert_portfolio_run(
        dataset_id=dataset_id,
        weight_history_id=weight_history_id,
        parameters=parameters,
        summary=summary,
        manifest_hash=dataset["content_hash"],
        run_hash=run_hash,
        package_version=__version__,
        label=label,
        parent_run_id=parent_run_id,
        rebalances=_rebalance_records(audit),
        trades=_trade_records(audit),
    )
    return PortfolioAuditResult(
        run_id=run_id,
        run_hash=run_hash,
        audit=audit,
        summary=summary,
        parameters=parameters,
    )


def calibrate_risk_multiplier(
    db: Database,
    dataset_id: int,
    *,
    horizons: tuple[int, ...] = (1, 3, 5),
    price_proxy: str = "mid",
) -> dict[str, Any]:
    """Calibrate the empirical CVaR multiplier on a stored dataset.

    This is deliberately a separate, explicit action: calibration can take tens
    of seconds, and its result should be visible before it enters a decision.
    """
    panel = db.load_panel(dataset_id)
    frame = realized_vwap_shortfalls(panel, horizons=horizons, price_proxy=price_proxy)
    summary = summarise_calibration(frame, n_boot=200)
    return {
        **summary.to_dict(),
        "price_proxy": price_proxy,
        "horizons": list(horizons),
    }


def reproduce_order_run(db: Database, run_id: int) -> ReproductionResult:
    """Replay an order run from its stored parameters and dataset."""
    run = db.get_run(run_id)
    if run["run_type"] != "order_decision":
        raise ValueError("only order-decision runs can be replayed")
    parameters = dict(run["parameters"])
    original_hash = str(run["run_hash"])
    replayed = run_order_decision(
        db,
        int(run["dataset_id"]),
        ticker=parameters["ticker"],
        as_of=parameters["as_of"],
        shares=float(parameters["shares"]),
        price=float(parameters["price"]),
        adv_shares=float(parameters["adv_shares"]),
        sigma_daily=float(parameters["sigma_daily"]),
        spread_bps=float(parameters["spread_bps"]),
        ambiguity=parameters["ambiguity"],
        risk_aversion=float(parameters["risk_aversion"]),
        risk_multiplier=float(parameters["risk_multiplier"]),
        certification_tolerance_bps=float(parameters["certification_tolerance_bps"]),
        label=f"Replay of run {run_id}",
        parent_run_id=run_id,
    )
    return ReproductionResult(
        original_run_id=run_id,
        replayed=replayed,
        original_run_hash=original_hash,
        matches=bool(original_hash == replayed.run_hash),
    )
