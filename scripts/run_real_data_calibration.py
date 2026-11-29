"""Reproduce the real-data execution-risk calibration.

Reads the licensed RobustFolio ETF snapshot, computes realised daily-VWAP
shortfalls, and writes aggregate coverage tables to ``docs/real-data/``. Raw
prices and shortfall rows are not written to the public repository.

Usage::

    python scripts/run_real_data_calibration.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from execution_lab.data import Panel
from execution_lab.risk_calibration import (
    coverage_by_regime,
    coverage_table,
    realized_vwap_shortfalls,
    summarise_calibration,
)

ROOT = Path(__file__).resolve().parents[1]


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "docs" / "real-data"))
    parser.add_argument("--horizons", type=int, nargs="+", default=[1, 3, 5])
    parser.add_argument("--sigma-window", type=int, default=20)
    parser.add_argument("--calibration-fraction", type=float, default=0.6)
    parser.add_argument("--n-boot", type=int, default=200)
    parser.add_argument("--proxies", nargs="+", default=["mid", "typical", "close"])
    args = parser.parse_args()

    panel = load_panel()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for proxy in args.proxies:
        frame = realized_vwap_shortfalls(
            panel,
            horizons=tuple(args.horizons),
            sigma_window=args.sigma_window,
            price_proxy=proxy,
        )
        summary = summarise_calibration(
            frame,
            calibration_fraction=args.calibration_fraction,
            n_boot=args.n_boot,
        )
        if proxy == "mid":
            coverage_table(
                frame,
                levels=(0.5, 0.8, 0.9, 0.95),
                calibration_fraction=args.calibration_fraction,
                n_boot=args.n_boot,
            ).to_csv(out / "risk_coverage.csv", index=False)
            coverage_by_regime(
                frame,
                level=0.9,
                calibration_fraction=args.calibration_fraction,
            ).to_csv(out / "risk_coverage_by_regime.csv", index=False)
            (out / "risk_calibration_summary.json").write_text(
                json.dumps(summary.to_dict(), indent=2) + "\n", encoding="utf-8"
            )
        row = summary.to_dict()
        row["price_proxy"] = proxy
        rows.append(row)
        print(
            f"{proxy}: raw normal 90% {summary.model_coverage_90:.3f}, CVaR95 {summary.cvar95:.3f}"
        )
    pd.DataFrame(rows).to_csv(out / "risk_proxy_sensitivity.csv", index=False)
    print(f"wrote aggregate calibration tables to {out}")


if __name__ == "__main__":
    main()
