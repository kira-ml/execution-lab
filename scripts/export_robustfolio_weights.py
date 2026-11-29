"""Export RobustFolio target-weight paths for the Execution Lab bridge.

Run this with a Python environment that has ``robustfolio`` and ``cvxpy``
installed. The repository's own virtual environment is the simplest choice:

    D:\\quant-finance-ml\\robustfolio\\.venv\\Scripts\\python.exe \
        scripts/export_robustfolio_weights.py

The script writes derived weight CSVs to ``results/bridge/``. It does not copy
raw prices or vendor data. The weights are used by
``scripts/run_robustfolio_bridge.py`` and are not committed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROBUSTFOLIO_SRC = (ROOT / "../robustfolio/src").resolve()
if str(ROBUSTFOLIO_SRC) not in sys.path:
    sys.path.insert(0, str(ROBUSTFOLIO_SRC))

from robustfolio.backtest import run_method  # noqa: E402
from robustfolio.data import latest_snapshot, load_snapshot  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--methods", nargs="+", default=["B1", "B3", "M2"])
    parser.add_argument("--snapshot", default=None)
    parser.add_argument("--out", default=str(ROOT / "results" / "bridge"))
    parser.add_argument(
        "--eligibility-lag-months",
        type=int,
        default=1,
        help="1 uses the corrected point-in-time convention",
    )
    args = parser.parse_args()

    snapshot_id = args.snapshot or latest_snapshot()
    snapshot = load_snapshot(snapshot_id, verify=False)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    for method in args.methods:
        result = run_method(
            snapshot,
            method,
            eligibility_lag_months=args.eligibility_lag_months,
        )
        path = out / f"robustfolio_{method}_weights.csv"
        result.weights.to_csv(path, index_label="date")
        print(
            f"{method}: {result.weights.shape[0]} rebalances, "
            f"{result.weights.shape[1]} tickers -> {path}"
        )

    print(
        "Weights are derived, not raw vendor data. Do not commit the CSVs; "
        "commit only aggregate bridge results."
    )


if __name__ == "__main__":
    main()
