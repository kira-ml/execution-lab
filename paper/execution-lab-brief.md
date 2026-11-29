# Can the execution decision be certified?

**A two-page brief for Execution Lab v0.2.0**
Ken Ira Lacson Talingting · 2026-11-29

---

## The question

A backtest that subtracts 10 bps assumes away the hardest part of implementation.
The usual response is a more elaborate cost model. That response misses the
decision problem: the cost parameters are not identified from daily data, so a
more precise point estimate can create false confidence rather than reduce it.

Execution Lab asks a different question:

> Given a target trade list and a pre-declared menu of schedules, is the schedule
> choice justified over the defensible range of cost models — and does the
> portfolio verdict survive implementation?

The unit of analysis is the **decision**, not the cost number. The project
reports a decision record: the recommended schedule, the models in which it is
optimal, its worst-case regret, whether it clears a pre-declared certification
tolerance, and what happens to a portfolio ranking when the rule is applied to
actual target weights.

---

## The method

For an order of `Q` shares at price `P`, daily volatility `σ`, average daily
volume `V`, and quoted spread `s`, a schedule is a vector of slice fractions `x`,
volume shares `v`, and times `t`. Under a cost model `θ = (k, spread multiplier,
impact exponent)`:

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

The lab declares a finite **credal set** over `θ` and computes the loss for every
schedule and model. It then reports:

- **point**: the best schedule at the reference model;
- **minimax**: the best worst-case loss;
- **minimax regret**: the best worst-case `loss(s,θ) − min_s' loss(s',θ)`;
- **dominant set**: schedules optimal in every model;
- **certification**: `CERTIFIED` if the recommended schedule's worst-case regret
  is at most the declared tolerance, otherwise `AMBIGUOUS`.

The recommended schedule is the dominant schedule if one exists; otherwise it is
the minimax-regret schedule. The gate is not a significance test. It is a
conditional statement: *if the true model is in the declared set, the true regret
is at most the tolerance.* The credibility of the statement is the credibility of
the set.

The risk model is calibrated on a later window using realised daily-VWAP
shortfalls. The raw normal interval, a recalibrated normal interval, and a
split-conformal interval are compared. The empirical 95% CVaR multiplier feeds
back into the loss. The expected-cost model remains unidentified; only the risk
scale is tested.

---

## The results

### Synthetic decision audit

A 10%-of-ADV VNQ order on the synthetic panel, `λ = 0.05`, `q = 1`:

| Ambiguity set | Models | Point-optimal | Minimax-regret | Status at 1 bp | Worst-case regret |
|---|---:|---|---|---|---:|
| core | 9 | vwap_5d | vwap_5d | AMBIGUOUS | 3.57 bps |
| base | 25 | vwap_5d | vwap_5d | AMBIGUOUS | 8.07 bps |
| stress | 50 | vwap_5d | vwap_5d | AMBIGUOUS | 9.70 bps |

The point-optimal schedule is not stable across order size: immediate at 1–5% of
ADV, vwap_5d at 10–20%, pov_5pct at 30%. The minimax-regret choice moves from
vwap_3d to vwap_5d. Every size is ambiguous at 1 bp.

The risk measure changes the decision. With the calibrated 95% CVaR multiplier
(2.28 on the synthetic panel), the point-optimal schedule becomes immediate, the
minimax-regret schedule becomes vwap_3d, and the point rule's worst-case regret
rises from 8.07 to 34.82 bps, against 17.19 bps for the recommended schedule.

A ±20% perturbation of sigma, ADV, and spread does not change the recommended
schedule in this sample, but no perturbation is certified at 1 bp; worst-case
regret reaches 10.0 bps. The recommendation is stable; its certification is not.

### Real-data risk calibration

On the licensed 18-ETF panel, 2007–2026, with a chronological 60/40 split:

