# Portfolio Link — One Decision Chain, Three Projects

**Status:** active.
**Role:** the technical and conceptual map that connects RobustFolio,
**Execution Lab**, and Epistemic DRO. It is not a merger. Each project keeps its
own object, gate, and evidence tier; the link is the shared decision protocol and
one explicit data interface.

---

## 1. The chain

A portfolio decision is not one decision. It is a chain:

```
portfolio construction        uncertainty layer           implementation
(RobustFolio)          ->     (Epistemic DRO)       ->    (Execution Lab)
"is A better than B?"         "does uncertainty         "which schedule, and
                               change the decision?"     does the verdict
                                                         survive costs?"
```

Each link can fail independently:

- the portfolio comparison can be decided by the comparator or by noise;
- the uncertainty layer can be mis-specified, inactive, or irrelevant at the
  decision boundary;
- the implementation decision can be point-optimal, uncalibrated, or fragile to
  its own inputs.

A portfolio decision is **decision-reliable** only if all three links are
audited. No single project can certify the chain.

---

## 2. Division of labor

| Project | Primary question | Ambiguity object | Gate | Output | Evidence tier |
|---|---|---|---|---|---|
| **RobustFolio** | Is construction A materially better than B? | Comparator, universe, cost level, cap | Eight-gate conjunction; power audit | Net Sharpe, verdict, claims | Exploratory / pre-specified with disclosed governance gaps |
| **Epistemic DRO** | Does the uncertainty layer change the portfolio decision? | Mean forecast (box/ellipsoid) | Information gate; holdout | Decision divergence, gate pass, coverage | v1 negative; v2/v3 withdrawn |
| **Execution Lab** | Which schedule, and does the portfolio verdict survive implementation? | Cost-model parameters, risk law, state estimate | Certification at a regret tolerance | Schedule certificate, calibrated risk, implementation margin | Demonstration / local validation / bridge |

### What RobustFolio supplies

- The portfolio construction and its evaluation protocol.
- Actual target-weight histories (`BacktestResult.weights`).
- The comparator, materiality, and power discipline.
- The rule that a verdict is conditional on a declared gate, not a universal law.

### What Epistemic DRO supplies

- The discipline of declaring an ambiguity set before seeing the result.
- Conformal coverage, gate operating characteristics, and a block-aware null.
- The lesson that an uncertainty object must match the decision object: a return
  dispersion is not a standard error of the mean, and a mean ambiguity set does
  not make a distributionally robust portfolio.

### What Execution Lab supplies

- The implementation decision: a finite schedule menu, a loss, a credal set, a
  decision rule, and a certification gate.
- A risk model calibrated against realised shortfalls, not assumed normal.
- The bridge from target weights to net-of-cost paths and an implementation
  margin.
- A portable decision record that the other projects can emit.

### What it does not supply

- It does not re-run RobustFolio's eight-gate conjunction.
- It does not certify a portfolio construction, an alpha, or a live execution.
- It does not claim distributional robustness over returns.
- It does not replace Epistemic DRO's holdout or gate-power work.

---

## 3. The technical interface

### 3.1 RobustFolio → Execution Lab

RobustFolio's `BacktestResult.weights` is a monthly `date × ticker` target-weight
frame. Execution Lab's `load_weight_history` accepts that shape (or a long
`date,ticker,weight` file) and `audit_weight_history` builds the trade list.

```python
from execution_lab.bridge import load_weight_history, audit_weight_history

weights = load_weight_history("robustfolio_M2_weights.csv")
audit = audit_weight_history(
    panel,
    weights,
    initial_value=250e6,
    rules=("fixed_10bps", "point", "minimax_regret", "certified"),
    ambiguity=BASE_AMBIGUITY,
)
```

Conventions:

- The weight date is the decision date; execution is the **next** trading day's
  close. The bridge cannot use the execution close to form the weight.
- ADV, volatility, and spread are measured through the previous trading day.
- Costs are charged after the target shares are sized, so the trade list is
  identical across execution rules. The approximation is that the cost does not
  feed back into the next rebalance's size.
- A weight of `-1e-15` from a long-only optimizer is treated as numerical zero;
  a real short position is rejected.
- `risk_multiplier` may be a float or a `pandas.Series`. A Series is looked up by
  date; each rebalance uses the most recent multiplier at or before its execution
  date, so an expanding calibration is point-in-time.

### 3.2 Execution Lab → the portfolio page

`audit.summaries` gives net Sharpe, cost drag, turnover, and certification by
rule. `audit.records` gives the same by rebalance. `decision_record.json` gives
the portable record:

```json
{
  "project": "execution-lab",
  "decision_id": "demo-VNQ",
  "as_of": "2024-12-30",
  "action_set": ["immediate", "twap_1d", "..."],
  "chosen_action": "vwap_5d",
  "decision_rule": "minimax_regret",
  "loss_units": "bps_of_notional",
  "ambiguity_set": "25_models",
  "gate": "worst_case_regret<=tolerance",
  "tolerance": 1.0,
  "status": "AMBIGUOUS",
  "worst_case_regret": 8.07,
  "evidence_tier": "demonstration",
  "falsifier": "...",
  "manifest_hash": "2d232864f1f92561"
}
```

