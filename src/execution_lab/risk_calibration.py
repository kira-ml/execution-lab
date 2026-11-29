"""Out-of-sample calibration of execution risk.

The simulator's timing-risk term is a model, not a measurement:

    timing_risk_bps = sigma_bps * sqrt(x' M x),

with a zero-drift random walk and a normal 95% multiplier for VaR/CVaR. Daily
OHLCV cannot identify market impact, but it *can* test the risk model. For every
historical arrival date we can compute a realised VWAP over the next ``h`` days
using observed prices and volumes, and compare the realised shortfall with the
predicted standard deviation. The result is a standardised residual

    z = shortfall_bps / predicted_sd_bps.

If the model is calibrated, ``z`` should have dispersion near one, and a nominal
90% interval should cover about 90% of held-out dates. If it does not, the normal
multiplier is wrong and the schedule decision is using a false risk price.

Two intervals are compared:

``normal``
    ``median(z_cal) +/- z_{1-alpha/2} * sd(z_cal)``. This keeps the model's
    location-scale form but corrects the scale on the calibration window.
``conformal``
    A split-conformal interval on the absolute centred residual. It has a
    finite-sample marginal coverage guarantee under exchangeability; financial
    time series are not exchangeable, so the guarantee is reported as an
    approximation and the empirical coverage is measured on a later window.

The calibration is for the *risk* component only. The mean shortfall contains
drift and impact, and daily data cannot separate them, so the module does not
claim a calibrated expected cost. That distinction is the point: the lab's
expected-cost model remains unidentified, while its risk model is testable.

This is the execution analogue of the uncertainty project's coverage audit, but
the object is different: the interval is over execution shortfall, not over a
forecast mean, and the calibration is temporal rather than cross-sectional.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import NormalDist
from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from .data import Panel
from .schedules import vwap

__all__ = [
    "CalibrationSummary",
    "TailMultiplier",
    "coverage_by_regime",
    "coverage_table",
    "proxy_sensitivity",
    "realized_vwap_shortfalls",
    "split_by_date",
    "split_sensitivity",
    "summarise_calibration",
    "tail_multiplier",
    "tail_multiplier_by_horizon",
]


class CalibrationError(ValueError):
    """Raised when a calibration input or split is invalid."""


# --------------------------------------------------------------------------- #
# Realised shortfall
# --------------------------------------------------------------------------- #


def _schedule_variance(horizon_days: int) -> float:
    """``x' M x`` for a daily VWAP with equal day weights."""
    schedule = vwap(horizon_days=horizon_days, bins_per_day=1)
    times = schedule.times_days
    covariance = np.minimum.outer(times, times)
    return float(schedule.fractions @ covariance @ schedule.fractions)


