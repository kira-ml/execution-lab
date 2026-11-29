# Execution Lab v0.3.0 — Decision Reliability Console

**Release date:** 2026-11-29 (external review pending)
**Tag:** `v0.3.0`
**Previous:** `v0.2.0` (decision layer, calibration, bridge)

---

## What this release adds

A functional, end-to-end product around the existing decision engine:

- **PostgreSQL is the system of record.** Datasets, weight histories, runs, the
  normalized loss matrix, and bridge records are stored in a relational schema
  with foreign keys, constraints, indexes, and SQL views.
- **A Streamlit console** covers data ingestion, order audits, portfolio audits,
  run history, and replay. Users do not need to run individual scripts.
- **Exact replay** reruns an order decision from its stored parameters and
  compares the run hash. A mismatch is surfaced, not hidden.
- **A project-local PostgreSQL option** uses the installed PostgreSQL binaries on
  a separate cluster, so the MVP is reproducible without the main server
  password.

---

## Product surface

| Workspace | What a user does |
|---|---|
| **Data** | Load the synthetic demo or upload a panel/weight history; validate and store it |
| **Order Decision** | Auto-fill a market state, choose the credal set and risk price, audit the schedule, save the run |
| **Portfolio Audit** | Price a target-weight history under fixed, point, minimax-regret, and certified rules |
| **Run History** | Inspect the persisted loss matrix and bridge records; replay a decision and verify its run hash |
| **Method** | Read the evidence tiers and limitations inside the app |

---

## PostgreSQL schema

| Table / view | Role |
|---|---|
| `datasets` / `prices` | Immutable content-hashed panels and daily OHLCV |
| `weight_histories` / `weights` | Immutable target-weight histories |
| `analysis_runs` | Parameters, summary, decision record, manifest hash, run hash, package version, parent run |
| `decision_scenarios` | Credal set per order run |
| `decision_losses` | Normalized schedule × scenario loss and regret |
| `implementation_rebalances` / `implementation_trades` | Bridge records per execution rule |
| `run_overview` / `run_regret` | SQL views used by the console and available for audit |

The schema is initialized idempotently by `Database.ensure_schema()` and
`scripts/init_db.py`.

---

## Reproducibility contract

Every run stores the dataset content hash, weight-history hash (when relevant),
parameters, package version, and a `run_hash` over the three. `parent_run_id`
records replays. A replay from the Run History page reruns the engine and checks
the hash; this is the operational test of the contract.

---

## Setup

```bash
pip install -e ".[app]"

# Option A: project-local PostgreSQL cluster (uses installed binaries)
python scripts/setup_local_postgres.py
python scripts/init_db.py
streamlit run app.py

# Option B: existing PostgreSQL server
# export EXECUTION_LAB_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/execution_lab
# python scripts/init_db.py
```

The app shows the setup commands if PostgreSQL is unreachable; it does not
silently fall back to memory.

---

## Verification

- 126 tests pass, including:
  - dataset round-trip and idempotence;
  - name-conflict rejection;
  - order-run persistence and normalized losses;
  - portfolio bridge records;
  - exact replay equality;
  - Streamlit navigation smoke test.
- `ruff check .` passes.
- CI runs a PostgreSQL 18 service on Python 3.10–3.12.
- The Streamlit server boots at `http://localhost:8501` and returns HTTP 200.

---

## Limitations

- Single-user local MVP; no authentication or multi-tenancy. Do not expose it
  publicly as-is.
- No live trading, routing, or fill data.
- The credal set is a judgment, not a confidence set.
- The risk calibration is a daily execution-price proxy test, not a fill study.
- The bridge is one licensed snapshot; it is not a re-run of RobustFolio's full
  eight-gate conjunction.
