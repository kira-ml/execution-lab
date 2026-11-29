# Decision Reliability for Execution

**Status:** active — the framing document for v0.2.0.
**Role:** defines the object of study and the questions the lab must answer. It
does not replace the frozen equations in [`METHOD.md`](METHOD.md) or the
limitations in [`LIMITATIONS.md`](LIMITATIONS.md).

---

## 1. The object is the execution decision, not the cost number

A cost model produces a number. An execution decision is a map from a market
state and a trade list to an action: which schedule to use, and whether that
choice is justified. The two objects have different failure modes.

A cost number can be wrong because the impact coefficient is wrong. A decision
can be wrong even when the cost number is right, because the ranking of schedules
is close to a tie, because the risk price is wrong, because the market-state
estimate is noisy, or because the decision rule was selected after seeing the
answer. The lab studies the second object.

An execution decision is **reliable** when:

1. the action set is declared before the analysis;
2. the loss is declared and has the same units as the decision;
3. the ambiguity set is declared, finite, and inspectable;
4. the decision rule is declared and its worst-case behaviour is reported;
5. the certification gate has a pre-declared tolerance;
6. the claim has a falsifier;
7. the record is reproducible from a manifest and an audit table.

If any of these is missing, the output is a cost estimate with a decision-shaped
label. That is the failure this document is meant to prevent.

---

## 2. The five questions

Every execution study that claims decision reliability should answer these.

| # | Question | What counts as an answer | Where this repository answers it |
|---|---|---|---|
| 1 | **What is the action, and what would change it?** | A finite schedule menu, a loss, and a reversal map over the model set. | `ambiguity.py`; `decision_scenarios.csv`; `fig_decision_map.png` |
| 2 | **Is the cost model identified?** | A declared credal set, not a point estimate; the fraction of the set in which the point choice is optimal. | `BASE_AMBIGUITY`; `decision_audit.csv`; `sign_stability` |
| 3 | **Is the risk model calibrated?** | Out-of-sample coverage of the shortfall interval, and a calibrated tail multiplier. | `risk_calibration.py`; `risk_coverage.csv`; `risk_proxy_sensitivity.csv` |
| 4 | **Is the decision stable under its own inputs?** | The recommendation under perturbed sigma, ADV, and spread. | `decision_state_sensitivity.csv` |
| 5 | **Does the portfolio verdict survive implementation?** | A net-of-cost path under several execution rules, and the ranking / cost-drag table. | `bridge.py`; `implementation_audit.csv`; `docs/PORTFOLIO_LINK.md` |

A study that answers 1 and 5 but not 2–4 has built a cost calculator with a
portfolio wrapper. A study that answers 2–4 on a single synthetic panel has
demonstrated a method, not established an empirical law. The report says which
is which.

---

## 3. The execution-specific protocol

### 3.1 Action set

The menu is pre-declared:

```
immediate
twap_{1,3,5}d
vwap_{1,3,5}d
pov_{5,10,20}pct
```

The menu is not optimised over a continuous grid. A larger menu would make the
multiple-testing problem worse and the decision harder to audit. Duplicate
schedules are removed by signature; a POV rate that collapses to VWAP 1d is not
counted twice.

### 3.2 Loss

For schedule `a` and model `θ`:

```
L(a, θ) = expected_cost(a, θ) + λ · q · timing_risk(a, θ)
```

`λ` is a preference, not an estimate. `q` is the risk multiplier: `1` for a
standard-deviation penalty, `2.06` for a normal 95% CVaR, or the calibrated
empirical multiplier. The lab reports the frontier over `λ` because the
certification label can change with it.

This is a **mean-risk score**, not an expected utility. It is not claimed to be
a von Neumann–Morgenstern utility. The justification is decision-theoretic
transparency: the two terms are in the same units (bps of notional), the
preference is explicit, and the frontier shows what the preference buys.

### 3.3 Ambiguity set

The primary set is

```
k ∈ {0.1, 0.25, 0.5, 1.0, 2.0}
spread multiplier ∈ {0.5, 0.75, 1.0, 1.5, 2.0}
impact exponent = 0.5
```

with a narrower `core` set and a wider `stress` set that also admits a linear
impact exponent. The set is a **credal set**, not a confidence set: it has no
probability law and no coverage guarantee over models. The endpoints are
judgments, and they are reported as such.

The `k` range is only comparable within one exponent. A linear model at `k = 1`
is not the same economic object as a square-root model at `k = 1`; the stress set
is a collection of model families, not a continuous parameter space.

### 3.4 Decision rules

- **Point**: minimise `L(a, θ̂)` at the reference model.
- **Minimax**: minimise `max_θ L(a, θ)`.
- **Minimax regret**: minimise `max_θ [L(a, θ) − min_b L(b, θ)]`.
- **Dominant set**: schedules that are optimal in every model, up to a numerical
  tolerance.

