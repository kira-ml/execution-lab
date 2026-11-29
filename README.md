# Execution Lab

**Implementation decision reliability for portfolio execution** · *Decision Reliability for Financial ML*

[![ci](https://github.com/kira-ml/execution-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/kira-ml/execution-lab/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/kira-ml/execution-lab?label=release)](https://github.com/kira-ml/execution-lab/releases/latest)

[Overview](#overview) · [Findings](#findings) · [Method](#method) · [Results](#results) · [Quickstart](#quickstart) · [Architecture](#architecture) · [Documentation](#documentation)

**v0.3.0** · product MVP release candidate · external review pending · research artifact, no live-trading claim.

> **The question.** Given a target trade list and a pre-declared menu of execution
> schedules, is the schedule choice justified across the defensible range of cost
> models — and does the portfolio verdict survive implementation?

A cost calculator returns a number. Execution Lab returns a **decision record**:
the schedule it recommends, the models in which that schedule is optimal, the
worst-case regret of the choice, whether the choice clears a pre-declared
certification tolerance, and what happens to a portfolio ranking when the rule is
applied to actual target weights.

This is a research artifact in the portfolio, alongside
[RobustFolio](https://github.com/kira-ml/robustfolio) and
[Epistemic DRO](https://github.com/kira-ml/epistemic-dro). It is not a live
execution system and makes no alpha claim.

---

## Overview

A backtest that subtracts 10 bps assumes away the hardest part of implementation.
The usual response is a more elaborate cost model. That response misses the
decision problem: the cost parameters are not identified from daily data, so a
more precise point estimate can create false confidence rather than reduce it.

Execution Lab treats the unidentified parameters as a **credal set** — a finite,
declared set of defensible models — and asks whether the schedule choice survives
it. The unit of analysis is the decision, not the cost estimate.

| | |
|---|---|
| **Decision** | Which execution schedule, and does the portfolio verdict survive implementation? |
| **Specialization** | Decision Reliability for Financial ML |
| **Core method** | Credal set + calibrated risk → loss matrix → minimax regret → certification gate → portfolio bridge |
| **Evidence** | Synthetic demo · 18-ETF local calibration · actual RobustFolio B1/B3/M2 bridge |
| **Engineering** | 126 tests · Python 3.10–3.12 · CI · PostgreSQL + Streamlit console · portable decision record |
| **Boundary** | Research artifact; no live trading, no alpha claim, no order-book claim |

### What it demonstrates

| Capability | Artifact |
|---|---|
| **Identification** | A declared credal set, a reversal map, and a dominant set — not a point `k` |
| **Calibration** | Temporal coverage of raw normal, recalibrated normal, and split-conformal shortfall intervals |
| **Uncertainty** | Worst-case regret and a certification gate at a declared tolerance |
| **Stress** | Order size, AUM, spread multiplier, risk aversion, and ±20% state error |
| **Audit** | `decision_record.json`, per-rebalance records, and a manifest with the panel hash |
| **Communication** | A claim/evidence/limitation card with explicit evidence tiers and falsifiers |

### What it is not

- Not a live trading system, order router, or brokerage connection.
- Not a fill simulator; daily OHLCV cannot identify intraday impact.
- Not an alpha claim or a production execution engine.
- Not a re-run of RobustFolio's eight-gate conjunction; the bridge is an
  implementation audit of the shared object.

---

## Findings

Three results define the project. Each is conditional on the declared model set,
the data tier, and the stated tolerance.

| Finding | Tier | Evidence | Why it matters |
|---|---|---|---|
| **The point-optimal schedule is not certified at a tight tolerance.** | Demonstration | 10%-of-ADV VNQ on the synthetic panel: `vwap_5d` is point-optimal and minimax-regret, but **AMBIGUOUS at 1 bp**, with **8.07 bps** worst-case regret over 25 models. | A point-optimal schedule can be a near-tie at the model boundary. The label makes the ambiguity visible instead of hiding it in a point estimate. |
| **The raw normal risk price undercovers on real data.** | Local validation | 18-ETF licensed panel: nominal 90% coverage is **84.8%** (mid), **83.4%** (typical), **79.7%** (close). The empirical 95% CVaR multiplier is **2.40–2.82**, against the normal 2.06. | The schedule decision uses the risk term. If the multiplier is assumed normal, the decision inherits a false risk price. |
| **The cost level is the binding error, not the ranking, in this bridge sample.** | Bridge | Actual RobustFolio B1/B3/M2 weights, 168 rebalances: the ranking B1 < B3 < M2 is stable under every rule, while the naive 10 bps assumption understates B3/M2 cost drag by **2.1–2.3×** and B1 by **2.6×**. | A portfolio verdict can be directionally right and off by a factor of two in magnitude. The bridge makes the implementation margin explicit. |

### Research contribution

1. **A decision-first execution audit.** The unidentified cost parameters are a
   declared credal set, not a point estimate. The output is a minimax-regret
   schedule, a dominant set, and a certification label at an explicit tolerance.
2. **A calibrated risk price.** The normal timing-risk multiplier is tested on a
   later window against realised shortfalls, compared with a conformal interval,
   and replaced by an empirical 95% CVaR multiplier in the decision.
3. **An implementation bridge.** Actual portfolio target weights are priced under
   several execution rules, separating *ranking stability* from *cost-level
   error*. A portfolio can be directionally right and 2× wrong in magnitude.
4. **A portable decision record.** The audit emits a small shared schema — action
   set, rule, ambiguity set, gate, tolerance, status, regret, evidence tier,
   falsifier, manifest — that the other portfolio projects can adopt.

---

## Decision flow

```mermaid
flowchart LR
    subgraph Inputs
        M[Market state]
        A[Schedule menu]
        W[Target weights]
    end
    subgraph Audit[Execution decision audit]
        T[Credal set Θ]
        L[Loss matrix over a and θ]
        R[Decision rules]
        G{Certification gate}
    end
    M --> L
    A --> L
    T --> L
    L --> R
    R --> G
    G -->|max regret ≤ τ| C[CERTIFIED]
    G -->|max regret > τ| U[AMBIGUOUS]
    W --> B[Implementation bridge]
    R --> B
    B --> V[Does the portfolio verdict survive?]
```

The audit is a map from a market state and a trade list to an action, a regret
bound, and a status. The bridge applies the same map to every child order in a
portfolio rebalance.

---

## Method

For a parent order with `Q` shares, price `P`, daily volatility `σ`, average
daily volume `V`, and quoted spread `s`, a schedule is a vector of slice
fractions `x`, volume shares `v`, and times `t`. Under a cost model
`θ = (k, spread multiplier, exponent)`:

```text
participation_i = Q · x_i / (V · v_i)
impact_i        = k · σ_bps · participation_i^exponent
expected_cost   = s(θ)/2 + commission + Σ x_i · impact_i
timing_risk     = σ_bps · sqrt(x' M x),    M_ij = min(t_i, t_j)
loss            = expected_cost + λ · q · timing_risk
```

`σ_bps = σ · 1e4`; all costs are in basis points of the parent notional. `q` is
the risk multiplier: `1` for a standard-deviation penalty, `2.06` for a normal
95% CVaR, or the calibrated empirical multiplier. `λ` is a preference, not an
estimate.

### Decision rules

| Rule | Objective | Role |
|---|---|---|
| **Point** | `argmin_a L(a, θ̂)` at the reference model | The answer most analyses would give; a comparator, not the recommendation |
| **Minimax** | `argmin_a max_θ L(a, θ)` | Worst-case loss; conservative, insensitive to the shape of the model set |
| **Minimax regret** | `argmin_a max_θ [L(a, θ) − min_b L(b, θ)]` | Default robust rule; scale-free and measured in the decision's units |
| **Dominant set** | Schedules optimal in every model | The strongest claim; often empty |
| **Certification** | `max regret ≤ τ` at the declared tolerance | The gate; `CERTIFIED` or `AMBIGUOUS` |

The recommended schedule is the dominant schedule if one exists; otherwise it is
the minimax-regret schedule. The certification label is **not** a claim that the
schedule is best in the true model. It is a conditional claim: if the true model
is in the declared set, the true regret is at most the tolerance. The credibility
of the statement is the credibility of the set.

### Risk calibration

The timing-risk model is tested on a later window using realised daily-VWAP
shortfalls. Three intervals are compared:

- the **raw normal** claim (`1.645` at 90%);
- a **recalibrated normal** with location and scale estimated on the calibration
  window;
- a **split-conformal** band on the absolute centred residual.

Coverage is measured on dates the calibration did not see. The empirical 95%
CVaR multiplier feeds back into the loss. The expected-cost model remains
unidentified; the calibration tests the **risk scale**, not the mean impact.

### Portfolio bridge

The bridge consumes a `date × ticker` target-weight history, builds the trade
list, and prices every child order under fixed 10 bps, immediate, VWAP, point,
minimax-regret, and certified rules. It reports net Sharpe, cost drag, turnover,
certification share, and worst-case regret. The real-data bridge uses an
**expanding-window** CVaR multiplier: each rebalance sees only shortfalls that
were observable before it.

Full equations, point-in-time rules, and falsifiers: [`docs/METHOD.md`](docs/METHOD.md).
Decision protocol: [`docs/DECISION_RELIABILITY.md`](docs/DECISION_RELIABILITY.md).

---

## Results

### Synthetic decision audit

**Tier: demonstration.** The order is 10% of ADV in the least-liquid demo asset
(VNQ), with `k = 0.5`, a 6.96 bp spread proxy, and risk aversion 0.05.

| Ambiguity set | Models | Point-optimal | Minimax-regret | Certification at 1 bp | Worst-case regret |
|---|---:|---|---|---|---:|
| core | 9 | vwap_5d | vwap_5d | AMBIGUOUS | 3.57 bps |
| base | 25 | vwap_5d | vwap_5d | AMBIGUOUS | 8.07 bps |
| stress | 50 | vwap_5d | vwap_5d | AMBIGUOUS | 9.70 bps |

The point-optimal schedule is not stable across order size: **immediate** at
1%–5% of ADV, **vwap_5d** at 10%–20%, and **pov_5pct** at 30%. The
minimax-regret choice moves from **vwap_3d** to **vwap_5d**. Every size is
ambiguous at a 1 bp tolerance. The tolerance is a decision parameter: the same
base recommendation certifies at 10 bp. The label is a function of the declared
tolerance, not a property of the asset.

![Where the optimal schedule changes](docs/figures/fig_decision_map.png)

The risk measure is also decision-relevant. Replacing the standard-deviation
penalty with the calibrated 95% CVaR multiplier (2.28 on the synthetic panel)
changes the point-optimal schedule from **vwap_5d** to **immediate**, the
minimax-regret schedule to **vwap_3d**, and raises the point-optimal worst-case
regret from 8.07 to **34.82 bps**, against **17.19 bps** for the recommended
schedule. The choice of risk price is not cosmetic.

Perturbing the market-state inputs (sigma, ADV, spread) by ±20% does not change
the recommended schedule in this sample, but it never produces a certification
at 1 bp; the worst-case regret rises to about 10 bps. The recommendation is
stable; its certification is not.

### Real-data risk calibration

**Tier: local validation.** The 18-ETF licensed snapshot from RobustFolio,
2007–2026; the risk calibration and weight audit are aggregate-only. The raw
data are not redistributed.

| Interval | Nominal 90% | Nominal 95% | 90% width |
|---|---:|---:|---:|
| raw normal (`model`) | **84.8%** | **90.0%** | 287.8 bps |
| recalibrated normal | 90.8% | 94.4% | 353.2 bps |
| split conformal | 89.1% | 94.2% | 330.9 bps |

The raw normal multiplier undercovers by 5.2 percentage points at 90% and 5.0
points at 95%. The standardised residuals have SD 1.25, skew −0.55, and excess
kurtosis 4.26. The undercoverage survives all three execution-price proxies:

| Proxy | Raw normal 90% | Recalibrated normal 90% | Conformal 90% | Empirical 95% CVaR |
|---|---:|---:|---:|---:|
| mid | 84.8% | 90.8% | 89.1% | 2.40 |
| typical | 83.4% | 90.8% | 89.3% | 2.51 |
| close | 79.7% | 91.1% | 89.7% | 2.82 |

The normal 95% multiplier is 2.06. The empirical multiplier is larger under every
proxy tested; the size of the correction is proxy-dependent. That is the reason
the decision layer can use a calibrated multiplier instead of the normal one.

![Real-data risk coverage](docs/figures/fig_risk_coverage_real.png)

### RobustFolio bridge

**Tier: bridge.** Actual B1 (equal weight), B3 (sample MVO), and M2 (no-views
Black–Litterman) weight paths: 168 monthly rebalances, 18 ETFs, corrected
eligibility lag, 250M AUM. The audit uses an expanding-window CVaR multiplier.
The weight paths are derived from the licensed snapshot and are not
redistributed.

| Method | Rule | Net Sharpe | Annual cost drag |
|---|---|---:|---:|
| B1 | fixed 10 bps | 0.4213 | 4.03 bps |
| B1 | certified / minimax-regret | 0.4154 | 10.38 bps |
| B3 | fixed 10 bps | 0.6227 | 21.22 bps |
| B3 | certified / minimax-regret | 0.5961 | 49.01 bps |
| M2 | fixed 10 bps | 0.7235 | 21.52 bps |
| M2 | certified / minimax-regret | 0.7001 | 45.98 bps |

Two findings matter:

1. **The naive 10 bps assumption is not conservative in this bridge sample.** It
   understates the cost drag by about **2.1–2.3×** for the turnover-heavy B3 and
   M2 books and by **2.6×** for B1. Net Sharpe falls by 0.023–0.027 for B3/M2 and
   by 0.006 for B1.
2. **The portfolio ranking survives the execution rule in this bridge sample.**
   B1 < B3 < M2 under every rule tested, including immediate and VWAP. The
   schedule decision is not the binding constraint for the ranking in this sample;
   the cost **level** is. The M2−B3 gap is 0.101 under the naive rule and 0.104
   under the recommended rule, both below RobustFolio's 0.20 materiality bar in
   this bridge. The bridge does not re-run RobustFolio's full gate.

The recommended rule certifies **92–97%** of child orders at a 1 bp tolerance;
the p95 worst-case regret is **15–17 bps**. Most orders are small and easy; the
tail is not, and the mean hides it.

The bridge is a demonstration on the shared object, not a replacement for the
portfolio evaluation. Its value is that it makes the implementation margin
visible: a portfolio verdict can be directionally stable while its magnitude is
off by a factor of two.

### Evidence tiers

| Tier | What it means | What it supports |
|---|---|---|
| **Demonstration** | Synthetic panel, fixed seed, method illustration | The method works; the numbers are not empirical. |
| **Local validation** | Licensed snapshot, aggregate results, fixed split | A conditional statement about this sample and proxy. |
| **Bridge** | Actual weight paths from another project, aggregate results | A conditional statement about the implementation margin. |
| **Confirmatory** | Pre-registered rule, blind sample | Not claimed. |

A number without a tier is not a claim. The full claim card is
[`docs/CLAIMS.md`](docs/CLAIMS.md).

---

## Decision record

The audit emits a portable record that the other portfolio projects can adopt:

```json
{
  "project": "execution-lab",
  "decision_id": "demo-VNQ",
  "as_of": "2024-12-30",
  "action_set": ["immediate", "twap_1d", "vwap_1d", "twap_3d", "vwap_3d", "twap_5d", "vwap_5d", "pov_5pct"],
  "chosen_action": "vwap_5d",
  "decision_rule": "minimax_regret",
  "loss_units": "bps_of_notional",
  "ambiguity_set": "base_25_models",
  "gate": "worst_case_regret<=tolerance",
  "tolerance": 1.0,
  "status": "AMBIGUOUS",
  "worst_case_regret": 8.07,
  "evidence_tier": "demonstration",
  "falsifier": "A declared model set in which the recommended schedule is dominated by another schedule with lower worst-case regret.",
  "manifest_hash": "2d232864f1f92561"
}
```

The record is the audit contract: action set, rule, ambiguity set, gate,
tolerance, status, regret, evidence tier, falsifier, and manifest. The example is
abridged; the artifact carries full precision. The schema is documented in
[`docs/PORTFOLIO_LINK.md`](docs/PORTFOLIO_LINK.md).

---

## Quickstart

```bash
pip install -e .
execution-lab demo --out results/demo
```

Open `results/demo/report.md`. The demo writes the decision audit, order-size
map, preference and tolerance frontiers, state sensitivity, risk calibration,
bridge summaries, figures, manifest, and decision record.

| Command | What it does |
|---|---|
| `execution-lab decide ...` | Audits one order under a declared ambiguity set |
| `execution-lab calibrate-risk --panel ...` | Tests the timing-risk scale on a later window |
| `execution-lab audit-weights --panel ... --weights ...` | Prices a target-weight history under several execution rules |
| `execution-lab simulate` / `sensitivity` / `rank` / `calibrate` | The v0.1.0 cost engine, unchanged |

Audit one order:

```bash
execution-lab decide --ticker VNQ --shares 250000 --price 90 \
  --adv 2000000 --sigma 0.014 --spread-bps 6 \
  --ambiguity base --certification-bps 1 --table
```

Audit a target-weight history:

```bash
execution-lab audit-weights --panel data/demo/etf_daily.csv \
  --weights examples/weight_history.csv --aum 250000000 \
  --rules fixed_10bps,point,minimax_regret,certified
```

### Decision console (PostgreSQL + Streamlit)

The product layer is a local web console. PostgreSQL is the system of record for
datasets, runs, the normalized loss matrix, and bridge records.

![Execution Lab decision console](docs/figures/console_overview.png)

```bash
pip install -e ".[app]"

# Option A: use the project-local PostgreSQL cluster
python scripts/setup_local_postgres.py
python scripts/init_db.py
streamlit run app.py

# Option B: use the existing PostgreSQL server
# export EXECUTION_LAB_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/execution_lab
```

| Workspace | What a user does |
|---|---|
| **Data** | Load the synthetic demo or upload a panel/weight history; validate and store it |
| **Order Decision** | Auto-fill a market state, choose the credal set and risk price, audit the schedule, save the run |
| **Portfolio Audit** | Price a target-weight history under fixed, point, minimax-regret, and certified rules |
| **Run History** | Inspect the persisted loss matrix and bridge records; replay an order decision and verify its run hash |
| **Method** | Read the evidence tiers and limitations inside the app |

The app does not silently fall back to memory when PostgreSQL is unavailable; it
shows the setup commands. See [`docs/PRODUCT.md`](docs/PRODUCT.md) for the
architecture, schema, workflows, and the reproducibility contract.

---

## Architecture

```mermaid
flowchart TD
    D[Panel / point-in-time market state] --> S[Cost simulator]
    S --> L[Loss matrix over schedules × models]
    A[Credal set] --> L
    L --> R[Decision audit]
    R --> G[Certification gate]
    R --> DR[Decision record]
    W[Target weights] --> B[Bridge]
    R --> B
    B --> I[Implementation audit]
    S --> P[Portfolio backtest]
    P --> B
```

| Module | Responsibility |
|---|---|
| `data.py` | Panel validation, synthetic generator, point-in-time market state |
| `costs.py` / `schedules.py` / `simulator.py` | Cost primitives, immediate/TWAP/VWAP/POV schedules, decomposition and timing risk |
| `ambiguity.py` | Credal set, loss matrix, point/minimax/minimax-regret/dominance rules, certification |
| `risk_calibration.py` | Realised shortfalls, normal vs conformal coverage, empirical tail multiplier |
| `bridge.py` | Target weights → trade list → implementation audit |
| `decision_record.py` | Portable decision-record schema |
| `portfolio.py` | Weight construction, backtest, cost models, ranking |
| `demo.py` / `cli.py` / `report.py` | One-command experiment, command line, tables and figures |

<details>
<summary>Full repository layout</summary>

```text
app.py                           Streamlit decision console
.streamlit/config.toml           console theme
data/demo/etf_daily.csv          synthetic demo panel (checked in)
examples/weight_history.csv      three-rebalance weight history for the bridge
src/execution_lab/
  data.py                        panel validation, synthetic generator, state
  costs.py                       spread, commission, impact primitives
  schedules.py                   immediate / TWAP / VWAP / POV
  simulator.py                   cost decomposition and timing risk
  ambiguity.py                   credal set, loss table, decision rules, gate
  risk_calibration.py            realised shortfall and conformal coverage
  bridge.py                      target weights -> trades -> implementation audit
  decision_record.py             portable decision record
  db.py                          PostgreSQL repository and transactions
  service.py                     audit -> decision record -> persisted run
  sql/schema.sql                 tables, constraints, indexes, views
  portfolio.py                   weights, backtest, cost models, ranking
  calibration.py                 implied k and break-even analysis
  report.py                      tables, figures, Markdown
  demo.py                        one-command experiment
  cli.py                         command line
scripts/                         data, database, and local real-data runners
tests/                           unit, integration, PostgreSQL, and app tests
docs/                            method, limitations, decisions, claims, product
paper/                           two-page brief
```

</details>

---

## Data and scope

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

## Tests and CI

```bash
python -m pytest        # 126 tests
python -m ruff check .  # lint
```

The suite covers data validation, point-in-time state, impact monotonicity,
schedule accounting, cost additivity, timing-risk limits, portfolio accounting,
cost-model equivalence, calibration, the ambiguity decision rules, certification
logic, conformal coverage, the weight bridge, PostgreSQL dataset/run persistence,
exact replay, a Streamlit navigation smoke test, and an end-to-end demo. GitHub
Actions runs the suite and the demo on Python 3.10–3.12 with a PostgreSQL 18
service.

---

## Limitations

| Limitation | Consequence |
|---|---|
| **The ambiguity set is a judgment, not a confidence set.** | It is a finite list of defensible models with no probability law. The certification label is conditional on that list and the tolerance. |
| **The risk calibration is a daily-proxy test.** | It validates the timing-risk scale against a daily execution-price proxy, not against realised fills. The expected cost and impact remain unidentified. |
| **The bridge is one snapshot.** | It audits B1/B3/M2 on one licensed panel; it does not re-run RobustFolio's full gate or establish a universal ranking. |
| **No order-book realism.** | Daily OHLCV cannot see queue position, intraday volume bursts, or the path of the price during execution. |
| **No live-trading claim.** | There is no routing, brokerage connection, or alpha claim. |

The full list is in [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

**Non-goals:** live trading, order routing, brokerage integration, order-book
claims without order-book data, reinforcement learning or deep learning for its
own sake, and a trading platform.

---

## Documentation

| Document | What it answers |
|---|---|
| [`docs/DECISION_RELIABILITY.md`](docs/DECISION_RELIABILITY.md) | The shared decision protocol and the five questions |
| [`docs/PRODUCT.md`](docs/PRODUCT.md) | The PostgreSQL/Streamlit product, schema, workflows, and setup |
| [`docs/PORTFOLIO_LINK.md`](docs/PORTFOLIO_LINK.md) | How RobustFolio, Execution Lab, and Epistemic DRO divide the problem |
| [`docs/METHOD.md`](docs/METHOD.md) | Equations, point-in-time rules, calibration, bridge |
| [`docs/CLAIMS.md`](docs/CLAIMS.md) | Claim/evidence/limitation card with evidence tiers |
| [`docs/REAL_DATA_DECISION_CHECK.md`](docs/REAL_DATA_DECISION_CHECK.md) | The 18-ETF calibration and RobustFolio bridge |
| [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) | The full limitation and counter-metric list |
| [`docs/FRAMING.md`](docs/FRAMING.md) | The 12-model reasoning frame and failure vectors |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Decision log, pre-mortem, and design choices |
| [`docs/RESULTS.md`](docs/RESULTS.md) | The committed synthetic demo report |
| [`paper/execution-lab-brief.md`](paper/execution-lab-brief.md) | Two-page research brief |

---

## License

MIT. See [`LICENSE`](LICENSE). The synthetic demo panel is generated by the code
and redistributed under the same license. Vendor market data is not included.

---

## Citation

```bibtex
@software{talingting_execution_lab_2026,
  author  = {Talingting, Ken Ira Lacson},
  title   = {Execution Lab: Implementation Decision Reliability},
  year    = {2026},
  version = {0.2.0},
  url     = {https://github.com/kira-ml/execution-lab}
}
```

See [`CITATION.cff`](CITATION.cff) for the full metadata.

**Related projects:** [RobustFolio](https://github.com/kira-ml/robustfolio) ·
[Epistemic DRO](https://github.com/kira-ml/epistemic-dro).

---

*Not investment advice. No alpha claim. No live deployment.*
