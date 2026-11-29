# Execution Lab v0.2.0 — Decision Reliability Edition

**Release date:** 2026-11-29 (release candidate; external review pending)
**Tag:** `v0.2.0`
**Previous:** `v0.1.0` (cost decomposition and sensitivity)

---

## What this release changes

v0.1.0 answered "what does a 10 bps assumption hide?" v0.2.0 answers a decision
question:

> Given a target trade list and a pre-declared schedule menu, is the schedule
> choice justified over the defensible range of cost models — and does the
> portfolio verdict survive implementation?

The cost decomposition, schedule comparison, ranking, `k` break-even, and
capacity stress are retained. The new layer is the decision protocol.

---

## Added

### Decision under cost-model ambiguity

- A finite credal set over `k`, spread multiplier, and impact exponent
  (`core`, `base`, `stress`).
- A loss matrix over schedules × models.
- Point, minimax, minimax-regret, and dominant-set rules.
- A certification gate at a declared regret tolerance, with tolerance and
  preference frontiers.
- State-estimation fragility (±20% sigma, ADV, spread).
- Order-size reversal map.

### Calibrated execution risk

- Realised daily-VWAP shortfalls on a later window.
- Raw normal, recalibrated normal, and split-conformal intervals.
- Coverage, width, proxy, split, regime, and horizon-tail sensitivity.
- Empirical 95% CVaR multiplier that feeds back into the decision.

### Portfolio bridge

- A wide/long target-weight loader.
- Next-trading-day execution, point-in-time market state, trade-list
  construction.
- Fixed 10 bps, immediate, VWAP 5d, point, minimax-regret, and certified rules.
- Net-of-cost paths, implementation margin, certification share, regret.
- An expanding-window CVaR multiplier for the actual RobustFolio bridge.

### Portable decision record

- `decision_record.json` with project, decision id, as-of, action set, chosen
  action, rule, loss units, ambiguity set, gate, tolerance, status, worst-case
  regret, evidence tier, falsifier, and manifest hash.

### CLI

- `execution-lab decide`
- `execution-lab calibrate-risk`
- `execution-lab audit-weights`

### Evidence

- 119 tests; lint green.
- Synthetic demo with decision, calibration, bridge, figures, and manifest.
- Local real-data calibration on the licensed 18-ETF snapshot:
  raw normal 90% coverage 84.8% (mid), 83.4% (typical), 79.7% (close);
  empirical 95% CVaR multiplier 2.40–2.82 vs normal 2.06.
- Actual RobustFolio B1/B3/M2 bridge (168 rebalances):
  - ranking B1 < B3 < M2 stable across all execution rules;
  - naive 10 bps understates B3/M2 cost drag by about 2.1–2.3×;
  - certified share 92–97% at 1 bp; p95 worst-case regret 15–17 bps.

---

## Changed

- The schedule objective includes the risk multiplier `q`:
  `expected_cost + λ · q · timing_risk`.
- The bridge defaults to expected-cost accounting; `risk_adjusted` is a
  sensitivity.
- Version bumped to 0.2.0.
- README, method, limitations, framing, decisions, claims, and brief rewritten
  around the decision.

---

## Known limitations

- The credal set is a judgment, not a confidence set.
- The risk calibration is a daily execution-price proxy test, not a fill study.
- The bridge is one snapshot and one AUM; it is not a RobustFolio gate
  replication.
- No live-trading or alpha claim.
- External review is still pending.

---

## Upgrade notes

- `execution-lab demo` now writes additional tables and a `decision_record.json`.
- The v0.1.0 commands are unchanged.
- `run_backtest` and `apply_cost_model` are unchanged; the new decision layer is
  additive.
- The bridge requires a weight history, not a single target book; see
  `examples/weight_history.csv`.

---

## Verification

```bash
python -m pytest
python -m ruff check .
execution-lab demo --out results/demo
```

The synthetic demo is the public reproduction path. The real-data calibration
and bridge require the owner's licensed snapshot; see
`docs/REAL_DATA_DECISION_CHECK.md`.