The schema is deliberately small. RobustFolio can emit the same fields from its
gate result; Epistemic DRO can emit them from its information gate. A reviewer can
then compare decisions across projects without learning three output formats.
The schema is a contract, not a shared dependency: no project needs to import
another's code to emit it.

### 3.3 Epistemic DRO → Execution Lab

There is no data interface. The link is methodological:

- **Ambiguity set.** Epistemic DRO's box is over the mean return; Execution Lab's
  is over execution-model parameters. The objects are different, and the projects
  say so.
- **Gate operating characteristics.** Epistemic DRO measures the false-pass and
  power of its information gate. Execution Lab measures the certification rate
  and worst-case regret of its schedule gate.
- **Calibration.** Epistemic DRO's conformal work is about forecast coverage.
  Execution Lab's conformal work is about shortfall coverage. The shared lesson
  is that coverage must be measured on data the calibration did not see.

Do not merge the two ambiguity sets. A mean ambiguity set does not make an
execution schedule robust, and an execution ambiguity set does not make a
portfolio mean robust.

---

## 4. What the bridge found

The bridge was run on the actual RobustFolio B1, B3, and M2 weight paths: 168
monthly rebalances, 18 ETFs, corrected eligibility lag, 2012-07 to 2026-07. The
audit uses an expanding-window 95% CVaR multiplier: at each rebalance, the
multiplier is computed only from shortfalls observable before that date. The raw
weight paths are derived from the licensed snapshot and are not redistributed;
only aggregate results are reported.

| Method | Rule | Net Sharpe | Annual cost drag |
|---|---|---:|---:|
| B1 | fixed 10 bps | 0.4213 | 4.03 bps |
| B1 | certified / minimax-regret | 0.4154 | 10.38 bps |
| B3 | fixed 10 bps | 0.6227 | 21.22 bps |
| B3 | certified / minimax-regret | 0.5961 | 49.01 bps |
| M2 | fixed 10 bps | 0.7235 | 21.52 bps |
| M2 | certified / minimax-regret | 0.7001 | 45.98 bps |

The finding is not "the execution rule changes the ranking." It does not:

```
B1 < B3 < M2 under every rule tested, including immediate and VWAP.
```

The finding is that **the cost level is the binding error**. The naive 10 bps
assumption understates the B3/M2 cost drag by about 2.1–2.3× and the B1 drag by about
2.6×. The schedule decision is largely certifiable (92–97% of child orders at a
1 bp tolerance), while the cost-level error moves net Sharpe by 0.023–0.027 for
B3/M2.

This is a conditional statement about this snapshot, this weight path, and this
panel. It is not a re-run of RobustFolio's gate. It does show that the
implementation layer can change the magnitude of a portfolio verdict without
changing its ordering — exactly the distinction the portfolio's specialization
is meant to make.

---

## 5. The joint decision statement

For a portfolio decision to be presented as reliable, the portfolio page should
be able to state:

1. **Evaluation:** the comparison passed its pre-declared gate, or the failure is
   reported. (RobustFolio)
2. **Uncertainty:** the uncertainty layer is decision-relevant, or the null is
   reported. (Epistemic DRO)
3. **Implementation:** the schedule decision is certified at a declared
   tolerance, and the portfolio ordering survives the implementation rule, or
   the margin is reported. (Execution Lab)

The three claims are a conjunction, not a hierarchy. A strong portfolio
comparison with an uncertified implementation is not a reliable decision. A
certified schedule on a portfolio that failed its evaluation is not a reliable
decision either.

The portfolio page should not say "reliable" unless all three links have an
artifact. It can say "evaluation passed; implementation margin X bps; uncertainty
layer null" — which is more useful than a single badge.

---

## 6. What would make the portfolio incoherent

- **Claiming Execution Lab validates alpha.** It does not. It audits the
  implementation decision conditional on a target book.
- **Calling the bridge a RobustFolio replication.** It uses the weights but not
  the full gate, universe, or comparator.
- **Using the DRO label for execution.** Execution Lab's ambiguity is over cost
  parameters, not the return distribution.
- **Duplicating the same gate in all three projects.** Each gate answers a
  different question; a shared schema, not a shared threshold.
- **Reporting the schedule decision without the cost level.** The bridge shows
  the cost level is the larger error. A schedule-only story would miss it.
- **Reporting the cost level without the schedule decision.** A cost number
  cannot say whether the schedule is identified.

---

## 7. Next technical step

The decision-record schema is implemented in
`src/execution_lab/decision_record.py` and emitted by `execution-lab decide` and
the demo. The next step is to have RobustFolio and Epistemic DRO emit the same
fields from their existing gate objects, so the portfolio page can read three
records with one parser. That is a packaging task, not a new research project.

The second step is to write the bridge's aggregate table back into the portfolio
page as the implementation-margin card. The bridge already produces the table;
the page does not yet consume it.

Neither step changes a research claim. Both make the portfolio easier to audit.
