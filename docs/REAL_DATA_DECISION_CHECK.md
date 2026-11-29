# Real-Data Decision Check — Risk Calibration and RobustFolio Bridge

**Status:** local validation, aggregate-only.
**Date:** 2026-11-29.
**Data:** the owner's licensed Yahoo Finance 18-ETF daily snapshot from the
sibling `robustfolio` repository. The raw snapshot and the derived weight CSVs are
not committed or redistributed. Only aggregate tables are in `docs/real-data/`.

> **Provenance.** This uses the separate RobustFolio ETF snapshot. It does not
> evaluate or consume the Epistemic DRO 2025–2026 holdout.

> **What this is.** A daily-data validation of the execution-risk scale and a
> bridge audit of actual RobustFolio target-weight paths. It is not an execution
> simulator, not a fill study, and not a re-run of RobustFolio's eight-gate
> conjunction.

---

## 1. Risk calibration

### 1.1 Method

For each arrival date and ticker, the realised shortfall is the volume-weighted
average of the daily mid price over the next `h` trading days, relative to the
arrival close. The predicted SD is the trailing 20-day return volatility times
the daily-VWAP time-risk factor. The standardised residual is

```
z = realised_shortfall_bps / predicted_sd_bps.
```

The dates are split chronologically at 60%: the earlier window calibrates, the
later window tests. The raw normal interval uses the model's own `z` multiplier;
the recalibrated normal estimates location and scale on the calibration window;
the conformal interval uses a split-conformal band on the absolute centred
residual. Coverage is measured on the later window.

Full equations: `docs/METHOD.md` §15.

### 1.2 Coverage

| Interval | Nominal 90% | Nominal 95% | 90% width |
|---|---:|---:|---:|
| raw normal (`model`) | **84.8%** | **90.0%** | 287.8 bps |
| recalibrated normal | 90.8% | 94.4% | 353.2 bps |
| split conformal | 89.1% | 94.2% | 330.9 bps |

The raw normal interval undercovers by 5.2 percentage points at 90% and 5.0
points at 95%. The recalibration restores average coverage but widens the
interval by about 23%. The conformal interval is tighter than the recalibrated
normal (330.9 vs 353.2 bps) and covers 89.1% at 90%.

### 1.3 Residual shape

| Statistic | Value |
|---|---:|
| observations | 266,523 |
| dates | 4,944 |
| mean `z` | −0.005 |
| SD `z` | 1.252 |
| skew | −0.552 |
| excess kurtosis | 4.257 |
| empirical 95% VaR multiplier | 1.762 |
| empirical 95% CVaR multiplier | **2.401** (mid, calibration window) |
| normal 95% CVaR multiplier | 2.063 |

The residual SD above one and the positive excess kurtosis are the mechanism:
the model's risk scale is too small and its tail is too thin. The single-split
empirical multiplier is 2.401; the bridge uses an expanding-window version
(2.389–2.479) so each rebalance sees only prior shortfalls. The normal 2.063 is a
comparator, not the decision price.

### 1.4 Proxy sensitivity

| Proxy | Raw normal 90% | Recalibrated normal 90% | Conformal 90% | Raw normal 95% | Empirical CVaR |
|---|---:|---:|---:|---:|---:|
| mid | 84.8% | 90.8% | 89.1% | 90.0% | 2.401 |
| typical | 83.4% | 90.8% | 89.3% | 88.9% | 2.509 |
| close | 79.7% | 91.1% | 89.7% | 86.0% | 2.825 |

The undercoverage **survives all three proxies**. The magnitude depends on the
proxy (79.7%–84.8% at nominal 90%), but the direction does not: the raw normal
interval is too narrow, and the empirical CVaR multiplier is larger than the
normal 2.06 in every case. The recalibrated normal and conformal intervals are
close to nominal. The proxy table is therefore a robustness check that passes,
not a falsifier that fires.

### 1.5 Regime coverage

| Predicted-volatility regime | n | mean predicted SD | Recalibrated normal 90% | Conformal 90% |
|---|---:|---:|---:|---:|
| Q1 (low) | 35,568 | 25.9 bps | 89.7% | 87.9% |
| Q2 | 35,568 | 71.9 bps | 90.1% | 88.3% |
| Q3 (high) | 35,568 | 164.6 bps | 92.5% | 91.0% |

The miscalibration is not concentrated in the high-volatility regime. The raw
normal interval is the problem; the recalibrated and conformal intervals are
closer to nominal across the regimes.

![Real-data risk coverage](figures/fig_risk_coverage_real.png)

### 1.6 What the calibration does and does not establish

- It establishes that the **risk scale** of the model is too small on this
  snapshot, under the mid-price proxy and the 60/40 split.
- It does not establish that the expected cost or the impact coefficient is
  identified. The mean shortfall contains drift, spread, and impact; daily data
  cannot separate them.
- It does not establish fill-level accuracy. The execution price is a daily
  proxy.
- The conformal guarantee assumes exchangeability; financial time series are not
  exchangeable, and overlapping horizons are dependent. The empirical coverage
  is the evidence, not the guarantee.

---

## 2. RobustFolio bridge

### 2.1 Inputs

The bridge consumes the actual RobustFolio B1 (equal weight), B3 (sample MVO),
and M2 (no-views Black–Litterman) target-weight paths: 168 monthly rebalances,
18 ETFs, corrected eligibility lag (`eligibility_lag_months=1`). Weights are
formed at the month-end decision date; execution is the next trading day's
close. ADV, volatility, and spread are measured through the previous trading day.
The audit period is 2012-07-02 to 2026-07-15; the last weight date is 2026-05-31
and the bridge holds one typical rebalance interval after it.

