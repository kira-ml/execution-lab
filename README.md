# Execution Lab — Implementation Decision Reliability

[![ci](https://github.com/kira-ml/execution-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/kira-ml/execution-lab/actions/workflows/ci.yml)

**Status:** v0.2.0 — decision-reliability edition. Synthetic demo, local real-data
calibration, and a bridge to RobustFolio. No live-trading claim.

**Part of:** the quantitative-investing portfolio
[RobustFolio](https://github.com/kira-ml/robustfolio) → **Execution Lab** →
Epistemic DRO. The three projects share one question: *is the decision
trustworthy enough to act on?*

> **The decision this project supports:** given a target trade list and a
> pre-declared menu of execution schedules, is the schedule choice justified
> under the defensible range of cost models — and does the portfolio verdict
> survive implementation?

This is not another transaction-cost calculator. A cost calculator returns a
number. This lab returns a **decision record**: the schedule it recommends, the
set of models in which that schedule is optimal, the worst-case regret of the
choice, whether the choice clears a pre-declared certification tolerance, and
what happens to the portfolio verdict when the rule is applied to real target
weights.

---

## 1. Why this project exists

A backtest that subtracts 10 bps assumes away the hardest part of implementation.
The usual response is to build a more elaborate cost model. That response misses
the decision problem: the cost parameters are not identified from daily data, so
a more elaborate point estimate can create false confidence rather than reduce
it.

Execution Lab treats the unidentified parameters as a **credal set** — a finite,
declared set of defensible models — and asks whether the schedule choice survives
it. The unit of analysis is the decision, not the cost estimate. That is the
project's contribution to the portfolio's specialization, **Decision Reliability
for Financial ML**:

| Question | Where it is answered |
|---|---|
| Is the execution decision identified? | The ambiguity set and the reversal map |
| Is the risk model calibrated? | Temporal out-of-sample coverage |
| Is the decision stable under its own inputs? | State-estimation fragility |
| Does the portfolio verdict survive implementation? | The RobustFolio weight bridge |
| Can a third party audit the decision? | A machine-readable decision record and claim card |

Read as a specialization artifact, the lab demonstrates six capabilities that a
model-risk or decision-validation role actually uses: **identification** (a
declared credal set instead of a point estimate), **calibration** (temporal
coverage and a calibrated tail multiplier), **uncertainty** (regret and a
certification gate), **stress** (state, spread, order-size, and AUM), **audit**
(a decision record and rebalancing record), and **communication** (a claim card
with evidence tiers and falsifiers). It does not claim alpha, a production
system, or a live execution path.

The companion documents are [`docs/DECISION_RELIABILITY.md`](docs/DECISION_RELIABILITY.md)
(the shared protocol) and [`docs/PORTFOLIO_LINK.md`](docs/PORTFOLIO_LINK.md)
(how the three projects divide the problem).

---

## 2. What it does

1. **Decomposes cost** into half-spread, commission, square-root impact, and
   timing risk, with the accounting identities tested.
2. **Audits the schedule decision** over a pre-declared menu of immediate, TWAP,
   VWAP, and POV schedules. It reports the point-optimal schedule, the minimax
   schedule, the minimax-regret schedule, the dominant set, and a certification
   label at a declared tolerance.
3. **Calibrates the risk model out of sample.** It compares the raw normal
   timing-risk interval, a recalibrated normal interval, and a split-conformal
   interval against realised VWAP shortfalls on a later window. The calibrated
   tail multiplier feeds back into the decision.
4. **Audits a target-weight history.** It consumes a RobustFolio-style
   `date × ticker` weight file, builds the trade list, prices every child order
   under several execution rules, and reports whether the portfolio ranking
   survives the implementation decision.

---

## 3. Quickstart

```bash
pip install -e .
execution-lab demo --out results/demo
```

Then open `results/demo/report.md`. The demo writes:

- `decision_audit.csv` — point, minimax, minimax-regret, and certification by
  ambiguity set;
- `decision_sizes.csv` — the same asset at 1%–30% of ADV;
- `decision_frontier.csv` — certification across risk preferences;
- `decision_state_sensitivity.csv` — the decision under ±20% state error;
- `risk_coverage.csv` / `risk_proxy_sensitivity.csv` /
  `risk_split_sensitivity.csv` — out-of-sample calibration;
- `implementation_audit.csv` / `implementation_records.csv` — the bridge;
- the original cost, ranking, `k`, and capacity tables;
- figures and a `manifest.json` with the panel hash and every parameter.

Audit one order:

```bash
execution-lab decide --ticker VNQ --shares 250000 --price 90 \
  --adv 2000000 --sigma 0.014 --spread-bps 6 \
  --ambiguity base --certification-bps 1 --table
```

Calibrate the risk model:

```bash
execution-lab calibrate-risk --panel data/demo/etf_daily.csv --horizons 1 3 5
```

Audit a target-weight history:

```bash
execution-lab audit-weights --panel data/demo/etf_daily.csv \
  --weights examples/weight_history.csv --aum 250000000 \
  --rules fixed_10bps,point,minimax_regret,certified
```

The package still exposes the v0.1.0 commands (`simulate`, `sensitivity`,
`rank`, `calibrate`) unchanged.

---

## 4. Headline results

### 4.1 Synthetic decision audit

These are **synthetic-data results**. They demonstrate the method; they are not
evidence about real ETFs. The order is 10% of ADV in the least-liquid demo asset
(VNQ), priced with `k = 0.5`, a 6.96 bp spread proxy, and risk aversion 0.05.

| Ambiguity set | Models | Point-optimal | Minimax-regret | Certification at 1 bp | Worst-case regret |
|---|---:|---|---|---|---:|
| core | 9 | vwap_5d | vwap_5d | AMBIGUOUS | 3.57 bps |
| base | 25 | vwap_5d | vwap_5d | AMBIGUOUS | 8.07 bps |
| stress | 50 | vwap_5d | vwap_5d | AMBIGUOUS | 9.70 bps |

The point-optimal schedule is not stable across order size: it is **immediate**
at 1%–5% of ADV, **vwap_5d** at 10%–20%, and **pov_5pct** at 30%. The
minimax-regret choice moves from **vwap_3d** to **vwap_5d**. Every size is
ambiguous at a 1 bp tolerance. That is the decision-reliability result: the
schedule is not identified by the data, and the certification label says so.

![Where the optimal schedule changes](docs/figures/fig_decision_map.png)

The risk measure is also decision-relevant. Replacing the standard-deviation
penalty with the calibrated 95% CVaR multiplier (2.28 on the synthetic panel)
changes the point-optimal schedule from **vwap_5d** to **immediate**, the
minimax-regret schedule to **vwap_3d**, and raises the point-optimal worst-case
regret from 8.07 to 34.82 bps, against 17.19 bps for the recommended schedule.
The choice of risk price is not a cosmetic assumption.

Perturbing the market-state inputs (sigma, ADV, spread) by ±20% does not change
the recommended schedule in this sample, but it never produces a certification
at 1 bp; the worst-case regret rises to about 10 bps. The recommendation is
stable; its certification is not.

### 4.2 Real-data risk calibration

The local check uses the owner's licensed 18-ETF daily snapshot from RobustFolio.
It is **not** the public reproduction path and the raw data are not
redistributed. The risk calibration covers 2007–2026; the weight audit covers
2012–2026. Realised VWAP shortfalls are computed on a later window that the
calibration does not see.

| Interval | Nominal 90% | Nominal 95% | 90% width |
|---|---:|---:|---:|
| raw normal (`model`) | **84.8%** | **90.0%** | 287.8 bps |
| recalibrated normal | 90.8% | 94.4% | 353.2 bps |
| split conformal | 89.1% | 94.2% | 330.9 bps |

The raw normal multiplier undercovers by 5.2 percentage points at 90% and 5.0
points at 95%. The standardised residuals have a standard deviation of 1.25,
skew −0.55, and excess kurtosis 4.26. The undercoverage survives all three
execution-price proxies: raw normal 90% coverage is **84.8%** (mid), **83.4%**
(typical), and **79.7%** (close); the empirical 95% CVaR multiplier is
**2.40–2.82**, against the normal 2.06. That is a material miscalibration in the
quantity the schedule decision uses, and it is the reason the decision layer can
use a calibrated multiplier rather than the normal one.

The result is still conditional on the daily proxy. On the synthetic panel, the
raw normal interval covers 90.6% under a mid-price proxy but only 77.9% under a
close-price proxy. The real-data conclusion is stated with the proxy range
attached: *the normal tail multiplier is not supported; the empirical multiplier
is larger under every proxy tested; the size of the correction depends on the
proxy.*

![Real-data risk coverage](docs/figures/fig_risk_coverage_real.png)

### 4.3 RobustFolio bridge

The bridge consumes the actual RobustFolio weight paths for B1, B3, and M2
(168 monthly rebalances, corrected eligibility lag, 18 ETFs), prices every child
order, and compares four execution rules. The audit uses an **expanding-window**
CVaR multiplier: at each rebalance, the multiplier is computed only from
shortfalls observable before that date, with a 10-day publication lag. Results are
aggregate-only; the weight paths are derived from the licensed snapshot and are
not redistributed.

| Method | Rule | Net Sharpe | Annual cost drag |
|---|---|---:|---:|
| B1 | fixed 10 bps | 0.4213 | 4.03 bps |
| B1 | certified / minimax-regret | 0.4154 | 10.38 bps |
| B3 | fixed 10 bps | 0.6227 | 21.22 bps |
| B3 | certified / minimax-regret | 0.5961 | 49.01 bps |
| M2 | fixed 10 bps | 0.7235 | 21.52 bps |
| M2 | certified / minimax-regret | 0.7001 | 45.98 bps |

Two findings matter:

1. **The naive 10 bps assumption is not conservative.** It understates the cost
   drag by about 2.1–2.3× for the turnover-heavy B3 and M2 books and by 2.6× for B1.
   The net Sharpe falls by 0.023–0.027 for B3/M2 and by 0.006 for B1.
2. **The portfolio ranking survives the execution rule.** B1 < B3 < M2 under
   every rule tested, including immediate and VWAP. The schedule decision is not
   the binding constraint for the ranking; the cost *level* is. The M2−B3 gap in
   this bridge is 0.101 under the naive rule and 0.104 under the recommended
   rule, both below RobustFolio's 0.20 materiality bar. The bridge does not
   re-run RobustFolio's full eight-gate conjunction; it shows that the
   implementation layer changes the absolute performance and not the ordering in
   this sample.

The bridge is a demonstration on two projects' shared object, not a replacement
for RobustFolio's evaluation. Its value is that it makes the implementation
margin visible: a portfolio verdict can be directionally stable while its
magnitude is off by a factor of two.

---

## 5. Method in one screen

For a parent order with shares `Q`, price `P`, daily volatility `σ`, average
daily volume `V`, and quoted spread `s`, a schedule is a vector of slice
fractions `x`, volume shares `v`, and times `t`. Under a cost model `θ = (k,
spread multiplier, exponent)`:

```
participation_i = Q · x_i / (V · v_i)
impact_i        = k · σ_bps · participation_i^exponent
expected_cost   = s(θ)/2 + commission + Σ x_i impact_i
timing_risk     = σ_bps · sqrt(x' M x),   M_ij = min(t_i, t_j)
loss            = expected_cost + λ · q · timing_risk
```

`q` is the risk multiplier: `1` for a standard-deviation penalty, `2.06` for a
normal 95% CVaR, or the calibrated empirical multiplier. `λ` is a preference,
not an estimate.

The audit computes the loss for every schedule and every model in the declared
set, then reports:

- **point**: the schedule with the lowest loss at the reference model;
- **minimax**: the schedule with the lowest worst-case loss;
- **minimax regret**: the schedule with the lowest worst-case
  `loss(s,θ) − min_s' loss(s',θ)`;
- **dominant set**: schedules that are optimal in every model;
- **certification**: `CERTIFIED` if the recommended schedule's worst-case regret
  is at most the declared tolerance, otherwise `AMBIGUOUS`.

The recommended schedule is the dominant schedule if one exists; otherwise it is
the minimax-regret schedule. The certification label is not a claim that the
schedule is best in the true model. It is a claim that the decision is robust
enough, at the declared tolerance, over the declared set.

The calibration uses a chronological split of realised daily-VWAP shortfalls.
The normal interval is the model's location-scale form with a scale estimated on
the calibration window; the conformal interval is a split-conformal band on the
absolute centred residual. Coverage is measured on the later window. The
expected-cost model remains unidentified; the calibration tests the **risk**
component only.

The full equations, point-in-time rules, and falsifiers are in
[`docs/METHOD.md`](docs/METHOD.md). The decision protocol is in
[`docs/DECISION_RELIABILITY.md`](docs/DECISION_RELIABILITY.md).

---

## 6. What changed from v0.1.0

v0.1.0 was a cost decomposition and sensitivity lab. It answered "what does a
10 bps assumption hide?" v0.2.0 adds the decision layer:

- a finite ambiguity set over `k`, spread, and impact exponent;
- point, minimax, minimax-regret, and dominant-set rules;
- a certification gate with an explicit tolerance;
- state-estimation fragility;
- out-of-sample calibration of the timing-risk model;
- a calibrated CVaR multiplier that feeds back into the decision;
- a bridge that consumes actual RobustFolio weights;
- a claim/evidence/limitation card.

The original cost tables, schedule comparisons, ranking sensitivity, `k`
break-evens, and capacity stress are preserved.

---

## 7. Repository layout

```
data/demo/etf_daily.csv          synthetic demo panel (checked in)
examples/target_weights.csv      target-weight schema example
src/execution_lab/
  data.py                        panel validation, synthetic generator, state
  costs.py                       spread, commission, impact primitives
  schedules.py                   immediate / TWAP / VWAP / POV
  simulator.py                   cost decomposition and timing risk
  ambiguity.py                   credal set, loss table, decision rules, gate
  risk_calibration.py            realised shortfall and conformal coverage
  bridge.py                      target weights -> trades -> implementation audit
  portfolio.py                   weights, backtest, cost models, ranking
  calibration.py                 implied k and break-even analysis
  report.py                      tables, figures, Markdown
  demo.py                        one-command experiment
  cli.py                         command line
scripts/                         data generation and local real-data runners
tests/                           unit, integration, and leakage tests
docs/                            method, limitations, decisions, claims, links
paper/                           one-page brief
```

---

## 8. Data

- **Demo:** synthetic, deterministic, seed `20261108`, six stylised ETF
  archetypes, 2018-01-02 to 2024-12-30. No vendor data.
- **Local real data:** the CLI accepts any long-format CSV with
  `date,ticker,open,high,low,close,volume[,spread_bps]`. The local checks use the
  owner's licensed RobustFolio ETF snapshot and publish aggregate results only.
- **Spread proxy:** observed `spread_bps` if supplied; otherwise the
  Corwin-Schultz high-low estimator with a floor and cap.
- **No order-book data.** The model does not claim order-book realism.

See [`docs/DATA_LICENSES.md`](docs/DATA_LICENSES.md).

---

## 9. Tests and CI

```bash
python -m pytest
python -m ruff check .
```

The suite covers data validation, point-in-time state, impact monotonicity,
schedule accounting, cost additivity, timing-risk limits, portfolio accounting,
cost-model equivalence, calibration, the ambiguity decision rules, certification
logic, conformal coverage, the weight bridge, and an end-to-end demo. GitHub
Actions runs the suite and the demo on Python 3.10–3.12.

---

## 10. Limitations

- **The ambiguity set is a judgment, not a confidence set.** It is a finite list
  of defensible models with no probability law. The certification label is
  conditional on that list and on the tolerance.
- **The risk calibration is a proxy test.** It validates the timing-risk scale
  against a daily execution-price proxy, not against realised fills. The expected
  cost and impact remain unidentified.
- **The bridge is a demonstration.** It audits B1/B3/M2 weight paths on one
  licensed snapshot; it does not re-run RobustFolio's full gate.
- **No order-book realism.** Daily OHLCV cannot see queue position, intraday
  volume bursts, or the path of the price during execution.
- **No live-trading claim.** There is no routing, brokerage connection, or alpha
  claim.

The full list is in [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

---

## 11. Non-goals

- No live trading, order routing, or brokerage connection.
- No claim of tradable alpha or production execution.
- No order-book claims without order-book data.
- No reinforcement learning, deep learning, or LLM for its own sake.
- No trading platform.

---

## 12. Links

- [Decision reliability protocol](docs/DECISION_RELIABILITY.md)
- [Portfolio link](docs/PORTFOLIO_LINK.md)
- [Method](docs/METHOD.md)
- [Limitations](docs/LIMITATIONS.md)
- [Framing and mental models](docs/FRAMING.md)
- [Claims and evidence](docs/CLAIMS.md)
- [Real-data decision check](docs/REAL_DATA_DECISION_CHECK.md)
- [Decisions and pre-mortem](docs/DECISIONS.md)
- [Results](docs/RESULTS.md)
- [Charter](CHARTER.md)
- [RobustFolio](https://github.com/kira-ml/robustfolio)

*Not investment advice. No alpha claim. No live deployment.*
