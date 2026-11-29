# TODO — Execution Lab

**Version:** 0.3.0 — decision-reliability product edition
**Status:** PostgreSQL + Streamlit MVP built and tested; release and external
review pending.
**Current binding constraint:** external credibility and a clean v0.3.0 release,
not more features.

> **Handoff rule:** do not add another interface, a broker, a learned slippage
> model, a new data source, or a production auth system for this MVP. Finish the
> release and the external review, then freeze.

---

## 0. Current state (verified)

- [x] Public repo: https://github.com/kira-ml/execution-lab
- [x] v0.1.0 and v0.2.0 tags/releases exist.
- [x] **126 tests** collected; full suite green with PostgreSQL integration.
- [x] `ruff check .` passes.
- [x] Synthetic demo writes the decision, calibration, bridge, and decision-record
      artifacts.
- [x] Decision layer: credal set, loss matrix, point/minimax/minimax-regret/
      dominant rules, certification, tolerance/preference frontiers.
- [x] Risk calibration: real-data raw normal 90% coverage 84.8%; empirical CVaR
      multiplier 2.40 vs 2.06.
- [x] RobustFolio bridge: actual B1/B3/M2 weights; ranking stable; naive 10 bps
      understates B3/M2 cost drag by about 2.1–2.3×.
- [x] Portable decision record.
- [x] PostgreSQL schema: datasets, prices, weights, runs, normalized losses,
      bridge records, views.
- [x] Streamlit console: Data, Order Decision, Portfolio Audit, Run History,
      Method.
- [x] Exact replay from stored parameters; run-hash equality is checked.
- [x] Server smoke test: `streamlit run app.py` boots and returns HTTP 200.
- [ ] External reviewer recorded. **Owner-owned.**
- [x] v0.3.0 tag/release.

---

## 1. P0 — v0.3.0 release

### 1.1 Final verification

- [x] Run `python -m pytest` with `EXECUTION_LAB_TEST_DATABASE_URL`.
- [x] Run `python -m ruff check .`.
- [x] Boot `streamlit run app.py` and verify HTTP 200.
- [x] Verify dataset round-trip content hash.
- [x] Verify order and portfolio runs persist.
- [x] Verify replay matches the run hash.
- [ ] Confirm no `.pgdata/`, `.env`, or secrets are tracked.
- [ ] Confirm the README screenshot and quickstart match the app.

### 1.2 Release

- [x] Freeze the working tree. **Project files frozen; `.pgdata/`, `.env`, and
      unrelated untracked tooling excluded.**
- [x] Tag `v0.3.0`.
- [x] Publish `RELEASE_NOTES_v0.3.0.md`.
- [x] Add topics: `streamlit`, `postgresql`, `decision-console`.
- [x] Update `PROJECT_STATE.md` with the release HEAD and CI status.
- [x] Verify the release page and source archive.

### 1.3 External review

**Owner-owned.** The release can ship before the review; the reviewer is the
remaining human task.

- [ ] Send one request to an execution/microstructure/model-risk reviewer.
- [ ] Ask: is the credal set defensible; is minimax regret the right default; is
      the certification tolerance meaningful; is the daily-VWAP proxy credible;
      does the cost-level finding match practice?
- [ ] Record reviewer, scope, strongest objection, and action.

---

## 2. P1 — post-release robustness

- [ ] Second-snapshot bridge: export another RobustFolio snapshot/period and
      re-run; report whether ranking stability and the 2× cost-level error survive.
- [ ] PostgreSQL migrations instead of idempotent schema recreation before any
      multi-user deployment.
- [ ] Authentication, TLS, and per-user workspaces only if the app is published.
- [ ] Quoted-spread series, if legally available, to replace the Corwin-Schultz
      proxy in the real-data calibration.
- [ ] Shared decision-record adoption by RobustFolio and Epistemic DRO.

---

## 3. P2 — optional

- [ ] Rolling-origin calibration in addition to the single split.
- [ ] Block-bootstrap interval for the bridge ranking.
- [ ] A second risk-aversion grid for the bridge.
- [ ] Do not add a broker, router, RL, deep learning, or LLM for its own sake.

---

## 4. Stop rules

- [x] No new features until the v0.3.0 release is done.
- [x] No raw vendor data, weight CSVs, `.pgdata/`, or secrets in the repo.
- [x] No live-trading or alpha claim.
- [x] No order-book realism claim without order-book data.
- [ ] If the bridge ranking flips on a second snapshot, report it; do not choose
      the snapshot that preserves the story.
- [ ] If a task exceeds its estimate by 50%, stop and reassess.

---

## 5. Definition of done for v0.3.0

- [x] PostgreSQL system of record.
- [x] Streamlit console with five workspaces.
- [x] Exact replay.
- [x] 126 tests, lint, CI PostgreSQL service.
- [x] README, product guide, release notes.
- [ ] External reviewer recorded or documented attempt. **Owner-owned.**
- [x] v0.3.0 tag/release.
- [x] Repo frozen.

---

## 6. Historical note

v0.2.0 was the research decision layer; it is preserved in the tag and in
`docs/RESULTS.md`. v0.3.0 is the product MVP: the same engine, a PostgreSQL system
of record, and a usable console. The v0.2.0 research claims and limitations remain
unchanged.
