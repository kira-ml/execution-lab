"""Audit exported RobustFolio weight paths with Execution Lab.

This script reads the licensed RobustFolio ETF snapshot directly to build the
daily panel, then audits the derived weight CSVs produced by
``scripts/export_robustfolio_weights.py``. It writes aggregate results only; raw
prices and the weight CSVs stay out of the public repository.

Usage::

    python scripts/run_robustfolio_bridge.py \
        --weights-dir results/bridge \
        --out docs/real-data \
        --expanding-risk

The expanding multiplier is computed only from shortfalls observable before each
rebalance. Use ``--calibrate-risk`` for a single full-calibration multiplier, or
``--risk-multiplier`` to supply one explicitly.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from execution_lab.ambiguity import BASE_AMBIGUITY
from execution_lab.bridge import audit_weight_history, load_weight_history
from execution_lab.data import Panel
from execution_lab.risk_calibration import (
    realized_vwap_shortfalls,
    summarise_calibration,
    tail_multiplier,
)

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_GLOB = "../robustfolio/data/snapshots/yahoo-usetf*/prices_raw.parquet"


def load_panel() -> Panel:
    candidates = sorted(
        (ROOT / "../robustfolio/data/snapshots").resolve().glob("yahoo-usetf*/prices_raw.parquet")
    )
    if not candidates:
        raise FileNotFoundError("no RobustFolio yahoo-usetf snapshot found")
    raw = pd.read_parquet(candidates[0])
    return Panel(
        close=raw["close"],
        high=raw["high"],
        low=raw["low"],
        open=raw["open"],
        volume=raw["volume"],
        spread_bps=None,
        source=f"licensed snapshot {candidates[0].name}",
    )


def expanding_cvar_multiplier(
    frame: pd.DataFrame,
    dates,
    *,
    min_obs: int = 1000,
    lag_days: int = 10,
    level: float = 0.95,
) -> pd.Series:
    """CVaR multiplier known at each decision date.

    A shortfall dated ``t`` is only observable after its execution window (up to
    five trading days). The ``lag_days`` calendar buffer keeps the decision
    strictly before the observation is complete.
    """
    z = frame[["date", "z"]].copy()
    z["date"] = pd.to_datetime(z["date"])
    rows = {}
    for date in pd.DatetimeIndex(dates):
        cutoff = date - pd.Timedelta(days=lag_days)
        history = z.loc[z["date"] <= cutoff, "z"]
        rows[date] = (
            float(tail_multiplier(history, level).cvar) if len(history) >= min_obs else float("nan")
        )
    series = pd.Series(rows).sort_index()
    if series.isna().any():
        raise ValueError("not enough shortfall history for an expanding multiplier")
    return series


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights-dir", default=str(ROOT / "results" / "bridge"))
    parser.add_argument("--out", default=str(ROOT / "docs" / "real-data"))
    parser.add_argument("--aum", type=float, default=250e6)
    parser.add_argument("--risk-aversion", type=float, default=0.05)
    parser.add_argument("--risk-multiplier", type=float, default=1.0)
    parser.add_argument("--certification-bps", type=float, default=1.0)
    parser.add_argument(
        "--calibrate-risk",
        action="store_true",
        help="recompute the empirical CVaR multiplier from the panel",
    )
    parser.add_argument(
        "--expanding-risk",
        action="store_true",
        help="use an expanding-window CVaR multiplier known at each rebalance",
    )
    parser.add_argument(
        "--rules",
        nargs="+",
        default=["fixed_10bps", "immediate", "vwap_5d", "point", "minimax_regret", "certified"],
    )
    args = parser.parse_args()

    panel = load_panel()
    scalar_multiplier = float(args.risk_multiplier)
    calibration_frame = None
    if args.calibrate_risk or args.expanding_risk:
        calibration_frame = realized_vwap_shortfalls(panel, horizons=(1, 3, 5))
    if args.calibrate_risk:
        summary = summarise_calibration(calibration_frame, n_boot=200)
        scalar_multiplier = float(summary.cvar95)
        print(f"calibrated CVaR multiplier: {scalar_multiplier:.6f}")

    weights_dir = Path(args.weights_dir)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    paths = sorted(weights_dir.glob("robustfolio_*_weights.csv"))
    weight_frames = {path: load_weight_history(path) for path in paths}
    multiplier_series = None
    if args.expanding_risk:
        dates = sorted({date for frame in weight_frames.values() for date in frame.index})
        multiplier_series = expanding_cvar_multiplier(calibration_frame, dates)
        print(
            "expanding CVaR multiplier range: "
            f"{multiplier_series.min():.3f}-{multiplier_series.max():.3f}"
        )

    summary_rows = []
    record_frames = []
    cert_rows = []
    for path, weights in weight_frames.items():
        method = path.stem.replace("robustfolio_", "").replace("_weights", "")
        multiplier = multiplier_series if multiplier_series is not None else scalar_multiplier
        audit = audit_weight_history(
            panel,
            weights,
            initial_value=args.aum,
            rules=tuple(args.rules),
            ambiguity=BASE_AMBIGUITY,
            risk_aversion=args.risk_aversion,
            risk_multiplier=multiplier,
            certification_tolerance_bps=args.certification_bps,
        )
        for _, row in audit.summaries.iterrows():
            payload = row.to_dict()
            payload["method"] = method
            summary_rows.append(payload)
        records = audit.records.copy()
        records["method"] = method
        record_frames.append(records)
        certified = records[records["rule"] == "certified"]
        cert_rows.append(
            {
                "method": method,
                "certified_share": float(certified["certified_share"].mean()),
                "mean_max_regret_bps": float(certified["max_regret_bps"].mean()),
                "p95_max_regret_bps": float(certified["max_regret_bps"].quantile(0.95)),
                "mean_cost_bps": float(certified["cost_bps"].mean()),
                "n_rebalances": int(len(certified)),
            }
        )
        print(
            f"{method}: {len(audit.rebalances)} rebalances, "
            f"certified share {cert_rows[-1]['certified_share']:.3f}"
        )

    summaries = pd.DataFrame(summary_rows)
    summaries.to_csv(out / "robustfolio_bridge_summaries.csv", index=False)
    pd.DataFrame(cert_rows).to_csv(out / "robustfolio_bridge_certification.csv", index=False)
    if record_frames:
        pd.concat(record_frames, ignore_index=True).to_csv(
            out / "robustfolio_bridge_records.csv", index=False
        )
    print(f"wrote aggregate bridge results to {out}")


if __name__ == "__main__":
    main()
