from __future__ import annotations

import numpy as np
import pytest

from execution_lab.ambiguity import (
    BASE_AMBIGUITY,
    CORE_AMBIGUITY,
    STRESS_AMBIGUITY,
    AmbiguityError,
    AmbiguitySet,
    CostScenario,
    LossTable,
    audit_order,
    certification_frontier,
    optimal_schedule_by_scenario,
    schedule_loss_table,
)
from execution_lab.config import CostConfig
from execution_lab.schedules import immediate, vwap
from execution_lab.simulator import simulate_order


def _toy_table(loss: np.ndarray, names=("A", "B", "C"), reference=0) -> LossTable:
    scenarios = tuple(CostScenario(0.5, 1.0) for _ in range(loss.shape[1]))
    zeros = np.zeros_like(loss)
    return LossTable(
        schedule_names=tuple(names),
        scenarios=scenarios,
        expected_cost_bps=zeros,
        timing_risk_bps=zeros,
        loss_bps=loss,
        reference_index=reference,
    )


def test_ambiguity_set_is_deterministic_and_complete():
    scenarios = BASE_AMBIGUITY.scenarios()
    assert len(scenarios) == len(BASE_AMBIGUITY)
    assert len(scenarios) == 25
    assert scenarios[0].impact_exponent == 0.5
    assert {s.impact_k for s in scenarios} == {0.1, 0.25, 0.5, 1.0, 2.0}
    assert {s.spread_multiplier for s in scenarios} == {0.5, 0.75, 1.0, 1.5, 2.0}
    assert BASE_AMBIGUITY.reference() == CostScenario(0.5, 1.0, 0.5)
    assert len(STRESS_AMBIGUITY) == 50


def test_ambiguity_set_validation():
    with pytest.raises(AmbiguityError):
        AmbiguitySet(k_values=())
    with pytest.raises(AmbiguityError):
        AmbiguitySet(k_values=(0.5, -1.0))
    with pytest.raises(AmbiguityError):
        AmbiguitySet(impact_exponents=(0.5, 0.5))


def test_loss_table_rules_on_a_toy_matrix():
    loss = np.array(
        [
            [1.0, 5.0, 5.0],  # A wins only at the reference model
            [2.0, 2.0, 6.0],  # B wins in the middle
            [3.0, 3.0, 3.0],  # C is never best but never bad
        ]
    )
    table = _toy_table(loss)
    assert table.point_optimal() == "A"
    assert table.minimax() == "C"
    assert table.minimax_regret() == "C"
    assert table.certified_set() == ()
    assert table.optimal_by_scenario() == (("A",), ("B",), ("C",))
    regret = table.regret_bps()
    assert np.allclose(regret[:, 0], [0.0, 1.0, 2.0])
    assert table.worst_case_regret().to_dict() == {
        "A": 3.0,
        "B": 3.0,
        "C": 2.0,
    }


def test_dominance_certifies_and_all_rules_agree():
    loss = np.array([[1.0, 1.0, 1.0], [2.0, 2.0, 2.0]])
    table = _toy_table(loss, names=("A", "B"))
    assert table.point_optimal() == "A"
    assert table.minimax() == "A"
    assert table.minimax_regret() == "A"
    assert table.certified_set() == ("A",)
    assert table.worst_case_regret()["A"] == 0.0


def test_tolerance_creates_a_tie_and_a_deterministic_choice():
    loss = np.array([[1.0, 1.0], [1.2, 1.2]])
    table = _toy_table(loss, names=("A", "B"))
    assert table.point_optimal() == "A"
    assert table.certified_set(0.25) == ("A", "B")
    assert table.certified_set(0.0) == ("A",)


