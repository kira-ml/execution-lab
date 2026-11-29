# Framing — Applying the Mental Models

This project uses the 12-root mental-models framework as its decision discipline.
The purpose of this file is to make the reasoning auditable: which models were
selected, what artifact each produced, and which gates pass or remain open.

The framing changed in v0.2.0. v0.1.0 asked whether a portfolio edge survives
realistic costs. v0.2.0 asks whether the **execution decision** is reliable under
the cost models that cannot be identified, and whether the portfolio verdict
survives implementation. The cost decomposition is now the instrument, not the
result.

---

## 1. Decision and selector

**Decision:** given a target trade list and a pre-declared schedule menu, choose
a schedule, certify whether the choice is robust over a declared credal set, and
report whether the portfolio verdict survives the implementation rule.

**Selector:** a decision-reliability problem calls for **1, 2, 5, 6, 9, 10, 11,
12** plus parsimony. The data-identifiability character adds **3, 4, 8**.

| Model | Role in this project |
|---|---|
| 1. First Principles | Cost is size × volatility × liquidity × urgency × schedule; the decision is a map from state to action, not a point estimate |
| 2. Constraints / Opportunity Cost | The binding constraint is model ambiguity, not compute; every extra schedule buys a smaller menu and a larger multiple-testing problem |
| 3. Decomposition | Data → state → cost → schedule → loss → decision → certificate → bridge, with explicit contracts |
| 4. Orders of Magnitude | Fermi estimate the cost and risk terms; check that the certification tolerance is the same order as the decision margin |
| 5. Inversion | Attack point-optimal overconfidence, proxy sensitivity, state error, bridge overclaim, and gate theatre |
| 6. Bayesian / Credal | `k` has a credal set, not a posterior; report the set and the regret, not a point estimate |
| 7. Causal Hierarchy | Accounting identity plus a behavioural impact assumption; the bridge is observational, not a causal claim |
| 8. Information | Daily OHLCV has signal for schedule ranking and risk calibration, not for intraday impact or fills |
| 9. Expected Value | Choose the simplest decision rule that supports the action: minimax regret over a declared set, with a tolerance |
| 10. Fat Tails / Ruin | The risk model is calibrated on the tail; capacity stress; no live trading, so no capital ruin |
| 11. Convexity | Small reusable decision layer; downside bounded by research-only scope; the bridge opens the portfolio-level question |
| 12. Feedback / Selection | Public demo, CI, manifest, external review; the bridge consumes another project's output and creates a feedback loop |

---

## 2. Phase 1 — Frame and ground

### First principles

- A trade consumes liquidity; the price paid depends on size relative to volume,
  volatility, spread, and urgency.
- A schedule allocates the order across time and volume.
- Spreading reduces impact but exposes the order to price drift.
- Daily OHLCV observes the range and volume, not the intraday path.
- The cost parameters are not identified from daily data. A point estimate is a
  modelling choice, not a measurement.
- A decision is not a cost number. Two schedules can have the same expected cost
  and different worst-case regret; one can be point-optimal and not certifiable.

**Noise floor:** with daily data, the model cannot resolve intraday impact. The
smallest defensible claim is a conditional decision over a declared set of impact
laws, with a calibrated risk scale and a stated proxy.

### Constraint table

| Constraint | Binding? | Consequence |
|---|---|---|
| No order-book data | Yes | Stylised impact, no microstructure claim |
| `k` not identified | Yes | Credal set + minimax regret + certification, not a point estimate |
| Risk law not known | Yes | Out-of-sample calibration; normal vs conformal; calibrated CVaR multiplier |
| No vendor redistribution | Yes | Synthetic public demo; local real-data checks aggregate only |
| No live trading | Yes | No broker, no routing, no capital at risk |
| Reproducibility | Yes | Checked-in panel, fixed seed, manifest, decision record |
| Time / scope | Yes | No UI, no platform, small schedule menu |

### Architecture and interfaces

