# Project State — Execution Lab

**Version:** 0.3.0 — decision-reliability product edition
**Date:** 2026-11-29
**Status:** v0.2.0 released; v0.3.0 adds the PostgreSQL system of record and the
Streamlit decision console. External review is still pending.

---

## 1. What changed

v0.1.0 was a cost decomposition and sensitivity lab. It answered "what does a
10 bps assumption hide?" v0.2.0 asks whether the **execution decision** is
reliable:

- a finite credal set over `k`, spread, and impact exponent;
- point, minimax, minimax-regret, and dominant-set rules;
- a certification gate at a declared regret tolerance;
- state-estimation fragility;
- out-of-sample calibration of the timing-risk model;
- a calibrated CVaR multiplier that feeds back into the decision;
- a bridge that consumes actual RobustFolio weight paths;
- a portable decision record.

The original cost tables, schedule comparisons, ranking sensitivity, `k`
break-evens, and capacity stress are preserved.

### v0.3.0 product layer

- `db.py` and `sql/schema.sql`: PostgreSQL system of record for datasets,
  weight histories, runs, the normalized loss matrix, and bridge records.
- `service.py`: audit → decision record → run hash → persistence → replay.
- `app.py`: a Streamlit console for Data, Order Decision, Portfolio Audit, Run
  History, and Method.
- `scripts/setup_local_postgres.py` and `scripts/init_db.py`: reproducible local
  setup and demo seeding.
- A literal replay check: rerun from stored parameters and compare the run hash.

---

## 2. Verified

These are facts from commands that were actually run.

- `python -m pytest` passes **126 tests**.
- `execution-lab demo` completes and writes the v0.2.0 report, decision tables,
  risk-calibration tables, bridge tables, figures, decision record, and manifest.
- The checked-in synthetic panel is `data/demo/etf_daily.csv`, 1,825 rows × 6
  tickers, hash `2d232864f1f92561` when loaded through the pipeline.
- The demo report labels the data as synthetic and makes no live-trading claim.
- The cost decomposition sums to the parent cost; slice shares sum to the order.
- Point-in-time market state on a truncated panel equals the full-panel state.
- The analytic `k` decomposition matches a direct cost run.
- The loss table matches `simulate_order` at the reference model.
- Minimax regret is never worse than point regret over the same set; a dominant
  schedule is certified and all rules agree.
- The risk prediction at date `t` is unchanged when future prices are perturbed.
- Conformal coverage is near nominal on Gaussian data and tighter than a
  fat-tailed normal recalibration.
- The bridge executes strictly after the weight date; the net path is below the
  gross path.
- The decision record round-trips and rejects invalid actions/status/tiers.
- PostgreSQL schema initializes; a synthetic panel round-trips to the same content
  hash; order and portfolio runs persist with normalized losses/bridge records;
  replay reproduces the run hash exactly.
- `streamlit run app.py` boots and returns HTTP 200; AppTest navigation covers the
  Data, Order Decision, Portfolio Audit, Run History, and Method workspaces.
- `python -m ruff check .` passes with the conservative rule set.
- The local real-data calibration on the licensed 18-ETF snapshot:
  - raw normal 90% coverage **84.8%** (mid), **83.4%** (typical), **79.7%**
    (close); the undercoverage survives all three proxies;
  - 95% coverage **90.0%** (mid); standardised residual SD 1.25, skew −0.55,
    excess kurtosis 4.26;
  - empirical 95% CVaR multiplier **2.40–2.82** vs normal 2.06;
  - recalibrated normal 90% coverage 90.8%; conformal 89.1%.
- The local RobustFolio bridge on the actual B1/B3/M2 weight paths (168 monthly
  rebalances, 18 ETFs, corrected eligibility lag):
  - B1 cost drag: 4.03 bps (fixed 10 bps) vs 10.38 bps (recommended);
  - B3 cost drag: 21.22 bps vs 49.01 bps;
  - M2 cost drag: 21.52 bps vs 45.98 bps;
  - the B1 < B3 < M2 ranking is stable across all execution rules tested;
  - certified share 92–97% at a 1 bp tolerance; mean worst-case regret 3.8–6.8 bps;
  - p95 worst-case regret 15–17 bps.

---

## 3. Assumed

These are modelling choices, not measured facts.

- the `core`, `base`, and `stress` credal-set endpoints;
- square-root impact with the `base` set's `k` grid;
- a 0.5 bp commission;
- a U-shaped 8-bin intraday volume profile;
- zero-drift random-walk timing risk;
- risk aversion `λ = 0.05` for the baseline decision;
- the calibration split fraction (0.6) and the mid-price proxy;
- the bridge's post-sizing cost accounting;
- the synthetic panel's factor structure and dispersion.

