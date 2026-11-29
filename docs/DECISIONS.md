# Decisions, Constraints, and Pre-Mortem

This file records the decisions that shaped v0.1.0. It follows the project's
default reasoning protocol: frame the mechanism, invert the claim, audit the
information, choose the simplest baseline, and define the deployment boundary.

---

## 1. Decision memo

**Decision:** build a transparent execution-cost laboratory that answers whether
a portfolio edge survives realistic costs, and how the strategy ranking changes
with order size, impact coefficient, and AUM.

**Why now:** the owner requested it on 2026-11-08. The original plan parked the
project behind an activation gate. The gate was not fully met:

- Robustfolio has `v1.1`, not `v1.1.1`;
- the Robustfolio DOI and external check are pending;
- the Epistemic DRO external reader and launch decision are pending;
- the portfolio page/synthesis status was not verified.

**Decision:** proceed on explicit owner override, record the override, and do not
describe the gate as satisfied. The build is scoped to the part that does not
depend on the missing gate items: the cost model, simulator, portfolio
integration, sensitivity, tests, and demo.

**What would reverse the decision:** if the owner wants the parked gate enforced,
stop and archive the build. If the model cannot be made internally consistent or
if the demo cannot run from public data, stop and narrow to a method note.

---

## 2. Constraint table

| Constraint | Type | What it binds | Response |
|---|---|---|---|
| No order-book data | Data | Cannot claim microstructure realism | Daily-data stylised model; explicit limitation |
| `k` not identified | Statistical | Cannot report a point estimate | Grid, implied `k`, break-even `k` |
| One asset class | Scope | Cannot claim cross-asset generality | ETFs only |
| 8–10 week effort cap | Time | Cannot build a platform | Small package, one demo, no UI |
| No vendor redistribution | Legal | Public demo cannot use raw prices | Synthetic panel; local real-data check aggregate only |
| No live trading | Safety | Cannot validate fills | No broker, no routing |
| Reproducibility | Engineering | Demo must run offline | Checked-in synthetic panel and fixed seed |
| Multiple comparisons | Statistical | A large schedule grid would overfit | Pre-declared menu of four families |

**Binding constraint:** data. Daily OHLCV cannot identify intraday impact. The
entire design follows from that: the contribution is the accounting and the
sensitivity, not a calibrated execution simulator.

---

## 3. Pre-mortem

| Failure vector | How it would show up | Mitigation |
|---|---|---|
| The model looks precise but is not identified | A single `k` and a single cost number | Always report a range and a break-even |
| Synthetic results are read as empirical | “Momentum has Sharpe 0.24” without the label | Prominent synthetic-data label; separate real-data check |
| Ranking experiment is rigged by a cost model | One schedule gets a hidden advantage | Same trade list for every model; pre-declared menu |
| Timing risk is double-counted | Risk added to expected cost | Risk is separate; objective explicitly labels λ |
| Span/impact units are wrong | Costs off by 1e4 or by notional | Unit tests on bps↔dollars; decomposition sums |
| Look-ahead in the portfolio backtest | Target weights use the execution close | Weights through `d-1`; truncated-panel test |
| POV silently violates its target | Actual rate above the target | Metadata records target, actual, capped |
| A duplicate schedule inflates the menu | POV equals VWAP 1d | De-duplicate by fractions/volume/time signature |
| Scope creep into a trading platform | Broker adapters, UI, live data | Hard non-goals; no network in the package |
| External review never happens | “Done” without a reader | Record attempts; freeze rather than polish |

**Kill criteria:** if the cost decomposition does not add up, if the point-in-time
tests fail, or if the demo cannot run from the checked-in panel, the build is not
acceptable.

---

## 4. Information audit

| Source | Signal | Noise / limitation | Use |
|---|---|---|---|
| Daily close | Return, volatility | Close-to-close, no intraday path | Strategy returns, timing-risk scale |
| Daily high/low | Range, spread proxy | Range includes volatility and news | Corwin-Schultz spread |
| Daily volume | ADV, participation | Daily aggregate, no intraday profile | Order sizing, impact |
| Synthetic panel | Controlled dispersion | Not a market | Exercise the method |
| Observed execution costs | Direct `k` evidence | Requires a separate dataset | Calibration, if available |
| Order book | True liquidity | Not available | Not used |

**Information conclusion:** the daily data has enough signal to rank schedules
under a common impact assumption and to show capacity sensitivity. It does not
have enough signal to estimate intraday impact. The lab is honest about the
difference.

---

## 5. Causal hierarchy

The model is an **accounting identity plus a behavioral assumption**:

- the cost decomposition is an identity given the assumed spread, commission,
  and impact;
- the impact equation is an observational approximation, not a causal estimate
  of a price response;
- the schedule comparison is a counterfactual under the model, not a randomized
  experiment.

