"""Initialize the product schema and seed the public demo data.

Usage::

    python scripts/init_db.py
    python scripts/init_db.py --no-demo
"""

from __future__ import annotations

import argparse
from pathlib import Path

from execution_lab.bridge import load_weight_history
from execution_lab.data import load_panel_csv
from execution_lab.db import Database

ROOT = Path(__file__).resolve().parents[1]
DEMO_PANEL = ROOT / "data" / "demo" / "etf_daily.csv"
DEMO_WEIGHTS = ROOT / "examples" / "weight_history.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-demo", action="store_true")
    args = parser.parse_args()

    db = Database()
    db.ensure_schema()
    print(f"database: {db.safe_url}")
    print("schema ready")

    if not args.no_demo:
        if DEMO_PANEL.exists():
            panel = load_panel_csv(DEMO_PANEL)
            dataset_id = db.insert_dataset(
                "Synthetic demo (seed 20261108)",
                panel,
                source="synthetic:make_synthetic_panel(seed=20261108)",
            )
            print(
                f"demo dataset: id={dataset_id}, "
                f"{panel.close.shape[1]} tickers, {panel.close.shape[0]} rows"
            )
        else:
            print(f"demo panel not found: {DEMO_PANEL}")

        if DEMO_WEIGHTS.exists():
            weights = load_weight_history(DEMO_WEIGHTS)
            weight_id = db.insert_weight_history(
                "Example 3-rebalance history",
                weights,
                source="examples/weight_history.csv",
            )
            print(
                f"demo weight history: id={weight_id}, "
                f"{weights.shape[0]} rebalances, {weights.shape[1]} tickers"
            )
        else:
            print(f"demo weight history not found: {DEMO_WEIGHTS}")

    print(f"datasets: {len(db.list_datasets())}")
    print(f"weight histories: {len(db.list_weight_histories())}")
    print(f"runs: {len(db.list_runs())}")


if __name__ == "__main__":
    main()