The recommended schedule is the dominant schedule if one exists; otherwise it is
the minimax-regret schedule. The point rule is reported because it is the answer
most analyses would give; it is not the default recommendation.

Minimax regret is the default robust rule because it is invariant to additive
model shifts and because its units are the decision's units: the maximum bps by
which the chosen schedule underperforms the best schedule in hindsight, over the
declared set. Minimax loss is reported as a comparator, not as the recommendation.

### 3.5 Certification gate

The gate has two distinct labels:

- **dominance**: one schedule is optimal in every model;
- **regret certification**: the recommended schedule's worst-case regret is at
  most the declared tolerance `τ`.

A decision is `CERTIFIED` if either condition holds at the declared `τ`. It is
`AMBIGUOUS` otherwise. The tolerance is a decision parameter, not a statistical
significance level. A 1 bp tolerance is strict; a 10 bp tolerance is looser. The
report shows the label at the declared tolerance and the worst-case regret, so a
reader can apply a different tolerance without re-running the model.

The gate is **not** a test of "the schedule is best." It is a test of "the
schedule is robust enough over the declared set." A schedule can be certified
without being point-optimal, and point-optimal without being certified.

### 3.6 Risk calibration

The timing-risk model is tested on a later window using realised daily-VWAP
shortfalls. The raw normal interval, a recalibrated normal interval, and a
split-conformal interval are compared. The calibration produces:

- coverage at nominal 50/80/90/95%;
- interval width;
- the empirical 95% VaR and CVaR multipliers;
- coverage by predicted-volatility regime;
- coverage under mid, typical, and close execution-price proxies;
- coverage under different calibration/test splits.

The calibrated CVaR multiplier feeds back into the loss. This is the link between
"is the risk model calibrated?" and "which schedule?" Without it, the risk price
is an assumption that the decision inherits silently.

The calibration is for the **risk** component only. The mean shortfall contains
drift and impact; daily data cannot separate them. The expected-cost model
remains unidentified, and the lab says so.

### 3.7 State-estimation fragility

The ambiguity set covers the cost model, not the market-state estimate. The lab
perturbs sigma, ADV, and spread by ±20% and re-runs the audit. It reports:

- the share of perturbations in which the point-optimal schedule changes;
- the share in which the recommended schedule changes;
- the share that are certified;
- the worst-case regret across perturbations.

A recommendation that survives a 20% input error is more credible than one that
does not. A recommendation that survives but is never certified is still a
recommendation, not a certificate.

### 3.8 The bridge

The bridge consumes a target-weight history, builds the trade list, and prices it
under several execution rules:

- `fixed_10bps`: the naive backtest assumption;
- `immediate` and `vwap_5d`: fixed schedules;
- `point`: the reference-model schedule;
- `minimax_regret`: the robust schedule;
- `certified`: the recommended rule.

It reports net Sharpe, cost drag, turnover, certification share, and regret. The
question is not "which rule earns more?" The question is "does the portfolio
verdict survive the implementation decision, and how large is the implementation
margin?"

The bridge is a demonstration on the shared object, not a re-run of the portfolio
project's gate. Its output is conditional on the weight path, the panel, and the
execution rule.

---

## 4. Failure modes this framework is built to catch

These are not generic warnings. Each has a concrete instance in this repository.

1. **Point-optimal overconfidence.** At the reference model, VWAP 5d looks like
   the answer for a 10%-of-ADV VNQ order. At `k ≤ 0.25`, immediate is optimal.
   The point answer has an 8.07 bp worst-case regret over the base set. Reporting
   "the optimal schedule is VWAP 5d" without the reversal map would be a point
   estimate dressed as a decision.

2. **Cost-level versus schedule-choice confusion.** The RobustFolio bridge shows
   that the B1 < B3 < M2 ranking is stable across every execution rule, while the
   naive 10 bps assumption understates the B3/M2 cost drag by about 2.1–2.3×. The
   schedule decision is robust; the cost level is not. A project that reports
   only one of these has misidentified the binding uncertainty.

3. **Risk-measure inconsistency.** On the synthetic order, the standard-deviation
   penalty recommends VWAP 5d; the calibrated CVaR penalty recommends VWAP 3d.
   The point rule's worst-case regret rises from 8.07 to 34.82 bps. The risk
   price is not a detail.

4. **Proxy sensitivity.** The real-data raw normal interval covers 84.8% at a
   nominal 90% under the mid proxy, 83.4% under the typical proxy, and 79.7%
   under the close proxy. The undercoverage survives all three; the magnitude
   does not. On the synthetic panel it covers 90.6% under a mid-price proxy and
   77.9% under a close-price proxy. The lab reports all three because a single
   proxy can manufacture or hide a calibration failure.

