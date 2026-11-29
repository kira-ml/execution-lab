from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from execution_lab.ambiguity import CORE_AMBIGUITY
from execution_lab.bridge import (
    WeightPathError,
    audit_weight_history,
    load_weight_history,
)
from execution_lab.portfolio import month_end_dates


def _weight_history(panel, n_dates=4, strategy="equal_weight"):
    from execution_lab.portfolio import strategy_weights

    dates = month_end_dates(panel.close.index, panel.close.index[300], panel.close.index[-1])[
        :n_dates
    ]
    rows = {}
    for date in dates:
        rows[date] = strategy_weights(strategy, panel.close.loc[:date])
    return pd.DataFrame(rows).T


def test_load_weight_history_wide_and_long(tmp_path):
    wide_path = tmp_path / "wide.csv"
    pd.DataFrame({"date": ["2024-01-31", "2024-02-29"], "A": [0.6, 0.5], "B": [0.4, 0.5]}).to_csv(
        wide_path, index=False
    )
    wide = load_weight_history(wide_path)
    assert list(wide.columns) == ["A", "B"]
    assert wide.loc[pd.Timestamp("2024-01-31"), "A"] == pytest.approx(0.6)
    assert wide.sum(axis=1).to_numpy() == pytest.approx([1.0, 1.0])

    long_path = tmp_path / "long.csv"
    pd.DataFrame(
        {
            "date": ["2024-01-31", "2024-01-31", "2024-02-29", "2024-02-29"],
            "ticker": ["A", "B", "A", "B"],
            "weight": [0.6, 0.4, 0.5, 0.5],
        }
    ).to_csv(long_path, index=False)
    long = load_weight_history(long_path)
    pd.testing.assert_frame_equal(long, wide, check_freq=False)


def test_load_weight_history_rejects_bad_sum(tmp_path):
    path = tmp_path / "bad.csv"
    pd.DataFrame({"date": ["2024-01-31"], "A": [0.6], "B": [0.5]}).to_csv(path, index=False)
    with pytest.raises(WeightPathError):
        load_weight_history(path)


def test_load_weight_history_accepts_numerical_zero(tmp_path):
    path = tmp_path / "tiny.csv"
    pd.DataFrame({"date": ["2024-01-31"], "A": [1.0 + 1e-15], "B": [-1e-15]}).to_csv(
        path, index=False
    )
    loaded = load_weight_history(path)
    assert loaded.loc[pd.Timestamp("2024-01-31"), "B"] == 0.0
    assert loaded.sum(axis=1).iloc[0] == pytest.approx(1.0)


def test_load_weight_history_rejects_negative(tmp_path):
    path = tmp_path / "bad.csv"
    pd.DataFrame({"date": ["2024-01-31"], "A": [1.1], "B": [-0.1]}).to_csv(path, index=False)
    with pytest.raises(WeightPathError):
        load_weight_history(path)


def test_audit_weight_history_builds_paths_and_records(panel):
    weights = _weight_history(panel, n_dates=4)
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=10e6,
        rules=("fixed_10bps", "point", "minimax_regret", "certified"),
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
        certification_tolerance_bps=1.0,
    )
    assert len(audit.rebalances) == 4
    assert set(audit.paths) == {"fixed_10bps", "point", "minimax_regret", "certified"}
    assert len(audit.summaries) == 4
    assert not audit.records.empty
    assert not audit.trades.empty
    assert audit.gross_pv.iloc[0] == pytest.approx(10e6)
    for rule, path in audit.paths.items():
        assert len(path) == len(audit.gross_pv)
        assert path.iloc[-1] < audit.gross_pv.iloc[-1], rule
        assert audit.summary(rule)["sharpe"] == pytest.approx(audit.summary(rule)["sharpe"])


def test_rules_produce_different_costs(panel):
    weights = _weight_history(panel, n_dates=4)
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=10e6,
        rules=("fixed_10bps", "immediate", "vwap_5d", "point", "certified"),
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
    )
    totals = audit.summaries.set_index("rule")["total_cost"]
    assert totals["fixed_10bps"] > 0
    assert totals["immediate"] > 0
    assert totals["vwap_5d"] > 0
    assert len(set(np.round(totals.to_numpy(), 6))) > 1


def test_certified_share_and_regret_are_reported(panel):
    weights = _weight_history(panel, n_dates=4)
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=10e6,
        rules=("certified",),
        ambiguity=CORE_AMBIGUITY,
        risk_aversion=0.05,
    )
    records = audit.records
    assert records["certified_share"].between(0.0, 1.0).all()
    assert (records["max_regret_bps"] >= 0).all()
    assert (records["mean_regret_bps"] >= 0).all()


def test_weights_are_executed_after_the_weight_date(panel):
    weights = _weight_history(panel, n_dates=3)
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=10e6,
        rules=("fixed_10bps",),
    )
    first_weight_date = weights.index[0]
    first_execution = audit.rebalances[0].date
    assert first_execution > first_weight_date
    assert (
        first_execution
        == panel.close.index[panel.close.index.searchsorted(first_weight_date, side="right")]
    )


def test_audit_window_matches_weight_history(panel):
    weights = _weight_history(panel, n_dates=3)
    audit = audit_weight_history(panel, weights, rules=("fixed_10bps",))
    assert audit.gross_pv.index[-1] < panel.close.index[-1]
    assert audit.gross_pv.index[-1] > audit.rebalances[-1].date


def test_expanding_risk_multiplier_is_point_in_time(panel):
    weights = _weight_history(panel, n_dates=4)
    dates = weights.index
    series = pd.Series([2.0, 3.0], index=[dates[0], dates[2]])
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=10e6,
        rules=("certified",),
        ambiguity=CORE_AMBIGUITY,
        risk_multiplier=series,
    )
    records = audit.records[audit.records["rule"] == "certified"].sort_values("date")
    assert records["risk_multiplier"].tolist() == [2.0, 2.0, 3.0, 3.0]


def test_missing_ticker_rejected(panel):
    dates = month_end_dates(panel.close.index, panel.close.index[300], panel.close.index[-1])[:2]
    weights = pd.DataFrame({"NOT_IN_PANEL": [1.0, 1.0]}, index=dates)
    with pytest.raises(WeightPathError):
        audit_weight_history(panel, weights, initial_value=10e6)


def test_weight_date_after_panel_rejected(panel):
    weights = pd.DataFrame({"SPY": [1.0]}, index=[panel.close.index[-1] + pd.Timedelta(days=10)])
    with pytest.raises(WeightPathError):
        audit_weight_history(panel, weights, initial_value=10e6)


def test_unknown_rule_rejected(panel):
    weights = _weight_history(panel, n_dates=2)
    with pytest.raises(WeightPathError):
        audit_weight_history(panel, weights, rules=("not_a_rule",))