```
data.Panel ──► compute_market_state ──► MarketState
                                      │
schedules.Schedule ──► simulator.simulate_order ──► ExecutionResult
                                      │
                     ambiguity.schedule_loss_table ──► LossTable
                                      │
                     ambiguity.audit_order ──► DecisionAudit
                                      │
          decision_record.from_audit ──► DecisionRecord (portable)
                                      │
portfolio.run_backtest ──► Backtest ──► apply_cost_model
                                      │
bridge.audit_weight_history ──► ImplementationAudit
                                      │
risk_calibration ──► coverage / tail multiplier ──► decision risk price
                                      │
                              report / demo / CLI
```

Invariants:

- `Panel` fields share the index and tickers; prices are positive; high ≥ low.
- `Schedule.fractions` sum to 1; `volume_fractions` sum to ADV-days.
- `ExecutionResult` slice costs sum to the parent cost; slice shares sum to `Q`.
- `LossTable` is `|schedules| × |models|`; every reduction returns a name, not an
  index.
- A dominant schedule has zero regret in every model.
- The bridge executes strictly after the weight date.
- The decision record's `chosen_action` is in its `action_set`.

### Fermi estimate

Take a 10%-of-ADV order, daily volatility 1.4%, `k = 0.5`, quoted spread 7 bps:

```
impact ≈ 0.5 × 140 bps × sqrt(0.10) ≈ 22 bps
half-spread ≈ 3.5 bps
commission ≈ 0.5 bps
expected cost ≈ 26 bps
```

Timing risk for a 1-day VWAP ≈ `σ × sqrt(1/3) ≈ 58 bps`; for a 5-day VWAP ≈
`σ × sqrt(5/3) ≈ 181 bps`.

**Implication:** timing risk dominates expected cost for volatile assets. The
optimal schedule is a risk-preference decision, not a pure cost minimisation.
This is why the demo reports a preference frontier and a calibrated risk price,
not a single "best" schedule.

---

## 3. Phase 2 — Invert and falsify

| Failure vector | Test / kill criterion |
|---|---|
| Look-ahead in target weights | Weights use `d−1`; truncated-panel test |
| Look-ahead in the bridge | Execution is the next trading day; test asserts `execution > weight date` |
| Units off by 1e4 or notional | bps↔dollar tests; decomposition sums |
| Impact decreases with size/vol | Monotonicity tests |
| Point-optimal overconfidence | Reversal map; point worst-case regret vs minimax regret |
| Certifying by dominance when no schedule dominates | Dominance set is empty; certification uses regret |
| Gate theatre at a loose tolerance | Report the tolerance frontier, not only the label |
| Risk law assumed normal | Coverage on a later window; conformal comparator |
| Proxy chosen to preserve a conclusion | Mid / typical / close proxy sensitivity |
| State error hidden | ±20% sigma, ADV, spread perturbation |
| Bridge overclaim | Report ranking and cost level separately; do not re-run the portfolio gate |
| Synthetic results read as empirical | Prominent label; separate local-data report |
| Cost-level error confused with schedule-choice error | Bridge reports both |
| Scope creep to platform | No broker/network in the package; non-goals |

**Kill criteria:** if the accounting does not add up, if point-in-time tests fail,
if the decision record is not reproducible from the manifest, or if the demo
cannot run from public data, the build is not acceptable.

---

## 4. Phase 3 — Audit information and causality

| Source | Signal | Limit |
|---|---|---|
| Daily close | returns, volatility | no intraday path |
| Daily high/low | range, spread proxy | range includes news; proxy is not a quote |
| Daily volume | ADV, participation | no intraday profile |
| Synthetic panel | controlled dispersion | not a market |
| Realised daily-VWAP shortfall | risk-scale validation | proxy, not fills; overlapping horizons |
| Observed execution costs | direct `k` evidence | needs external data |
| Target-weight history | portfolio implementation margin | not the full portfolio gate |
| Order book | true liquidity | unavailable |