The report shows sensitivity to the credal set, `λ`, the risk multiplier, the
proxy, the split, order size, and AUM because these are not identified by the
data.

---

## 4. Proposed / pending

- External reviewer with execution, microstructure, or model-risk experience.
  **Owner approved sending; no recipient specified yet.**
- A second RobustFolio snapshot or period for the bridge. The current bridge is
  one snapshot; a second would test whether the ranking stability is general.
- Adoption of the decision-record schema by RobustFolio and Epistemic DRO.
- A pre-registered confirmatory run. The current synthetic demo and local checks
  are demonstration/local-validation, not confirmatory.
- A quoted-spread series if legally available, to replace the Corwin-Schultz
  proxy in the real-data calibration.

---

## 5. Real-data evidence

The real-data scripts read the owner's licensed Yahoo Finance ETF snapshot from
the sibling `robustfolio` repository. Raw prices and derived weight CSVs are not
committed or redistributed. The aggregate artifacts live in `docs/real-data/`;
the narrative is in `docs/REAL_DATA_DECISION_CHECK.md`.

- **Risk calibration:** 18 ETFs, 2007–2026, 266,523 shortfall observations,
  4,944 dates. The raw normal interval undercovers; the empirical CVaR multiplier
  is larger; the conformal interval is tighter than the recalibrated normal.
- **RobustFolio bridge:** B1/B3/M2, 168 monthly rebalances, 250M AUM. The naive
  10 bps assumption understates cost drag by about 2.1–2.3× for B3/M2 and 2.6× for
  B1. The ranking is stable; the cost level is not.

The bridge is a demonstration on the shared object, not a re-run of RobustFolio's
eight-gate conjunction.

---

## 6. GitHub

- **Public repository:** https://github.com/kira-ml/execution-lab
- **Verified v0.1.0 content HEAD:** `85a9449`
- **v0.1.0 tag:** `v0.1.0`
- **v0.1.0 release:** https://github.com/kira-ml/execution-lab/releases/tag/v0.1.0
- **Verified v0.2.0 content HEAD:** `43dbe08` — `feat: decision-reliability edition (v0.2.0)`
- **v0.2.0 tag:** `v0.2.0`
- **v0.2.0 release:** https://github.com/kira-ml/execution-lab/releases/tag/v0.2.0
- **Verified v0.3.0 product HEAD:** `eaccae0` — `fix: keep parent order size consistent with edited ADV`
- **v0.3.0 tag:** `v0.3.0`
- **v0.3.0 release:** https://github.com/kira-ml/execution-lab/releases/tag/v0.3.0
- **CI at `eaccae0`:** green on Python 3.10, 3.11, and 3.12 with a PostgreSQL 18
  service; lint passed; the 3.12 job ran the demo.
- **Repository description:** implementation decision reliability for portfolio
  execution: ambiguity-robust schedules, calibrated risk, a PostgreSQL system of
  record, and a Streamlit decision console.
- **Topics:** `execution`, `market-impact`, `transaction-costs`,
  `decision-reliability`, `ambiguity`, `certification`, `calibration`,
  `portfolio-construction`, `quantitative-finance`, `reproducibility`,
  `postgresql`, `streamlit`, `decision-console`.

The README, docs, and figures render on GitHub. The repository contains only the
synthetic demo data; the licensed real-data snapshot is not included.

---

## 7. Definition of done for v0.3.0

- [x] Core decision documented.
- [x] Credal set and decision rules implemented and tested.
- [x] Certification gate implemented and tested.
- [x] Risk calibration implemented and tested.
- [x] Bridge to actual RobustFolio weights implemented and run.
- [x] Decision record emitted.
- [x] PostgreSQL schema and repository.
- [x] Streamlit console: Data, Order Decision, Portfolio Audit, Run History, Method.
- [x] Exact replay from stored parameters.
- [x] Product tests and CI PostgreSQL service.
- [x] Tests pass; lint passes.
- [x] One-command demo works from synthetic data.
- [x] Limitations, claims, and data-licensing constraints stated.
- [ ] One external reviewer recorded, or a documented attempt. **Owner-owned.**
- [ ] v0.3.0 release and tag.
- [ ] Second-snapshot bridge (strongly desirable, not blocking).
- [ ] Frozen; no endless polishing.