| Interval | Nominal 90% | Nominal 95% | 90% width |
|---|---:|---:|---:|
| raw normal | **84.8%** | **90.0%** | 287.8 bps |
| recalibrated normal | 90.8% | 94.4% | 353.2 bps |
| split conformal | 89.1% | 94.2% | 330.9 bps |

The raw normal multiplier undercovers by about 5 percentage points at both
levels. The standardised residuals have SD 1.25 and excess kurtosis 4.26. The
undercoverage survives mid, typical, and close execution-price proxies
(84.8%, 83.4%, 79.7% at nominal 90%); the empirical 95% CVaR multiplier is
2.40–2.82 against the normal 2.06. The magnitude is proxy-dependent; the
direction is not.

### RobustFolio bridge

The bridge consumes the actual B1/B3/M2 weight paths: 168 monthly rebalances,
18 ETFs, corrected eligibility lag, 250M AUM, and an expanding-window CVaR
multiplier known at each rebalance.

| Method | Rule | Net Sharpe | Annual cost drag |
|---|---|---:|---:|
| B1 | fixed 10 bps | 0.4213 | 4.03 bps |
| B1 | certified / minimax-regret | 0.4154 | 10.38 bps |
| B3 | fixed 10 bps | 0.6227 | 21.22 bps |
| B3 | certified / minimax-regret | 0.5961 | 49.01 bps |
| M2 | fixed 10 bps | 0.7235 | 21.52 bps |
| M2 | certified / minimax-regret | 0.7001 | 45.98 bps |

The ranking B1 < B3 < M2 is stable across every execution rule tested. The naive
10 bps assumption understates the B3/M2 cost drag by about 2.1–2.3× and the B1 drag
by about 2.6×. The schedule decision is largely certifiable (92–97% of child
orders at 1 bp), while the cost-level error moves net Sharpe by 0.023–0.027 for
B3/M2.

The implementation margin is not a rank change. It is a magnitude error. That is
the distinction the project is built to make.

---

## What this means

- **The schedule choice is not identified.** A point-optimal answer can have a
  worst-case regret several times the certification tolerance. Report the set and
  the regret, not only the point.
- **The cost level is the larger error.** On the bridge, the execution rule is
  stable while the naive cost assumption is off by about 2×. A project that
  reports only one of these has misidentified the binding uncertainty.
- **The risk price is a decision variable.** The normal multiplier undercovers on
  real data; the calibrated CVaR multiplier changes the recommendation. Do not
  inherit a risk price silently.
- **Certification is conditional.** The gate is only as credible as the declared
  credal set and the declared tolerance. It is not a p-value and not a universal
  recommendation.
- **The bridge is not a portfolio replication.** It consumes the weights; it does
  not re-run RobustFolio's eight-gate conjunction.

---

## What it does not show

Daily OHLCV cannot identify intraday liquidity, order-book shape, or a specific
fill. The spread is a high-low proxy; the risk calibration is a daily-proxy test,
not a fill study. The credal set is a judgment, not a confidence set. The bridge
is one snapshot, one AUM, and one panel. There is no live-trading claim and no
alpha claim.

---

## Reproduce

```bash
pip install -e .
execution-lab demo --out results/demo
execution-lab decide --ticker VNQ --shares 250000 --price 90 \
  --adv 2000000 --sigma 0.014 --spread-bps 6 --table
execution-lab calibrate-risk --panel data/demo/etf_daily.csv
execution-lab audit-weights --panel data/demo/etf_daily.csv \
  --weights examples/weight_history.csv --aum 250000000
```

The synthetic demo is the public reproduction path. The real-data calibration and
the RobustFolio bridge require the owner's licensed snapshot and are aggregate-
only; see `docs/REAL_DATA_DECISION_CHECK.md`.

**Method:** `docs/METHOD.md` · **Limitations:** `docs/LIMITATIONS.md` ·
**Claims:** `docs/CLAIMS.md` · **Portfolio link:** `docs/PORTFOLIO_LINK.md` ·
**Decision protocol:** `docs/DECISION_RELIABILITY.md`