def test_schedule_loss_table_matches_simulator_at_reference():
    schedule = vwap(horizon_days=5)
    kwargs = dict(
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
    )
    table = schedule_loss_table([schedule], **kwargs, risk_aversion=0.05)
    result = simulate_order(
        ticker="TEST",
        schedule=schedule,
        config=CostConfig(risk_aversion=0.05),
        **kwargs,
    )
    assert table.expected_cost_bps[0, table.reference_index] == pytest.approx(
        result.expected_cost_bps, rel=1e-12
    )
    assert table.timing_risk_bps[0, table.reference_index] == pytest.approx(
        result.timing_risk_bps, rel=1e-12
    )
    assert table.loss_bps[0, table.reference_index] == pytest.approx(
        result.objective_bps, rel=1e-12
    )


def test_loss_increases_with_impact_and_spread():
    schedule = immediate()
    table = schedule_loss_table(
        [schedule],
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
        ambiguity=BASE_AMBIGUITY,
        risk_aversion=0.0,
    )
    # The scenario grid is ordered spread-major, then k.
    by_k = table.optimal_table().groupby("impact_k")["best_loss_bps"].mean()
    assert by_k.loc[2.0] > by_k.loc[0.1]
    by_spread = table.optimal_table().groupby("spread_multiplier")["best_loss_bps"].mean()
    assert by_spread.loc[2.0] > by_spread.loc[0.5]


def test_spread_multiplier_is_clipped():
    schedule = immediate()
    table = schedule_loss_table(
        [schedule],
        shares=10_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.0,
        spread_bps=80.0,
        ambiguity=AmbiguitySet(k_values=(0.5,), spread_multipliers=(2.0,), impact_exponents=(0.5,)),
        risk_aversion=0.0,
        spread_cap_bps=100.0,
    )
    # 80 * 2 = 160 is capped at 100; half-spread is 50 bps plus commission.
    assert table.expected_cost_bps[0, 0] == pytest.approx(50.0 + 0.5)


def test_audit_order_reports_recommendation_and_regret():
    audit = audit_order(
        [immediate(), vwap(horizon_days=1), vwap(horizon_days=5)],
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
        certification_tolerance_bps=1.0,
    )
    summary = audit.summary()
    assert summary["scenarios"] == 9
    assert audit.recommended in audit.table.schedule_names
    assert audit.worst_case_regret_bps >= 0.0
    assert audit.point_worst_case_regret_bps >= audit.worst_case_regret_bps
    assert summary["certification"] in {"CERTIFIED", "AMBIGUOUS"}
    assert 0.0 <= audit.min_decision_margin_bps <= audit.median_decision_margin_bps


def test_certification_frontier_shape():
    frame = certification_frontier(
        lambda: [immediate(), vwap(horizon_days=1), vwap(horizon_days=5)],
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
        risk_aversions=(0.0, 0.05, 0.2),
        ambiguity=CORE_AMBIGUITY,
    )
    assert len(frame) == 3
    assert {"risk_aversion", "recommended", "certification"} <= set(frame.columns)


def test_optimal_schedule_by_scenario_pivot():
    audit = audit_order(
        [immediate(), vwap(horizon_days=1), vwap(horizon_days=5)],
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
    )
    pivot = optimal_schedule_by_scenario(audit.table)
    assert pivot.shape == (3, 3)
    assert set(pivot.index) == {0.25, 0.5, 1.0}


def test_duplicate_schedule_names_rejected():
    with pytest.raises(AmbiguityError):
        schedule_loss_table(
            [immediate(), immediate()],
            shares=100_000.0,
            price=100.0,
            adv_shares=1_000_000.0,
            sigma_daily=0.01,
            spread_bps=6.0,
        )


def test_bad_inputs_rejected():
    with pytest.raises(AmbiguityError):
        schedule_loss_table(
            [immediate()],
            shares=0.0,
            price=100.0,
            adv_shares=1_000_000.0,
            sigma_daily=0.01,
            spread_bps=6.0,
        )
    with pytest.raises(AmbiguityError):
        audit_order(
            [immediate()],
            shares=100.0,
            price=100.0,
            adv_shares=1_000_000.0,
            sigma_daily=0.01,
            spread_bps=6.0,
            certification_tolerance_bps=-1.0,
        )