**Causal hierarchy:** the cost decomposition is an accounting identity given its
inputs. The impact equation is an observational approximation. The schedule
comparison is a counterfactual *under the model*. The bridge is an observational
audit of a weight path, not a causal estimate of what would have happened. No
claim is made that executing a schedule would cause a particular market outcome.

**Credal stance:** the cost parameters are not identified. The output is a
decision over a declared set, a worst-case regret, and a certification label.
The set is not a posterior and has no probability law. The risk multiplier is
estimated on a calibration window and tested on a later window; the difference
matters.

---

## 5. Phase 4 — Decide and build the simplest baseline

**Decision memo:** build the smallest decision layer that supports the action:

1. Gross returns (no cost).
2. Fixed 10 bps (the naive baseline).
3. Spread + commission (linear).
4. Square-root impact with a point `k`.
5. Credal set over `k`, spread, and exponent.
6. Point, minimax, minimax-regret, dominant-set rules.
7. Certification at a declared tolerance.
8. Calibrated risk price.
9. Bridge to target weights.

No ML slippage model is added. There is no out-of-sample execution dataset to
justify one, and a learned model would not identify `k`; it would add a second
layer of unidentifiable flexibility. The ML connection is the decision layer that
consumes ML-generated portfolio weights, not a decorative model.

**Payoff map:**

- Downside bounded: research-only, no capital, no live orders.
- Upside open: a reusable decision layer for RobustFolio and Epistemic DRO; a
  portable decision record; a public demonstration of decision discipline.
- Cost: a small package, a synthetic demo, two local validation runs, and docs.

---

## 6. Phase 5 — Deploy and monitor

There is no deployed trading policy, so the monitoring plan is about the
**research artifact**, not the market:

- CI runs tests, lint, and the demo on Python 3.10–3.12.
- The demo manifest records the panel hash, parameters, and output list.
- Each decision writes a portable `decision_record.json`.
- The risk calibration writes coverage, width, proxy, split, and regime tables.
- The bridge writes aggregate summaries and records; raw weights stay local.
- External review is the remaining gate; if it does not happen after two asks,
  freeze and document rather than polish indefinitely.

**Goodhart counter-metrics:** cost alone is gameable. The report pairs it with
timing risk, turnover, certification rate, worst-case regret, rank sensitivity,
capacity, and the implementation margin. A lower-cost schedule that is never
certified is not a better decision.

---

## 7. Gates

| Gate | Status | Evidence |
|---|---|---|
| No silent leakage | Pass | Point-in-time state; `d−1` weights; bridge execution lag |
| No complexity without a baseline | Pass | Gross → fixed → linear → impact → credal set |
| No single-metric deployment | Pass | Cost + risk + regret + certification + rank + capacity |
| No causal policy without a causal argument | N/A | No policy intervention; the bridge is observational |
| No optimization without a binding constraint | Pass | Model ambiguity is binding; cost level is the larger bridge error |
| No feasibility claim without an order-of-magnitude estimate | Pass | Fermi estimate above |
| No architecture without interfaces | Pass | Decision record and bridge schema |
| No scale without a feedback/holdout plan | Pass for risk, partial for cost | Temporal calibration; capacity stress; cost model remains unidentified |
| No ruinous downside | Pass | No live trading |
| No uncalibrated certainty | Partial | Risk scale calibrated; expected cost not identified; stated |

---

## 8. What would change the decision

- A legally usable intraday dataset that identifies `k` out of sample. The credal
  set would shrink; the certification label would become more informative.
- A bridge run on a second portfolio snapshot that changes the ranking. That
  would make the implementation margin a portfolio-level risk, not a cost-level
  correction.
- A real-data calibration that fails to reproduce the undercoverage under a
  second proxy or split. The claim would be demoted to a proxy-specific
  diagnostic.
- A reviewer who finds a unit, accounting, or gate error. The project records
  the objection and fixes it; it does not tune the proxy to preserve the result.
- A scope request for live routing. That is a different project, and the answer
  is no.

The one question that routes every future choice:

> **What decision does this change, what is the binding constraint, and how could
> I be wrong?**
