# Changelog

## 0.3.0 — 2026-11-29

Product MVP: PostgreSQL system of record and Streamlit decision console.

### Added

- `db.py`: explicit PostgreSQL repository with schema initialization, dataset and
  weight-history ingestion, immutable content hashes, normalized decision-loss
  tables, run history, and bridge records.
- `sql/schema.sql`: tables, foreign keys, check constraints, indexes, and
  `run_overview` / `run_regret` views.
- `service.py`: order and portfolio audit orchestration, decision-record
  construction, run hashing, persistence, and exact replay.
- `app.py`: Streamlit console with Data, Order Decision, Portfolio Audit, Run
  History, and Method workspaces.
- `scripts/setup_local_postgres.py`: project-local PostgreSQL cluster from the
  installed binaries.
- `scripts/init_db.py`: schema and demo seeding.
- PostgreSQL and Streamlit integration tests; 126 tests total.
- `docs/PRODUCT.md`: product architecture, schema, workflows, setup, and
  reproducibility contract.
- CI PostgreSQL 18 service; app extras installed.

### Changed

- Version bumped to 0.3.0.
- The README now leads with the console screenshot and a product quickstart.
- The app uses the calibrated risk price explicitly; it does not silently fall
  back to memory when PostgreSQL is unavailable.

### Known limitations

- Single-user local MVP; no authentication or multi-tenancy.
- No live trading or fill data.
- The credal set remains a judgment, not a confidence set.
- The bridge remains one licensed snapshot, not a portfolio-gate replication.

---

## 0.2.0 — 2026-11-29

Decision-reliability edition. The cost decomposition is retained; the primary
object is now the execution decision.

### Added

- `ambiguity.py`: finite credal sets over `k`, spread multiplier, and impact
  exponent; loss matrix; point, minimax, minimax-regret, and dominant-set rules;
  certification at a declared regret tolerance; tolerance and preference
  frontiers.
- `risk_calibration.py`: realised daily-VWAP shortfalls; chronological split;
  raw normal, recalibrated normal, and split-conformal coverage; proxy, split,
  regime, and horizon-tail sensitivity; empirical CVaR multiplier.
- `bridge.py`: target-weight CSV loader; next-trading-day execution; trade-list
  construction; fixed, immediate, VWAP, point, minimax-regret, and certified
  execution rules; net-of-cost paths; implementation margin.
- `decision_record.py`: portable decision-record schema shared with the portfolio
  projects.
- CLI: `decide`, `calibrate-risk`, `audit-weights`.
- Demo sections: decision under ambiguity, risk calibration, implementation
  bridge, order-size map, state-estimation fragility, preference/tolerance
  frontiers, decision record.
- Tests: decision rules, certification, state sensitivity, conformal coverage,
  bridge accounting and lag, decision-record round-trip, CLI. 119 tests.
- Docs: `DECISION_RELIABILITY.md`, `PORTFOLIO_LINK.md`, `CLAIMS.md`; updated
  method, limitations, framing, decisions, README, and brief.
- Local real-data evidence: 18-ETF risk calibration and actual RobustFolio
  B1/B3/M2 weight audit, aggregate-only.

### Results

- Synthetic 10%-ADV VNQ order: point-optimal vwap_5d, minimax-regret vwap_5d,
  ambiguous at 1 bp, worst-case regret 8.07 bps.
- Calibrated CVaR changes the recommendation to vwap_3d; point worst-case regret
  rises from 8.07 to 34.82 bps.
- Real-data raw normal interval covers 84.8% at nominal 90%; empirical CVaR
  multiplier 2.40 vs 2.06.
- RobustFolio bridge: the B1 < B3 < M2 ranking is stable across execution rules;
  the naive 10 bps assumption understates B3/M2 cost drag by about 2.1–2.3×.

### Changed

- README and paper reframed around decision reliability.
- The schedule objective now includes the risk multiplier `q`.
- The bridge defaults to expected-cost accounting; `risk_adjusted` is a
  sensitivity.
- The real-data bridge uses an expanding-window CVaR multiplier known at each
  rebalance; the synthetic bridge uses one scalar for exposition.
- Version bumped to 0.2.0.

### Known limitations

- The credal set is a judgment, not a confidence set.
- The risk calibration is a daily-proxy test, not a fill study.
- The bridge is a demonstration on one snapshot, not a RobustFolio replication.
- External review is still pending.

---

## 0.1.0 — 2026-11-08

Initial build.

### Added

- `execution_lab` package with:
  - long-format panel validation, synthetic ETF generator, and point-in-time
    market state;
  - Corwin-Schultz high-low spread proxy;
  - half-spread, commission, and square-root impact cost primitives;
  - immediate, TWAP, VWAP, and POV schedules;
  - cost decomposition, timing risk, 95% cost, and CVaR;
  - target-weight portfolio backtest and cost-model integration;
  - strategy ranking across cost models, `k`, and AUM;
  - break-even `k`, analytic `k` decomposition, and calibration module;
  - Markdown/CSV/PNG reporting.
- `execution-lab` CLI: `demo`, `simulate`, `sensitivity`, `rank`, `calibrate`.
- Checked-in synthetic demo panel (seed `20261108`, 6 tickers, 2018–2024).
- 76 tests covering data validation, point-in-time state, cost accounting,
  schedule constraints, impact monotonicity, portfolio accounting, cost-model
  equivalence, calibration, CLI, and an end-to-end demo.
- GitHub Actions CI for Python 3.10–3.12.
- Method, limitations, data-license, decision, and results documentation.
- One-page brief.
- Local real-data check on the owner's licensed 12-ETF snapshot, aggregate-only:
  `docs/REAL_DATA_CHECK.md` and `docs/real-data/`.
- Spread-proxy sensitivity (0.5x–2x Corwin-Schultz): the rank flip is not robust;
  it disappears at 0.5x and is a tie at 0.75x. `docs/SPREAD_SENSITIVITY.md`.

### Known limitations

- Daily data cannot identify `k`; the model reports a range and a break-even.
- No order-book data, no intraday path, no live execution.
- The public demo is synthetic and is not an empirical claim.
- External review is pending.

### Decisions

- Owner override of the activation gate; recorded in `PROJECT_STATE.md` and
  `docs/DECISIONS.md`.
- Synthetic public demo to avoid vendor-data redistribution.
- No ML slippage model: there is no out-of-sample execution data to justify one.
