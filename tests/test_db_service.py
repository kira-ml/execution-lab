from __future__ import annotations

import os
import uuid

import numpy as np
import pandas as pd
import pytest

from execution_lab.data import compute_market_state, make_synthetic_panel
from execution_lab.db import Database, DatasetExistsError, NotFoundError
from execution_lab.service import (
    reproduce_order_run,
    run_order_decision,
    run_portfolio_audit,
)

TEST_URL = os.environ.get("EXECUTION_LAB_TEST_DATABASE_URL")
if not TEST_URL:
    pytest.skip(
        "set EXECUTION_LAB_TEST_DATABASE_URL to run PostgreSQL integration tests",
        allow_module_level=True,
    )

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db():
    database = Database(TEST_URL)
    database.ensure_schema()
    return database


@pytest.fixture(scope="module")
def panel():
    return make_synthetic_panel(periods=320, start="2021-01-04")


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _dataset(db: Database, panel, prefix: str = "test-panel") -> int:
    return db.insert_dataset(_name(prefix), panel, source="synthetic:test")


def _order_kwargs(panel, ticker: str | None = None):
    asof = panel.close.index[-1]
    state = compute_market_state(panel, asof)
    symbol = ticker or str((state.adv_shares * state.price).idxmin())
    shares = 0.10 * float(state.adv_shares[symbol])
    return dict(
        ticker=symbol,
        as_of=asof,
        shares=shares,
        price=float(state.price[symbol]),
        adv_shares=float(state.adv_shares[symbol]),
        sigma_daily=float(state.sigma_daily[symbol]),
        spread_bps=float(state.spread_bps[symbol]),
        ambiguity="base",
        risk_aversion=0.05,
        risk_multiplier=1.0,
        certification_tolerance_bps=1.0,
    )


def test_dataset_roundtrip_and_idempotence(db, panel):
    dataset_id = _dataset(db, panel)
    loaded = db.load_panel(dataset_id)
    assert loaded.close.shape == panel.close.shape
    assert list(loaded.tickers) == list(panel.tickers)
    assert np.allclose(loaded.close.to_numpy(), panel.close.to_numpy())
    assert loaded.content_hash() == panel.content_hash()
    assert (
        db.insert_dataset(db.get_dataset(dataset_id)["name"], panel, source="synthetic:test")
        == dataset_id
    )


def test_dataset_name_conflict_rejected(db, panel):
    name = _name("conflict")
    db.insert_dataset(name, panel, source="synthetic:test")
    other = make_synthetic_panel(periods=320, start="2021-01-04", seed=99)
    with pytest.raises(DatasetExistsError):
        db.insert_dataset(name, other, source="synthetic:test")


def test_order_run_persists_losses_and_replays(db, panel):
    dataset_id = _dataset(db, panel)
    result = run_order_decision(db, dataset_id, **_order_kwargs(panel), label="integration order")
    assert result.run_id > 0
    run = db.get_run(result.run_id)
    assert run["run_type"] == "order_decision"
    assert run["status"] == "completed"
    assert run["decision_record"]["status"] in {"CERTIFIED", "AMBIGUOUS"}
    assert run["parameters"]["dataset_hash"] == db.get_dataset(dataset_id)["content_hash"]

    scenarios = db.get_decision_scenarios(result.run_id)
    losses = db.get_decision_losses(result.run_id)
    assert len(scenarios) == 25
    assert len(losses) == 25 * len(result.audit.table.schedule_names)
    assert losses["regret_bps"].max() >= 0

    replay = reproduce_order_run(db, result.run_id)
    assert replay.matches
    assert replay.replayed.run_hash == result.run_hash
    assert replay.replayed.run_id != result.run_id


def test_portfolio_run_persists_bridge_records(db, panel):
    dataset_id = _dataset(db, panel)
    dates = panel.close.index[[250, 270, 290]]
    weights = pd.DataFrame(1.0 / len(panel.tickers), index=dates, columns=panel.tickers)
    weight_id = db.insert_weight_history(_name("weights"), weights, source="integration test")
    result = run_portfolio_audit(
        db,
        dataset_id,
        weight_id,
        aum=10e6,
        rules=("fixed_10bps", "certified"),
        ambiguity="core",
        risk_aversion=0.05,
        risk_multiplier=1.0,
        certification_tolerance_bps=1.0,
        label="integration bridge",
    )
    assert result.run_id > 0
    run = db.get_run(result.run_id)
    assert run["run_type"] == "portfolio_audit"
    assert run["summary"]["n_rebalances"] == 3
    rebalances = db.get_implementation_rebalances(result.run_id)
    trades = db.get_implementation_trades(result.run_id)
    assert len(rebalances) == 3 * 2
    assert len(trades) == 3 * 2 * len(panel.tickers)
    assert rebalances["cost_dollars"].sum() > 0


def test_missing_dataset_raises(db):
    with pytest.raises(NotFoundError):
        db.get_dataset(999_999_999)


def test_safe_url_redacts_password():
    database = Database("postgresql+psycopg://user:secret@localhost:5432/example")
    assert "secret" not in database.safe_url
    assert "user" in database.safe_url