There is no policy intervention and no causal claim about markets. The correct
reading is: “under this model, schedule A costs less than schedule B.” Not:
“executing schedule A would have caused a better fill in the market.”

---

## 6. Risk register

| Risk | Severity | Mitigation | Residual |
|---|---|---|---|
| Model risk: square-root impact is wrong | High | Sensitivity to `k`, exponent, and mode | Unresolved; stated |
| Data risk: spread proxy is noisy | Medium | Floor/cap, trailing median, limitation | Unresolved; stated |
| Capacity risk: impact grows with AUM | High | AUM stress to $50B; zero-crossing table | Model-dependent |
| Metric risk: lower cost hides higher risk | High | Cost + timing risk + turnover + rank | Managed by reporting |
| Overfitting risk: schedule menu too large | Medium | Pre-declared 10-schedule menu | Low |
| Reproducibility risk: synthetic data drift | Low | Fixed seed, manifest hash, test | Low |
| Scope risk: trading platform | High | No broker, no routing, no UI | Controlled |
| Review risk: no external reader | Medium | Record attempts; freeze | Pending |

No ruinous downside: the project cannot place orders or lose capital. The
“survival” constraint applies to the research claim, not to a trading book.

---

## 7. Gates

| Gate | Status | Evidence |
|---|---|---|
| No silent leakage | Pass | Point-in-time state test; weights through `d-1` |
| No complexity without a baseline | Pass | Gross, fixed 10bps, linear, impact |
| No single-metric deployment | Pass | Cost + timing risk + turnover + rank + capacity |
| No causal policy without a causal argument | N/A | No policy intervention |
| No optimization without a binding constraint | Pass | Data/identifiability is the binding constraint |
| No feasibility claim without an order-of-magnitude estimate | Pass | 10% ADV order costs ~16–31 bps in the demo |
| No architecture without interfaces | Pass | `data → costs → schedules → simulator → portfolio → report` |
| No scale without a feedback/holdout plan | Partial | AUM stress and `k` grid; no live monitoring (no deployment) |
| No ruinous downside | Pass | No live trading; research-only |
| No uncalibrated certainty | Pass | `k` range, break-even, bootstrap module |

---

## 8. Decision log

| Date | Decision | Reason |
|---|---|---|
| 2026-11-08 | Activate on owner override | Explicit owner request; gate not met |
| 2026-11-08 | Synthetic public demo | No vendor redistribution; offline reproducibility |
| 2026-11-08 | Daily-data square-root model | Simplest defensible model; `k` not identified |
| 2026-11-08 | Four schedule families, small menu | Charter requirement; limits multiple testing |
| 2026-11-08 | Default risk aversion 0.05 | Small penalty; demo reports frontier |
| 2026-11-08 | Timing risk vs arrival | Standard implementation shortfall; documented |
| 2026-11-08 | De-duplicate POV/VWAP | Avoid counting the same schedule twice |
| 2026-11-08 | No ML slippage model | No out-of-sample execution data; would be decorative |
| 2026-11-08 | Real-data check aggregate only | License and redistribution constraints |
| 2026-11-29 | Primary object is the execution decision | Cost number cannot represent a gate that fails |
| 2026-11-29 | Finite credal set, no model prior | Parameters unidentified; set is inspectable |
| 2026-11-29 | Minimax regret + certification gate | Scale-free regret; tolerance is a decision parameter |
| 2026-11-29 | Calibrate the risk scale on a temporal holdout | Raw normal undercovers on real data |
| 2026-11-29 | Bridge to actual RobustFolio weights | Technical portfolio link; do not re-run the gate |
| 2026-11-29 | Portable decision-record schema | One audit format across the portfolio |
| 2026-11-29 | No learned slippage model / no UI / no live path | No identifiable execution data; scope discipline |

---

## 9. Open questions

1. Which legally usable intraday dataset would identify `k` out of sample?
2. Should the primary benchmark be arrival or VWAP for a real desk?
3. Which portfolio should be the first production integration: Robustfolio or
   Epistemic DRO weights?
4. What is the minimum external review that makes the cost model credible?
5. Does the ranking stability in the synthetic demo survive on real data, or is
   it an artifact of the generated dispersion?

Question 5 is the most important. The real-data check is the first attempt at an
answer; it is not a substitute for an external reader.

**Update 2026-11-29:** question 3 is resolved for the technical bridge: the
Execution Lab now consumes the actual RobustFolio B1/B3/M2 weight paths. It does
not re-run RobustFolio's full gate. Questions 1, 2, 4, and 5 remain open.

---

## 10. v0.2.0 decision-reliability revision

### D-12 — The primary object is the execution decision

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Reframe the project from "does a portfolio edge survive costs?" to
"is the execution decision certified, and does the portfolio verdict survive
implementation?" The cost decomposition, schedule comparison, ranking, `k`
break-even, and capacity tables remain as instruments.

**Options considered:**

