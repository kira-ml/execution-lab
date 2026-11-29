# Real-Data Aggregate Artefacts

These files are **aggregate** outputs from local runs on the owner's licensed
Yahoo Finance ETF snapshot. The raw snapshot, the shortfall rows, and the derived
weight CSVs are not included and are not redistributed.

There are two generations:

- **v0.2.0 decision check:** 18 ETFs, the actual RobustFolio B1/B3/M2 weight
  paths, and the execution-risk calibration. See
  [`../REAL_DATA_DECISION_CHECK.md`](../REAL_DATA_DECISION_CHECK.md).
- **v0.1.0 ranking check:** 12 ETFs, reconstructed strategies, spread and
  capacity sensitivity. See [`../REAL_DATA_CHECK.md`](../REAL_DATA_CHECK.md).

## v0.2.0 headline

The raw normal timing-risk interval undercovers on every execution-price proxy:
84.8% at nominal 90% (mid), 83.4% (typical), 79.7% (close). The empirical 95%
CVaR multiplier is 2.40–2.82 against the normal 2.06. On the actual RobustFolio
B1/B3/M2 weight paths, the B1 < B3 < M2 ranking is stable across execution rules,
while the naive 10 bps assumption understates the B3/M2 cost drag by about 2.1×
and the B1 drag by about 2.6×.

## v0.2.0 files

| File | Contents |
|---|---|
| `risk_coverage.csv` | raw normal, recalibrated normal, and conformal coverage/width by nominal level (mid proxy) |
| `risk_coverage_by_regime.csv` | 90% coverage by predicted-volatility regime |
| `risk_proxy_sensitivity.csv` | the same summary under mid, typical, and close proxies |
| `risk_calibration_summary.json` | pooled residual shape, coverage, and CVaR multiplier (mid proxy) |
| `robustfolio_bridge_summaries.csv` | method × execution rule net Sharpe, cost drag, turnover |
| `robustfolio_bridge_certification.csv` | certified share and regret tail by method |
| `robustfolio_bridge_records.csv` | per-rebalance cost, schedule, and certification record |

Generators:

- `scripts/run_real_data_calibration.py`
- `scripts/export_robustfolio_weights.py` (requires the RobustFolio environment)
- `scripts/run_robustfolio_bridge.py`

## v0.1.0 files

| File | Contents |
|---|---|
| `ranking.csv` | strategy × cost-model net Sharpe and metrics |
| `ranking_sharpes.csv` | Sharpe pivot |
| `ranking_ranks.csv` | rank pivot |
| `rank_changes.csv` | rank changes vs gross |
| `fragility.csv` | Sharpe lost to 5-day VWAP impact |
| `cost_decomposition.csv` | weighted spread, commission, impact, timing risk |
| `break_even_k.csv` | break-even `k` vs fixed and zero |
| `k_sensitivity.csv` | net Sharpe over the `k` grid |
| `aum_sensitivity.csv` | net Sharpe and rank over AUM |
| `aum_ranks.csv` | rank pivot over AUM |
| `order_schedule_comparison.csv` | one-order schedule comparison |
| `optimal_by_risk_aversion.csv` | best schedule by risk aversion |
| `spread_sensitivity.csv` | full results over 0.5x–2x spread multipliers |
| `spread_sensitivity_sharpes.csv` | net Sharpe pivot over multipliers |
| `spread_sensitivity_ranks.csv` | rank pivot over multipliers |
| `spread_sensitivity_gap.csv` | equal-weight vs momentum gap |
| `fig_spread_sensitivity.png` | net Sharpe vs spread multiplier |
| `fig_*.png` | aggregate figures |

The `spread_sensitivity*.csv` files and `fig_spread_sensitivity.png` are generated
by `scripts/run_spread_sensitivity.py`, not by `scripts/run_real_data.py`. They
are listed separately from `manifest.json`; the manifest describes the base
real-data run only.

## Caveat

This is a daily-data exercise. The spread is a high-low proxy, `k` is not
identified, the risk calibration uses a daily execution-price proxy, and the
bridge is one snapshot. It is not an execution simulator and not a tradable-alpha
claim.
