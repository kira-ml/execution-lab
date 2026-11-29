from __future__ import annotations

import json

import pytest

from execution_lab.ambiguity import CORE_AMBIGUITY, audit_order
from execution_lab.decision_record import DecisionRecord, from_audit
from execution_lab.schedules import immediate, vwap


def _record(**overrides) -> DecisionRecord:
    values = dict(
        project="execution-lab",
        decision_id="test-1",
        as_of="2026-11-29",
        action_set=("immediate", "vwap_5d"),
        chosen_action="vwap_5d",
        decision_rule="minimax_regret",
        loss_units="bps_of_notional",
        ambiguity_set="9_models",
        gate="worst_case_regret<=tolerance",
        tolerance=1.0,
        status="AMBIGUOUS",
        worst_case_regret=3.5,
        evidence_tier="demonstration",
        falsifier="a dominated schedule with lower worst-case regret",
    )
    values.update(overrides)
    return DecisionRecord(**values)


def test_record_roundtrip():
    record = _record()
    payload = record.to_dict()
    assert payload["action_set"] == ["immediate", "vwap_5d"]
    restored = DecisionRecord.from_dict(payload)
    assert restored == record
    assert json.loads(record.to_json())["decision_id"] == "test-1"


def test_record_validation():
    with pytest.raises(ValueError):
        _record(chosen_action="not_in_set")
    with pytest.raises(ValueError):
        _record(status="PASS")
    with pytest.raises(ValueError):
        _record(evidence_tier="vibes")
    with pytest.raises(ValueError):
        _record(tolerance=-1.0)


def test_from_audit():
    audit = audit_order(
        [immediate(), vwap(horizon_days=5)],
        shares=100_000.0,
        price=100.0,
        adv_shares=1_000_000.0,
        sigma_daily=0.01,
        spread_bps=6.0,
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
    )
    record = from_audit(audit, decision_id="order-1", as_of="2026-11-29")
    assert record.chosen_action == audit.recommended
    assert record.status == audit.certification
    assert record.tolerance == audit.certification_tolerance_bps
    assert record.worst_case_regret == pytest.approx(audit.worst_case_regret_bps)
    assert set(record.action_set) == set(audit.table.schedule_names)