- Keep the cost-sensitivity framing. Simple, but it produces a number rather
  than a decision and cannot represent a gate that fails.
- Reframe around the decision. Requires a credal set, a decision rule, and a
  certification gate; it is the only option that supports the specialization.

**Reason:** the binding uncertainty is model ambiguity, not the arithmetic of a
point cost. A cost number cannot say whether the schedule choice is identified.

**Review:** before the next public release.
**Kill criterion:** if the decision layer adds no information beyond the cost
table, remove it rather than keep the terminology.

---

### D-13 — Use a finite credal set, not a point estimate or a probability prior

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Treat `k`, the spread multiplier, and the impact exponent as a
finite credal set. Report `core`, `base`, and `stress` sets. Do not assign
probabilities to the models.

**Reason:** the parameters are not identified from daily data. A probability
prior would be a researcher degree of freedom disguised as a belief. A finite
set is inspectable and produces a worst-case regret with a clear interpretation.

**Assumption:** the endpoints are defensible judgments. The `stress` set is a
collection of model families, not a continuous parameter space.

**Review:** before the next public release.
**Kill criterion:** if a reviewer shows that the set excludes a plausible model
that would reverse the recommendation, the set is too narrow and must be
widened or the claim demoted.

---

### D-14 — Minimax regret is the default robust rule; certification is a gate

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Recommend the dominant schedule if one exists; otherwise recommend
the minimax-regret schedule. Report point and minimax as comparators. Certify at
a declared regret tolerance `τ`; report the tolerance frontier.

**Reason:** minimax regret is invariant to additive model shifts and its units
are the decision's units. Dominance is a stronger claim but often empty.
Certification at `τ` is the decision-relevant gate; it is not a significance
test.

**Assumption:** the loss is a mean-risk score, not an expected utility. `τ` is a
preference, not a statistical level.

**Review:** before the next public release.
**Kill criterion:** if the certification label is not implied by the declared
rule and tolerance, the gate is invalid and must be withdrawn.

---

### D-15 — Calibrate the risk scale on a temporal holdout

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Test the raw normal timing-risk interval against realised daily-VWAP
shortfalls. Report raw normal, recalibrated normal, and split-conformal coverage.
Use the empirical 95% CVaR multiplier as the decision risk price; report the
normal multiplier as a comparator.

**Reason:** the schedule decision uses the risk term. If the risk price is
assumed normal and the data are fat-tailed, the decision inherits a false
precision. On the licensed panel the raw normal interval covers 84.8% at 90%,
and the empirical CVaR multiplier is 2.40 vs 2.06.

**Assumption:** the daily execution-price proxy is informative about the risk
scale. It is not informative about the mean impact.

**Review:** before the next public release.
**Kill criterion:** if the undercoverage does not survive a second proxy or a
second split, demote the claim to a proxy-specific diagnostic.

---

### D-16 — Bridge to actual RobustFolio weights; do not re-run its gate

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Consume RobustFolio's B1/B3/M2 weight paths through a documented
wide-CSV interface. Report net Sharpe, cost drag, certification, and the ranking
under several execution rules. Do not claim to replicate RobustFolio's
eight-gate conjunction.

**Reason:** a technical bridge is the difference between a portfolio narrative
and a portfolio. The bridge shows that the ranking is stable while the cost level
is off by about 2×, which is the distinction the specialization is meant to make.

**Assumption:** the weight path is the portfolio decision; the bridge audits the
implementation, not the construction.

**Review:** before the next public release.
**Kill criterion:** if the bridge's weights are not the actual portfolio paths,
relabel it a synthetic interface test.

---

### D-17 — Emit a portable decision record

**Date:** 2026-11-29
**Status:** accepted and implemented.

**Decision:** Define a small decision-record schema (project, decision id, as-of,
action set, chosen action, rule, loss units, ambiguity set, gate, tolerance,
status, worst-case regret, evidence tier, falsifier, manifest hash). Emit it from
`execution-lab decide` and the demo.

**Reason:** a reviewer should not need three output formats to audit three
projects. The schema is a contract, not a shared dependency.

**Review:** after RobustFolio and Epistemic DRO adopt or reject the schema.
**Kill criterion:** if the schema cannot represent their gates without
distortion, keep it local and do not force the portfolio link.

---

### D-18 — No learned slippage model, no UI, no live path

**Date:** 2026-11-29
**Status:** accepted.

**Decision:** Do not add a gradient-boosted or deep slippage model. Do not add a
UI. Do not add a broker connection.

**Reason:** daily OHLCV cannot identify fills. A learned model would add a second
layer of unidentifiable flexibility and would not change the decision problem.
The ML connection is the decision layer that consumes ML-generated weights, not
a decorative model.

**Review:** only if a legally usable execution dataset becomes available.
**Kill criterion:** if the project starts claiming live execution or alpha, stop.
