"""Execution Lab — implementation decision reliability.

A daily-data laboratory for the execution decision. It asks whether a schedule
choice is justified over a declared credal set of cost models, whether the risk
model is calibrated out of sample, and whether a portfolio verdict survives
implementation. It is deliberately small: the contribution is the decision
protocol and the audit, not a production execution engine.

Public API
----------
``Panel`` / ``make_synthetic_panel`` / ``load_panel_csv``
    Market data.
``CostConfig`` / ``MarketConfig``
    Frozen model parameters.
``make_schedule`` / ``schedule_candidates``
    Execution schedules.
``simulate_order`` / ``compare_schedules``
    Cost decomposition and schedule comparison.
``audit_order`` / ``AmbiguitySet`` / ``DecisionAudit``
    Decision under cost-model ambiguity.
``audit_weight_history`` / ``load_weight_history``
    Portfolio-weight implementation audit.
``DecisionRecord``
    Portable decision record shared with the portfolio projects.
"""

from __future__ import annotations

__version__ = "0.3.0"

from .ambiguity import (
    BASE_AMBIGUITY,
    CORE_AMBIGUITY,
    STRESS_AMBIGUITY,
    AmbiguitySet,
    DecisionAudit,
    audit_order,
    schedule_loss_table,
)
from .bridge import audit_weight_history, load_weight_history
from .config import CostConfig, MarketConfig
from .data import Panel, compute_market_state, load_panel_csv, make_synthetic_panel
from .decision_record import DecisionRecord, from_audit
from .portfolio import (
    Backtest,
    CostModel,
    apply_cost_model,
    run_backtest,
    run_ranking_experiment,
)
from .risk_calibration import (
    coverage_table,
    realized_vwap_shortfalls,
    summarise_calibration,
    tail_multiplier,
)
from .schedules import Schedule, make_schedule, schedule_candidates
from .simulator import ExecutionResult, compare_schedules, simulate_order

__all__ = [
    "__version__",
    "Panel",
    "MarketConfig",
    "CostConfig",
    "compute_market_state",
    "load_panel_csv",
    "make_synthetic_panel",
    "Schedule",
    "make_schedule",
    "schedule_candidates",
    "ExecutionResult",
    "simulate_order",
    "compare_schedules",
    "Backtest",
    "CostModel",
    "apply_cost_model",
    "run_backtest",
    "run_ranking_experiment",
    "AmbiguitySet",
    "DecisionAudit",
    "BASE_AMBIGUITY",
    "CORE_AMBIGUITY",
    "STRESS_AMBIGUITY",
    "audit_order",
    "schedule_loss_table",
    "audit_weight_history",
    "load_weight_history",
    "DecisionRecord",
    "from_audit",
    "realized_vwap_shortfalls",
    "coverage_table",
    "summarise_calibration",
    "tail_multiplier",
]