The audit uses `BASE_AMBIGUITY` (25 models) and an **expanding-window** 95% CVaR
multiplier: at each rebalance, the multiplier is computed only from shortfalls
observable before that date, with a 10-day publication lag. The cash accounting
charges expected cost; the risk multiplier affects the schedule choice, not the
cash cost. AUM is 250M. Across the 168 rebalances the expanding multiplier ranges
from **2.389 to 2.479**; the fixed full-sample value (2.401) is inside that range,
and the bridge results are nearly identical.

### 2.2 Net Sharpe and cost drag

| Method | Rule | Net Sharpe | Annual return | Max drawdown | Annual cost drag | Avg cost / traded |
|---|---|---:|---:|---:|---:|---:|
| B1 | fixed 10 bps | 0.4213 | 3.32% | −21.50% | 4.03 bps | 10.00 bps |
| B1 | certified | 0.4154 | 3.26% | −21.59% | 10.38 bps | 25.60 bps |
| B3 | fixed 10 bps | 0.6227 | 6.01% | −22.01% | 21.22 bps | 10.00 bps |
| B3 | certified | 0.5961 | 5.73% | −22.41% | 49.01 bps | 22.59 bps |
| M2 | fixed 10 bps | 0.7235 | 6.83% | −21.40% | 21.52 bps | 10.00 bps |
| M2 | certified | 0.7001 | 6.59% | −21.43% | 45.98 bps | 20.96 bps |

The naive 10 bps assumption understates the B3/M2 cost drag by about 2.1–2.3× and
the B1 drag by about 2.6×. The net Sharpe falls by 0.027 for B3, 0.023 for M2,
and 0.006 for B1.

The bridge's Sharpe levels are lower than RobustFolio's published levels because
the bridge uses the daily ETF panel, the execution cost model, and a different
audit window. It is a bridge, not a replication; the published numbers are not
the comparison object.

### 2.3 Ranking

| Rule | B1 | B3 | M2 |
|---|---:|---:|---:|
| fixed 10 bps | 0.4213 | 0.6227 | 0.7235 |
| immediate | 0.4126 | 0.5911 | 0.6941 |
| vwap_5d | 0.4152 | 0.6007 | 0.7041 |
| point | 0.4153 | 0.5934 | 0.6978 |
| minimax_regret | 0.4154 | 0.5961 | 0.7001 |
| certified | 0.4154 | 0.5961 | 0.7001 |

The ranking **B1 < B3 < M2 is stable under every rule tested**. The schedule
decision changes the magnitude, not the order. The M2−B3 gap is 0.101 under the
naive rule and 0.104 under the recommended rule. Both are below RobustFolio's
0.20 materiality bar, but the bridge is not RobustFolio's gate; the comparison is
descriptive.

### 2.4 Certification and regret

| Method | Certified share at 1 bp | Mean worst-case regret | p95 worst-case regret |
|---|---:|---:|---:|
| B1 | 96.9% | 3.84 bps | 15.48 bps |
| B3 | 92.1% | 6.40 bps | 16.56 bps |
| M2 | 91.6% | 6.83 bps | 17.04 bps |

Most child orders are small and certifiable at 1 bp; the tail is not. The mean
and the share describe different units: the share counts orders, the mean is over
the per-order worst-case regret, and the p95 is the decision-relevant tail. A
portfolio-level average can hide the large orders.

![RobustFolio bridge cost drag](figures/fig_robustfolio_bridge.png)

### 2.5 What the bridge does and does not establish

- It establishes that the naive fixed-cost assumption is not conservative for
  these weight paths, and that the execution rule does not change the ordering in
  this sample.
- It does not re-run RobustFolio's comparator selection, power audit, universe
  construction, or eight-gate conjunction.
- It does not establish that the ranking is stable in general. A different
  snapshot, AUM, period, or universe could change it.
- It does not model the feedback from cost to the next rebalance's target shares.
  The trade list is held fixed across rules so the comparison isolates the
  execution decision.

---

## 3. Reproduce

The public synthetic path:

```bash
pip install -e .
execution-lab demo --out results/demo
```

The local real-data path (requires the sibling `robustfolio` snapshot):

```bash
# export the actual weight paths; run with the robustfolio venv
D:\quant-finance-ml\robustfolio\.venv\Scripts\python.exe \
  scripts/export_robustfolio_weights.py

# risk calibration (mid, typical, close proxies)
python scripts/run_real_data_calibration.py

# audit the weights; run with the execution-lab environment
python scripts/run_robustfolio_bridge.py \
  --weights-dir results/bridge \
  --out docs/real-data \
  --expanding-risk
```

The calibration script writes the aggregate tables in `docs/real-data/`. The
bridge script writes the aggregate summaries, certification, and records. Raw
prices and weight CSVs stay in `results/` and are not committed.

---

## 4. Evidence tier and falsifiers

**Tier:** local validation and bridge, not confirmatory.

| Claim | Falsifier |
|---|---|
| Raw normal undercovers at 90% on this snapshot under all three proxies. | Coverage at or above nominal on the later window under the same split and proxy. |
| The empirical CVaR multiplier is larger than the normal one under all three proxies. | An empirical multiplier at or below 2.06 on the calibration window. |
| The naive 10 bps assumption understates cost drag. | A bridge run on the same paths with implementation-aware cost drag at or below 10 bps. |
| The ranking is stable across execution rules. | A rank change between fixed 10 bps and certified on the same paths. |
| The certification tail is material. | A p95 worst-case regret near zero. |

If a falsifier succeeds, the claim is demoted in `docs/CLAIMS.md`; the proxy is
not tuned to preserve the result.
