# TODO — Execution Lab

**Version:** 0.2.0 — decision-reliability edition
**Status:** built, tested, documented; external review and release pending.
**Current binding constraint:** external credibility and final freeze, not more
features.

> **Handoff rule:** do not add a UI, a broker, a learned slippage model, or a new
> data source. Finish the evidence and the release, then freeze. The portfolio
> already has enough surface area.

---

## 0. Current state (verified)

- [x] Public repo: https://github.com/kira-ml/execution-lab
- [x] v0.1.0 tag/release exists.
- [x] 119 tests collected; full suite green after the v0.2.0 changes.
- [x] `ruff check .` passes.
- [x] Synthetic demo runs and writes the decision, calibration, bridge, and
      decision-record artifacts.
- [x] Decision layer: credal set, loss matrix, point/minimax/minimax-regret/
      dominant rules, certification, tolerance/preference frontiers.
- [x] Risk calibration: real-data raw normal 90% coverage 84.8%; empirical CVaR
      multiplier 2.40 vs 2.06.
- [x] RobustFolio bridge: actual B1/B3/M2 weights; ranking stable; naive 10 bps
      understates B3/M2 cost drag by about 2.1–2.3×.
- [x] Portable decision record.
- [ ] External reviewer recorded.
- [ ] v0.2.0 tag/release.
- [ ] Second-snapshot bridge (desirable, not blocking).

---

## 1. P0 — finish the evidence and the release

### 1.1 Final verification

- [x] Run `python -m pytest` on the full suite. **119 tests pass.**
- [x] Run `python -m ruff check .`. **Passes.**
- [x] Run `execution-lab demo --out results/demo` and inspect the report.
- [x] Confirm the manifest hash, decision record, risk summary, and bridge tables.
- [x] Confirm no raw vendor data or weight CSV is in the release.
- [x] Confirm the README numbers match the report and the real-data docs.

**Acceptance:** a clean clone can run the synthetic demo; the local real-data
checks are reproducible from the archived snapshot with the documented scripts.

### 1.2 External review

**Owner-owned.** The release is complete; sending and recording the review is the
remaining human task.

- [ ] Send one request to an execution/microstructure/model-risk reviewer.
- [ ] Ask the specific questions:
  - Is the credal set defensible, or is it too wide/narrow?
  - Is minimax regret the right default rule for this decision?
  - Is the certification tolerance meaningful to a desk or risk committee?
  - Is the daily-VWAP proxy calibration credible?
  - Does the bridge's cost-level finding match practice?
- [ ] Record reviewer, scope, strongest objection, and action.
- [ ] If no response after two follow-ups, record the attempt and freeze with
      "external review requested; none recorded."

**Acceptance:** one external objection recorded, or a documented attempt.

### 1.3 Release v0.2.0

- [x] Freeze the working tree. **Project files frozen; unrelated untracked
      tooling (`.serena/`) and a pre-existing thumbnail are excluded.**
- [x] Tag `v0.2.0`.
- [x] Publish release notes with the decision, calibration, and bridge results,
      the evidence tiers, and the known limitations.
- [x] Add the new topics: `decision-reliability`, `ambiguity`, `certification`,
      `calibration`.
- [x] Verify the release page and source archive. **No binary assets are
      required; GitHub generates the source archive.**
- [x] Update `PROJECT_STATE.md` with the release HEAD.

---

## 2. P1 — strengthen the evidence (only if it changes a decision)

### 2.1 Second-snapshot bridge

- [ ] Export a second RobustFolio snapshot or period.
- [ ] Re-run the bridge.
- [ ] Report whether the ranking stability and the 2× cost-level error survive.

**Why:** the bridge is currently one snapshot. A second snapshot would turn the
ranking-stability claim from a sample statement into a robustness check. If it
fails, the claim is demoted.

### 2.2 Real-data proxy sensitivity

- [x] Finish the mid/typical/close calibration on the 18-ETF panel.
- [x] The undercoverage survives all three proxies; retain C5/C6.
- [x] Add the proxy table to `REAL_DATA_DECISION_CHECK.md`.

### 2.3 Shared decision-record adoption

- [ ] Ask RobustFolio and Epistemic DRO to emit the schema fields.
- [ ] Add one portfolio-page parser.
- [ ] Do not force the schema if it distorts their gates.

### 2.4 Quoted spreads

- [ ] If a legally usable quoted-spread series becomes available, replace the
      Corwin-Schultz proxy in the real-data calibration.
- [ ] Re-run the coverage and bridge tables.
- [ ] Do not tune the proxy to preserve a conclusion.

---

## 3. P2 — optional, only if it changes a decision

- [ ] A rolling-origin calibration in addition to the single split.
- [ ] A block-bootstrap confidence interval for the bridge ranking.
- [ ] A second risk-aversion grid for the bridge.
- [ ] Do not add a UI, broker, order router, RL, deep learning, or LLM.

---

## 4. Stop rules

- [x] No new features until the P0 release is done.
- [x] No new project until this repo is frozen.
- [x] No raw vendor data, weight CSVs, or derived position files in the repo.
- [x] No order-book realism claim without order-book data.
- [x] No live-trading or alpha claim.
- [x] The calibration undercoverage survives mid/typical/close; no proxy tuning.
- [ ] If the bridge ranking flips on a second snapshot, report that; do not
      choose the snapshot that preserves the story. **No second snapshot yet.**
- [x] If a task exceeds its estimate by 50%, stop and reassess.

---

## 5. Definition of done for v0.2.0

- [x] Decision layer implemented and tested.
- [x] Risk calibration implemented and tested.
- [x] Bridge to actual RobustFolio weights implemented and run.
- [x] Decision record emitted.
- [x] Tests, lint, demo green.
- [x] README and claims match the evidence.
- [x] Limitations and non-claims stated.
- [ ] External reviewer recorded or documented attempt. **Owner-owned.**
- [x] v0.2.0 tag/release.
- [x] Repo frozen.

---

## 6. Open questions

- Is minimax regret the right default for a desk, or would a CVaR-of-regret rule
  be more natural?
- What certification tolerance would a risk committee actually use?
- Does the cost-level error survive a second snapshot and a quoted-spread series?
- Is the daily-VWAP proxy informative enough for a risk-scale calibration, or
  does it need intraday data?
- Which project should own the shared decision-record schema long term?

---

## 7. Evidence standard

- **Verified:** command/test/repo evidence exists.
- **Assumed:** modelling choice or proxy.
- **Proposed:** next step not yet executed.

Do not blur these categories in the README, release notes, or reviewer response.

---

## 8. Historical note

The v0.1.0 TODO said the code was frozen and the only remaining item was external
review. v0.2.0 reopened the methodology because the v0.1.0 output was a cost
sensitivity, not a decision. The code freeze is reinstated only after the v0.2.0
release.