def realized_vwap_shortfalls(
    panel: Panel,
    *,
    horizons: Iterable[int] = (1, 3, 5),
    sigma_window: int = 20,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
    min_history: int | None = None,
    price_proxy: str = "mid",
) -> pd.DataFrame:
    """Realised VWAP shortfall versus the model's predicted standard deviation.

    The execution window is the ``h`` trading days *after* the arrival close. The
    execution price is the volume-weighted average of a within-day price proxy:

    ``mid``
        ``(high + low) / 2``. The default, because its timing is closest to the
        midpoint assumption in the risk model.
    ``typical``
        ``(high + low + close) / 3``. A common VWAP proxy, but it leans toward
        the close and therefore carries more end-of-day risk.
    ``close``
        The daily close. The most conservative proxy and the easiest to audit,
        but it makes the realised shortfall look riskier than an intraday VWAP.

    This is an ex-post benchmark, not a tradable schedule: it uses the volume
    that was realised after the arrival decision.

    The predicted SD uses volatility through the arrival close and the same
    daily-VWAP time weights as the realised benchmark. The result is one row per
    (arrival date, ticker, horizon).
    """
    if sigma_window < 2:
        raise CalibrationError("sigma_window must be at least 2")
    min_history = sigma_window + 1 if min_history is None else int(min_history)
    if min_history < sigma_window:
        raise CalibrationError("min_history cannot be shorter than sigma_window")
    horizons = tuple(int(h) for h in horizons)
    if price_proxy not in {"mid", "typical", "close"}:
        raise CalibrationError("price_proxy must be 'mid', 'typical', or 'close'")

    index = pd.DatetimeIndex(panel.close.index)
    start_ts = index[0] if start is None else pd.Timestamp(start)
    end_ts = index[-1] if end is None else pd.Timestamp(end)
    if start_ts >= end_ts:
        raise CalibrationError("start must be before end")

    rows: list[dict[str, float | str | pd.Timestamp | int]] = []
    for ticker in panel.tickers:
        prices = panel.close[ticker].astype(float)
        volumes = panel.volume[ticker].astype(float)
        if price_proxy == "mid":
            execution_prices = (panel.high[ticker] + panel.low[ticker]) / 2.0
        elif price_proxy == "typical":
            execution_prices = (panel.high[ticker] + panel.low[ticker] + panel.close[ticker]) / 3.0
        else:
            execution_prices = panel.close[ticker]
        returns = prices.pct_change(fill_method=None)
        sigma = returns.rolling(sigma_window, min_periods=sigma_window).std(ddof=1)
        valid = (
            prices.notna()
            & volumes.notna()
            & execution_prices.notna()
            & sigma.notna()
            & (sigma > 0)
        )

        for horizon in horizons:
            if horizon < 1:
                raise CalibrationError("horizons must be positive integers")
            variance = _schedule_variance(horizon)
            scale = float(np.sqrt(max(variance, 0.0)))

            # The last arrival date must leave a complete execution window.
            last = len(index) - horizon
            first = min_history
            for position in range(first, last):
                date = index[position]
                if date < start_ts or date > end_ts:
                    continue
                if not bool(valid.iloc[position]):
                    continue
                window_prices = execution_prices.iloc[position + 1 : position + horizon + 1]
                window_volumes = volumes.iloc[position + 1 : position + horizon + 1]
                total_volume = float(window_volumes.sum())
                if total_volume <= 0 or window_prices.isna().any():
                    continue
                arrival = float(prices.iloc[position])
                execution = float(
                    np.dot(window_prices.to_numpy(), window_volumes.to_numpy()) / total_volume
                )
                if arrival <= 0 or execution <= 0:
                    continue

                shortfall_bps = (execution / arrival - 1.0) * 1e4
                predicted_sd_bps = float(sigma.iloc[position]) * 1e4 * scale
                if predicted_sd_bps <= 0:
                    continue

                rows.append(
                    {
                        "date": date,
                        "ticker": ticker,
                        "horizon": int(horizon),
                        "arrival_price": arrival,
                        "execution_price": execution,
                        "shortfall_bps": shortfall_bps,
                        "predicted_sd_bps": predicted_sd_bps,
                        "z": shortfall_bps / predicted_sd_bps,
                        "sigma_daily": float(sigma.iloc[position]),
                        "price_proxy": price_proxy,
                    }
                )

    if not rows:
        raise CalibrationError("no complete shortfall observations in the window")
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["horizon"] = frame["horizon"].astype(int)
    frame = frame[np.isfinite(frame["z"]) & np.isfinite(frame["predicted_sd_bps"])]
    if frame.empty:
        raise CalibrationError("no finite standardised residuals")
    return frame.sort_values(["horizon", "date", "ticker"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Split and intervals
# --------------------------------------------------------------------------- #


def split_by_date(
    frame: pd.DataFrame,
    *,
    calibration_fraction: float = 0.6,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Chronological split at the date level.

    All tickers and horizons on a date go to the same side. Splitting by row
    instead would leak the same date into both windows and would make the test
    coverage look better than it is.
    """
    if not 0 < calibration_fraction < 1:
        raise CalibrationError("calibration_fraction must be in (0, 1)")
    required = {"date", "z", "predicted_sd_bps", "shortfall_bps"}
    missing = required - set(frame.columns)
    if missing:
        raise CalibrationError(f"missing columns: {sorted(missing)}")
    if frame.empty:
        raise CalibrationError("frame is empty")

    dates = np.array(sorted(pd.to_datetime(frame["date"]).unique()))
    if len(dates) < 4:
        raise CalibrationError("need at least four distinct dates")
    cut = int(np.floor(len(dates) * calibration_fraction))
    cut = min(max(cut, 2), len(dates) - 2)
    calibration_dates = dates[:cut]
    test_dates = dates[cut:]
    dates_series = pd.to_datetime(frame["date"])
    calibration = frame[dates_series.isin(calibration_dates)].copy()
    test = frame[dates_series.isin(test_dates)].copy()
    if calibration.empty or test.empty:  # pragma: no cover - defensive
        raise CalibrationError("split produced an empty window")
    return calibration, test


def _conformal_quantile(scores: np.ndarray, level: float) -> float:
    """Split-conformal quantile with the finite-sample ``(n+1)`` correction."""
    if not 0 < level < 1:
        raise CalibrationError("level must be in (0, 1)")
    values = np.sort(np.asarray(scores, dtype=float))
    n = len(values)
    if n == 0:
        raise CalibrationError("no conformity scores")
    rank = int(np.ceil((n + 1) * level))
    rank = min(max(rank, 1), n)
    return float(values[rank - 1])


def _block_bootstrap_coverage(
    frame: pd.DataFrame,
    covered: np.ndarray,
    *,
    n_boot: int = 1000,
    seed: int = 20261129,
) -> tuple[float, float]:
    """Date-cluster bootstrap interval for a coverage estimate.

    Resampling dates rather than rows respects the fact that tickers on the same
    date share a market move. Overlapping horizons remain dependent even across
    dates; the interval is therefore a lower bound on the true uncertainty, and
    the report says so.
    """
    if len(frame) == 0:
        return float("nan"), float("nan")
    working = frame[["date"]].copy()
    working["covered"] = np.asarray(covered, dtype=float)
    by_date = working.groupby("date")["covered"].agg(["mean", "size"])
    if len(by_date) < 5:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    values = by_date["mean"].to_numpy()
    weights = by_date["size"].to_numpy(dtype=float)
    draws = np.empty(n_boot)
    n = len(values)
    for i in range(n_boot):
        idx = rng.integers(0, n, size=n)
        draws[i] = float(np.average(values[idx], weights=weights[idx]))
    return float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))


def coverage_table(
    frame: pd.DataFrame,
    *,
    levels: Sequence[float] = (0.5, 0.8, 0.9, 0.95),
    calibration_fraction: float = 0.6,
    n_boot: int = 1000,
    seed: int = 20261129,
) -> pd.DataFrame:
    """Normal versus conformal coverage on a later window.

    The normal interval is the model's location-scale form with a scale estimated
    on the calibration window. The conformal interval is a split-conformal band
    on the same standardised residual. Both use the model's predicted SD to
    translate the standardised band back into bps, so the comparison is about the
    multiplier, not about the volatility forecast.
    """
    calibration, test = split_by_date(frame, calibration_fraction=calibration_fraction)
    z_cal = calibration["z"].to_numpy(dtype=float)
    z_test = test["z"].to_numpy(dtype=float)
    sd_test = test["predicted_sd_bps"].to_numpy(dtype=float)
    location = float(np.median(z_cal))
    scale = float(np.std(z_cal, ddof=1))
    if not np.isfinite(scale) or scale <= 0:
        scale = 1.0

    rows = []
    for level in levels:
        if not 0 < level < 1:
            raise CalibrationError("coverage levels must be in (0, 1)")
        normal_q = NormalDist().inv_cdf(0.5 + level / 2.0)
        conformal_q = _conformal_quantile(np.abs(z_cal - location), level)
        for method, center, multiplier in (
            ("model", 0.0, normal_q),
            ("normal", location, normal_q * scale),
            ("conformal", location, conformal_q),
        ):
            covered = np.abs(z_test - center) <= multiplier
            lower, upper = _block_bootstrap_coverage(test, covered, n_boot=n_boot, seed=seed)
            rows.append(
                {
                    "level": float(level),
                    "method": method,
                    "coverage": float(np.mean(covered)),
                    "coverage_low": lower,
                    "coverage_high": upper,
                    "mean_width_bps": float(2.0 * multiplier * np.mean(sd_test)),
                    "multiplier": float(multiplier),
                    "n_cal": int(len(z_cal)),
                    "n_test": int(len(z_test)),
                    "n_dates_cal": int(calibration["date"].nunique()),
                    "n_dates_test": int(test["date"].nunique()),
                }
            )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Tail multiplier and summary
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class TailMultiplier:
    """Empirical tail multiplier for the risk charge.

    ``var`` is the standardised quantile; ``cvar`` is the mean of the
    standardised residuals beyond it. Multiplying the model's timing-risk SD by
    ``cvar`` gives a location-scale CVaR charge. It is not a full empirical CVaR
    of the portfolio return, because the loss model is a scale family.
    """

    level: float
    var: float
    cvar: float
    n: int

    def __post_init__(self) -> None:
        if not 0 < self.level < 1:
            raise CalibrationError("level must be in (0, 1)")
        if not np.isfinite(self.var) or not np.isfinite(self.cvar):
            raise CalibrationError("tail multipliers must be finite")
        if self.cvar < self.var:
            raise CalibrationError("cvar cannot be below var for an upper tail")

    def to_dict(self) -> dict[str, float | int]:
        return {
            "level": self.level,
            "var": self.var,
            "cvar": self.cvar,
            "n": self.n,
        }


def tail_multiplier(z: Iterable[float], level: float = 0.95) -> TailMultiplier:
    """Empirical upper-tail multiplier of standardised shortfall."""
    values = np.asarray(list(z), dtype=float)
    values = values[np.isfinite(values)]
    if len(values) < 10:
        raise CalibrationError("need at least ten finite standardised residuals")
    if not 0 < level < 1:
        raise CalibrationError("level must be in (0, 1)")
    var = float(np.quantile(values, level, method="higher"))
    tail = values[values >= var]
    if len(tail) == 0:  # pragma: no cover - quantile guarantees a point
        tail = np.array([values.max()])
    return TailMultiplier(level=level, var=var, cvar=float(tail.mean()), n=len(values))


@dataclass(frozen=True)
class CalibrationSummary:
    """Headline calibration diagnostics for one shortfall frame."""

    n_observations: int
    n_dates: int
    z_mean: float
    z_std: float
    z_skew: float
    z_kurtosis: float
    model_coverage_90: float
    model_coverage_95: float
    normal_coverage_90: float
    conformal_coverage_90: float
    normal_coverage_95: float
    conformal_coverage_95: float
    model_width_90_bps: float
    normal_width_90_bps: float
    conformal_width_90_bps: float
    width_ratio_90: float
    cvar95: float
    var95: float
    calibration_fraction: float

    def to_dict(self) -> dict[str, float | int]:
        return {
            "n_observations": self.n_observations,
            "n_dates": self.n_dates,
            "z_mean": self.z_mean,
            "z_std": self.z_std,
            "z_skew": self.z_skew,
            "z_kurtosis": self.z_kurtosis,
            "model_coverage_90": self.model_coverage_90,
            "model_coverage_95": self.model_coverage_95,
            "normal_coverage_90": self.normal_coverage_90,
            "conformal_coverage_90": self.conformal_coverage_90,
            "normal_coverage_95": self.normal_coverage_95,
            "conformal_coverage_95": self.conformal_coverage_95,
            "model_width_90_bps": self.model_width_90_bps,
            "normal_width_90_bps": self.normal_width_90_bps,
            "conformal_width_90_bps": self.conformal_width_90_bps,
            "width_ratio_90": self.width_ratio_90,
            "cvar95": self.cvar95,
            "var95": self.var95,
            "calibration_fraction": self.calibration_fraction,
        }


def _moment(values: np.ndarray, order: int) -> float:
    centred = values - values.mean()
    scale = values.std(ddof=0)
    if scale <= 0:
        return float("nan")
    return float(np.mean((centred / scale) ** order))


def summarise_calibration(
    frame: pd.DataFrame,
    *,
    levels: Sequence[float] = (0.9, 0.95),
    calibration_fraction: float = 0.6,
    n_boot: int = 1000,
    seed: int = 20261129,
) -> CalibrationSummary:
    """Pooled calibration summary with the tail multiplier used by the audit."""
    table = coverage_table(
        frame,
        levels=levels,
        calibration_fraction=calibration_fraction,
        n_boot=n_boot,
        seed=seed,
    )
    calibration, test = split_by_date(frame, calibration_fraction=calibration_fraction)
    z_cal = calibration["z"].to_numpy(dtype=float)
    z_all = test["z"].to_numpy(dtype=float)
    tail = tail_multiplier(z_cal, 0.95)

    def pick(level: float, method: str, column: str) -> float:
        subset = table[np.isclose(table["level"], level) & (table["method"] == method)]
        if subset.empty:
            return float("nan")
        return float(subset.iloc[0][column])

    return CalibrationSummary(
        n_observations=int(len(frame)),
        n_dates=int(frame["date"].nunique()),
        z_mean=float(np.mean(z_all)),
        z_std=float(np.std(z_all, ddof=1)),
        z_skew=_moment(z_all, 3),
        z_kurtosis=_moment(z_all, 4) - 3.0,
        model_coverage_90=pick(0.9, "model", "coverage"),
        model_coverage_95=pick(0.95, "model", "coverage"),
        normal_coverage_90=pick(0.9, "normal", "coverage"),
        conformal_coverage_90=pick(0.9, "conformal", "coverage"),
        normal_coverage_95=pick(0.95, "normal", "coverage"),
        conformal_coverage_95=pick(0.95, "conformal", "coverage"),
        model_width_90_bps=pick(0.9, "model", "mean_width_bps"),
        normal_width_90_bps=pick(0.9, "normal", "mean_width_bps"),
        conformal_width_90_bps=pick(0.9, "conformal", "mean_width_bps"),
        width_ratio_90=(
            pick(0.9, "conformal", "mean_width_bps") / pick(0.9, "normal", "mean_width_bps")
            if pick(0.9, "normal", "mean_width_bps") > 0
            else float("nan")
        ),
        cvar95=tail.cvar,
        var95=tail.var,
        calibration_fraction=float(calibration_fraction),
    )


def proxy_sensitivity(
    panel: Panel,
    *,
    horizons: Iterable[int] = (1, 3, 5),
    sigma_window: int = 20,
    calibration_fraction: float = 0.6,
    n_boot: int = 1000,
    seed: int = 20261129,
) -> pd.DataFrame:
    """Calibration summary under three daily execution-price proxies.

    A single proxy is a researcher degree of freedom. If the conclusion "the
    normal tail multiplier is too small" survives the mid, typical, and close
    proxies, it is a property of the data and the model, not of the proxy. If it
    does not, the report says which proxy drives it.
    """
    rows = []
    for proxy in ("mid", "typical", "close"):
        frame = realized_vwap_shortfalls(
            panel,
            horizons=horizons,
            sigma_window=sigma_window,
            price_proxy=proxy,
        )
        summary = summarise_calibration(
            frame,
            calibration_fraction=calibration_fraction,
            n_boot=n_boot,
            seed=seed,
        ).to_dict()
        summary["price_proxy"] = proxy
        rows.append(summary)
    columns = [
        "price_proxy",
        "n_observations",
        "n_dates",
        "z_std",
        "z_kurtosis",
        "model_coverage_90",
        "normal_coverage_90",
        "conformal_coverage_90",
        "model_coverage_95",
        "normal_coverage_95",
        "conformal_coverage_95",
        "model_width_90_bps",
        "normal_width_90_bps",
        "conformal_width_90_bps",
        "cvar95",
        "var95",
    ]
    return pd.DataFrame(rows)[columns]


def tail_multiplier_by_horizon(
    frame: pd.DataFrame,
    *,
    level: float = 0.95,
    calibration_fraction: float = 0.6,
) -> pd.DataFrame:
    """Tail multipliers by execution horizon on the calibration window.

    Pooling horizons can hide a horizon-specific tail. The decision layer uses a
    single multiplier, so this table shows whether that is a simplification that
    matters.
    """
    calibration, _ = split_by_date(frame, calibration_fraction=calibration_fraction)
    rows = []
    for horizon, group in calibration.groupby("horizon"):
        tail = tail_multiplier(group["z"], level=level)
        rows.append(
            {
                "horizon": int(horizon),
                "n": tail.n,
                "var95": tail.var,
                "cvar95": tail.cvar,
            }
        )
    return pd.DataFrame(rows).sort_values("horizon").reset_index(drop=True)


def split_sensitivity(
    frame: pd.DataFrame,
    *,
    fractions: Sequence[float] = (0.5, 0.6, 0.7),
    level: float = 0.9,
    n_boot: int = 300,
    seed: int = 20261129,
) -> pd.DataFrame:
    """Coverage under different calibration/test split points.

    A single split is a researcher degree of freedom. If coverage is stable
    across fractions, the conclusion is not an artefact of where the split was
    placed; if it is not, the report says so.
    """
    rows = []
    for fraction in fractions:
        table = coverage_table(
            frame,
            levels=(level,),
            calibration_fraction=float(fraction),
            n_boot=n_boot,
            seed=seed,
        )
        for _, row in table.iterrows():
            rows.append(
                {
                    "calibration_fraction": float(fraction),
                    "method": row["method"],
                    "coverage": float(row["coverage"]),
                    "mean_width_bps": float(row["mean_width_bps"]),
                }
            )
    return pd.DataFrame(rows)


def coverage_by_regime(
    frame: pd.DataFrame,
    *,
    level: float = 0.9,
    calibration_fraction: float = 0.6,
    n_bins: int = 3,
) -> pd.DataFrame:
    """Coverage on the test window split by predicted-volatility regime.

    A risk model can have good average coverage and still fail exactly when
    volatility is high. The bins are quantiles of the model's own predicted SD,
    so the table answers: does the model fail where it matters most?
    """
    if n_bins < 2:
        raise CalibrationError("n_bins must be at least 2")
    calibration, test = split_by_date(frame, calibration_fraction=calibration_fraction)
    z_cal = calibration["z"].to_numpy(dtype=float)
    location = float(np.median(z_cal))
    scale = float(np.std(z_cal, ddof=1))
    scale = scale if np.isfinite(scale) and scale > 0 else 1.0
    normal_q = NormalDist().inv_cdf(0.5 + level / 2.0)
    conformal_q = _conformal_quantile(np.abs(z_cal - location), level)

    working = test.copy()
    quantiles = np.linspace(0, 1, n_bins + 1)
    edges = np.quantile(working["predicted_sd_bps"], quantiles)
    edges[0] = -np.inf
    edges[-1] = np.inf
    labels = [f"Q{i + 1}" for i in range(n_bins)]
    working["regime"] = pd.cut(
        working["predicted_sd_bps"], bins=edges, labels=labels, include_lowest=True
    )
    rows = []
    for label in labels:
        subset = working[working["regime"] == label]
        if subset.empty:
            continue
        z = subset["z"].to_numpy(dtype=float)
        rows.append(
            {
                "regime": label,
                "n": int(len(subset)),
                "n_dates": int(subset["date"].nunique()),
                "mean_predicted_sd_bps": float(subset["predicted_sd_bps"].mean()),
                "coverage_normal": float(np.mean(np.abs(z - location) <= normal_q * scale)),
                "coverage_conformal": float(np.mean(np.abs(z - location) <= conformal_q)),
            }
        )
    return pd.DataFrame(rows)