5. **State-estimation fragility.** The recommended schedule is stable under
   ±20% perturbations of sigma, ADV, and spread in the demo, but no perturbation
   is certified at 1 bp. "Stable" and "certified" are different claims.

6. **Gate theatre.** A certification label at a 1 bp tolerance can fail even when
   the decision is economically obvious at 10 bps. The tolerance is a decision
   parameter; the lab reports the regret, not only the label, so the gate cannot
   be used as a standalone badge.

7. **Bridge overclaim.** The bridge consumes RobustFolio weights but does not
   re-run RobustFolio's eight-gate conjunction. It cannot certify the portfolio
   decision. It can only say whether the implementation layer changes the
   ordering and how large the cost-drag error is.

---

## 5. Evidence tiers

| Tier | What it means | What it supports |
|---|---|---|
| **Demonstration** | Synthetic panel, fixed seed, method illustration. | The method works; the numbers are not empirical. |
| **Local validation** | Licensed snapshot, aggregate results, fixed split. | A conditional empirical statement about this sample and proxy. |
| **Bridge** | Actual weight paths from another project, aggregate results. | A conditional statement about the implementation margin of those paths. |
| **Confirmatory** | Pre-registered rule, blind sample. | Not claimed. |

The synthetic demo is a demonstration. The real-data calibration and the
RobustFolio bridge are local validations. No result in this repository is
confirmatory. The report uses the tier labels, not just the numbers.

---

## 6. Relation to RobustFolio and Epistemic DRO

The three projects answer different questions about the same decision chain.

| Project | Decision object | Ambiguity | Gate | Characteristic failure |
|---|---|---|---|---|
| **RobustFolio** | Is construction A better than B? | Comparator, universe, cost level | Eight-gate conjunction; power audit | Comparator shopping; gate theatre |
| **Epistemic DRO** | Does the uncertainty layer change the portfolio decision? | Mean forecast (box/ellipsoid) | Information gate; holdout | Mis-specified uncertainty object; inactive penalty |
| **Execution Lab** | Which schedule, and does the portfolio verdict survive implementation? | Cost-model parameters; risk law; state estimate | Certification at a regret tolerance | Point-optimal overconfidence; cost-level error |

The shared primitives are:

- a pre-declared action set;
- a declared loss;
- a declared ambiguity set;
- a decision rule with known worst-case behaviour;
- a gate with an explicit tolerance;
- a falsifier;
- an audit record.

The projects do not duplicate each other's objects. RobustFolio evaluates
portfolio constructions. Epistemic DRO evaluates an uncertainty layer on the
mean. Execution Lab evaluates the implementation decision and the bridge from
portfolio weights to net performance. The bridge is the technical link: it
consumes RobustFolio's weight paths and reports the implementation margin. The
protocol is the conceptual link: all three ask whether the decision is identified,
calibrated, stress-tested, and auditable.

The connection to Epistemic DRO is deliberately limited. Execution Lab does not
claim a distributionally robust portfolio. Its ambiguity set is over execution
model parameters, not over the return distribution. The shared contribution is
the discipline of declaring an ambiguity set and measuring the gate, not the DRO
label.

---

## 7. What would falsify the project's claims

| Claim | Falsifier |
|---|---|
| The point-optimal schedule is not robust to the declared cost-model set. | A cost-model set in which one schedule dominates and the point rule is always optimal. |
| The naive 10 bps assumption understates cost drag on the bridge sample. | A bridge run in which the implementation-aware cost drag is at or below 10 bps for the same weight paths. |
| The raw normal risk interval undercovers on the real-data proxy. | Coverage at or above nominal on the later window under the same split and proxy. |
| The calibrated CVaR multiplier changes the decision. | A risk-aversion / multiplier range in which the recommendation and certification are unchanged. |
| The bridge ranking is stable across execution rules. | A rank change between `fixed_10bps` and `certified` on the same weight paths. |
| The state perturbation does not change the recommendation. | A ±20% perturbation that flips the recommended schedule. |

These are the checks a reviewer should run. The lab reports the tables, not only
the conclusions.

---

## 8. Review and kill criteria

- **Review date:** before the next public release.
- **Kill criterion (method):** if a reviewer can show that the certification
  label is not implied by the declared rule and tolerance, the gate is invalid
  and must be withdrawn.
- **Kill criterion (empirical):** if the real-data calibration cannot reproduce
  the undercoverage under a second proxy or a second split, the claim is
  proxy-specific and must be demoted to a diagnostic.
- **Kill criterion (bridge):** if the bridge's weight paths are not the actual
  portfolio paths, the bridge must be relabeled a synthetic interface test.
- **Kill criterion (scope):** if the lab starts claiming live execution or alpha,
  stop. It is a research artifact.
