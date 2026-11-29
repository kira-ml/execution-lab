from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from execution_lab.data import Panel
from execution_lab.risk_calibration import (
    CalibrationError,
    coverage_by_regime,
    coverage_table,
    proxy_sensitivity,
    realized_vwap_shortfalls,
    split_by_date,
    split_sensitivity,
    summarise_calibration,
    tail_multiplier,
    tail_multiplier_by_horizon,
)


def _panel(returns: np.ndarray, start: str = "2010-01-04") -> Panel:
    index = pd.bdate_range(start=start, periods=len(returns))
    close = 100.0 * np.exp(np.cumsum(returns))
    close = pd.Series(close, index=index)
    high = close * 1.003
    low = close * 0.997
    volume = pd.Series(1_000_000.0, index=index)
    return Panel(
        close=close.to_frame("A"),
        high=high.to_frame("A"),
        low=low.to_frame("A"),
        open=close.to_frame("A"),
        volume=volume.to_frame("A"),
    )


@pytest.fixture(scope="module")
def gaussian_panel():
    rng = np.random.default_rng(7)
    return _panel(rng.normal(0.0, 0.01, 1_200))


@pytest.fixture(scope="module")
def fat_tailed_panel():
    rng = np.random.default_rng(11)
    returns = rng.standard_t(df=3, size=1_200) * 0.01 / np.sqrt(3.0)
    return _panel(returns)


def test_shortfall_frame_shape_and_columns(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1, 3))
    assert not frame.empty
    assert {
        "date",
        "ticker",
        "horizon",
        "shortfall_bps",
        "predicted_sd_bps",
        "z",
        "price_proxy",
    } <= set(frame.columns)
    assert np.isfinite(frame["z"]).all()
    assert (frame["predicted_sd_bps"] > 0).all()
    assert set(frame["horizon"]) == {1, 3}
    assert (
        frame.groupby("horizon")["date"].apply(lambda values: values.is_monotonic_increasing).all()
    )


def test_split_is_chronological(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    calibration, test = split_by_date(frame, calibration_fraction=0.6)
    assert calibration["date"].max() < test["date"].min()
    assert len(calibration) > 0 and len(test) > 0


def test_gaussian_calibrated_coverage_is_near_nominal(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    table = coverage_table(frame, levels=(0.9,), n_boot=200)
    normal = table[table["method"] == "normal"].iloc[0]
    conformal = table[table["method"] == "conformal"].iloc[0]
    assert 0.84 <= normal["coverage"] <= 0.95
    assert 0.84 <= conformal["coverage"] <= 0.95
    assert normal["mean_width_bps"] > 0
    assert conformal["mean_width_bps"] > 0


def test_fat_tails_conformal_trades_width_for_tail_coverage(fat_tailed_panel):
    frame = realized_vwap_shortfalls(fat_tailed_panel, horizons=(1,))
    table = coverage_table(frame, levels=(0.9,), n_boot=200)
    normal = table[table["method"] == "normal"].iloc[0]
    conformal = table[table["method"] == "conformal"].iloc[0]
    # The fat-tailed calibration inflates the normal scale; conformal is tighter
    # while retaining roughly nominal average coverage.
    assert conformal["mean_width_bps"] < normal["mean_width_bps"]
    assert 0.85 <= conformal["coverage"] <= 0.97


def test_tail_multiplier_increases_with_fat_tails(gaussian_panel, fat_tailed_panel):
    gaussian = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    fat = realized_vwap_shortfalls(fat_tailed_panel, horizons=(1,))
    g_tail = tail_multiplier(gaussian["z"], 0.95)
    f_tail = tail_multiplier(fat["z"], 0.95)
    assert g_tail.cvar > g_tail.var
    assert f_tail.cvar > f_tail.var
    assert f_tail.cvar > g_tail.cvar


def test_summary_reports_model_and_calibrated_coverage(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1, 3))
    summary = summarise_calibration(frame, n_boot=200)
    payload = summary.to_dict()
    assert 0.0 <= payload["model_coverage_90"] <= 1.0
    assert 0.0 <= payload["normal_coverage_90"] <= 1.0
    assert 0.0 <= payload["conformal_coverage_90"] <= 1.0
    assert payload["cvar95"] >= payload["var95"]
    assert payload["width_ratio_90"] > 0


def test_coverage_by_regime(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    table = coverage_by_regime(frame, level=0.9, n_bins=3)
    assert len(table) == 3
    for column in ("coverage_normal", "coverage_conformal"):
        assert table[column].between(0.0, 1.0).all()
    assert table["n"].sum() > 0


def test_proxy_sensitivity(gaussian_panel):
    table = proxy_sensitivity(gaussian_panel, horizons=(1,), n_boot=100)
    assert list(table["price_proxy"]) == ["mid", "typical", "close"]
    assert table["conformal_coverage_90"].between(0.0, 1.0).all()


def test_tail_by_horizon_and_split_sensitivity(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1, 3))
    tails = tail_multiplier_by_horizon(frame)
    assert set(tails["horizon"]) == {1, 3}
    assert (tails["cvar95"] >= tails["var95"]).all()
    split = split_sensitivity(frame, fractions=(0.5, 0.7), level=0.9, n_boot=100)
    assert len(split) == 2 * 3
    assert split["coverage"].between(0.0, 1.0).all()


def test_predicted_risk_is_point_in_time(gaussian_panel):
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    row = frame.iloc[len(frame) // 2]
    ticker, date, horizon = row["ticker"], row["date"], int(row["horizon"])

    perturbed = gaussian_panel
    scale = np.where(perturbed.close.index > date, 2.0, 1.0)
    panel = Panel(
        close=perturbed.close.mul(scale, axis=0),
        high=perturbed.high.mul(scale, axis=0),
        low=perturbed.low.mul(scale, axis=0),
        open=perturbed.open.mul(scale, axis=0),
        volume=perturbed.volume,
    )
    changed = realized_vwap_shortfalls(panel, horizons=(1,))
    before = frame[
        (frame["ticker"] == ticker) & (frame["date"] == date) & (frame["horizon"] == horizon)
    ].iloc[0]
    after = changed[
        (changed["ticker"] == ticker) & (changed["date"] == date) & (changed["horizon"] == horizon)
    ].iloc[0]
    assert before["predicted_sd_bps"] == pytest.approx(after["predicted_sd_bps"])
    assert before["shortfall_bps"] != pytest.approx(after["shortfall_bps"])


def test_invalid_inputs(gaussian_panel):
    with pytest.raises(CalibrationError):
        realized_vwap_shortfalls(gaussian_panel, sigma_window=1)
    with pytest.raises(CalibrationError):
        realized_vwap_shortfalls(gaussian_panel, price_proxy="unknown")
    with pytest.raises(CalibrationError):
        split_by_date(pd.DataFrame(), calibration_fraction=0.6)
    frame = realized_vwap_shortfalls(gaussian_panel, horizons=(1,))
    with pytest.raises(CalibrationError):
        split_by_date(frame, calibration_fraction=0.0)
    with pytest.raises(CalibrationError):
        tail_multiplier([1.0, 2.0], 0.95)
