# Execution Lab — Decision Reliability Console

**Status:** v0.3.0 product MVP. PostgreSQL + Streamlit. Research artifact, no live
trading.

This document is the product and operations guide. The research method is in
[`METHOD.md`](METHOD.md); the decision protocol is in
[`DECISION_RELIABILITY.md`](DECISION_RELIABILITY.md); the claims are in
[`CLAIMS.md`](CLAIMS.md).

---

## 1. What the product is

![Execution Lab decision console](figures/console_overview.png)

A usable console for the execution decision:

1. **Ingest** a daily OHLCV panel or a target-weight history into PostgreSQL.
2. **Audit** one order under a declared credal set and certification tolerance.
3. **Audit** a portfolio weight history under several execution rules.
4. **Review** the persisted run, decision record, loss matrix, and bridge records.
5. **Replay** an order decision from its stored parameters and verify the run hash.

The console does not replace the research notebooks or the CLI. It is the
product layer over the same engine: the web app calls the service layer, the
service calls the existing `audit_order` / `audit_weight_history` functions, and
PostgreSQL is the system of record.

---

## 2. Why PostgreSQL is in the architecture

The product needs more than a chart. It needs:

- **Immutable inputs.** Datasets and weight histories are content-hashed
  snapshots. Re-uploading the same content is idempotent; a name collision with
  different content is rejected.
- **A normalized decision record.** The loss matrix is stored as
  `(run, scenario, schedule)` rows, not as a screenshot or a blob. It can be
  queried, compared, and audited.
- **A run history.** Every run stores its parameters, summary, decision record,
  dataset hash, package version, run hash, and optional parent run.
- **Reproducibility.** A replay reads the stored parameters and dataset, reruns
  the engine, and compares the run hash. Exact replay is a SQL-backed check, not
  a claim.
- **A bridge audit.** Rebalance and child-order records are persisted per
  execution rule, so the implementation margin is inspectable.

---

## 3. Architecture

```mermaid
flowchart LR
    U[Analyst] --> S[Streamlit console]
    S --> V[Service layer]
    V --> E[Execution Lab engine]
    V --> P[(PostgreSQL)]
    P --> V
    E --> V
```

| Layer | Responsibility |
|---|---|
| `app.py` | Streamlit pages, navigation, input validation, presentation |
| `src/execution_lab/service.py` | Orchestrates the audit, builds the decision record, computes the run hash, persists the run |
| `src/execution_lab/ambiguity.py` / `risk_calibration.py` / `bridge.py` | The existing decision engine |
| `src/execution_lab/db.py` | Explicit SQL repository and transactions |
| `src/execution_lab/sql/schema.sql` | PostgreSQL schema, constraints, indexes, views |

---

## 4. Data model

| Table / view | Role |
|---|---|
| `datasets` | Immutable panel metadata: name, source, content hash, dates, tickers |
| `prices` | Daily OHLCV and optional spread, keyed by dataset/date/ticker |
| `weight_histories` | Immutable target-weight metadata and content hash |
| `weights` | Target weights keyed by history/date/ticker |
| `analysis_runs` | Run type, dataset, weight history, parent, parameters, summary, decision record, hashes, version |
| `decision_scenarios` | The credal set used by an order run |
| `decision_losses` | Normalized schedule × scenario expected cost, timing risk, loss, regret, optimal flag |
| `implementation_rebalances` | Per-rebalance bridge records per execution rule |
| `implementation_trades` | Per-child-order bridge records per rule |
| `run_overview` (view) | Run history with dataset name, recommendation, certification, regret, Sharpe, cost drag |
| `run_regret` (view) | Worst-case and mean regret by run/schedule |

The schema uses foreign keys, check constraints, indexes on the run-history and
loss queries, and JSONB only for genuinely flexible audit payloads (parameters,
summary, decision record).

### Example queries

```sql
-- The run history the console shows.
SELECT run_id, run_type, dataset_name, recommended, certification,
       worst_case_regret_bps, sharpe, cost_drag_bps
FROM run_overview
ORDER BY created_at DESC
LIMIT 20;

-- Worst-case regret by schedule for one order run.
SELECT schedule, worst_case_regret_bps, mean_regret_bps
FROM run_regret
WHERE run_id = 1
ORDER BY worst_case_regret_bps;

-- Compare the loss of two schedules in one scenario.
SELECT schedule, expected_cost_bps, timing_risk_bps, loss_bps, regret_bps
FROM decision_losses
WHERE run_id = 1 AND scenario_id = 12
ORDER BY loss_bps;
```

---

## 5. Workflows

### 5.1 Ingest a panel

1. Open **Data**.
2. Use **Load synthetic demo panel**, or upload a long-format CSV:
   `date,ticker,open,high,low,close,volume[,spread_bps]`.
3. The app validates the panel, computes its content hash, and stores it in
   PostgreSQL.
4. Re-uploading the same name and content returns the existing dataset; changing
   the content under the same name is rejected.

### 5.2 Audit an order

1. Open **Order Decision**.
2. Choose a dataset, ticker, and as-of date. Market state is auto-filled and
   editable.
3. Choose the ambiguity set (`core`/`base`/`stress`), risk price, risk aversion,
   and certification tolerance.
4. Run the audit. The page reports the point, minimax, and minimax-regret
   schedules; the certification status; the worst-case regret; the reversal map;
   and the decision record.
5. The run is stored in PostgreSQL, including every scenario and loss.

### 5.3 Calibrate the risk price

On **Order Decision**, choose **Calibrated empirical (q)** and run
**Calibrate risk price now**. The app computes realised daily-VWAP shortfalls on
the dataset, compares raw normal, recalibrated normal, and split-conformal
coverage, and fills `q` with the empirical 95% CVaR multiplier. This is an
explicit action because calibration can take tens of seconds.

### 5.4 Audit a portfolio

1. Open **Portfolio Audit**.
2. Choose a panel and a target-weight history.
3. Choose AUM, execution rules, ambiguity set, risk price, and tolerance.
4. Run the bridge. The page reports net Sharpe, cost drag, certified share, the
   rule comparison, and the latest rebalance records.
5. The rebalances and child orders are stored per rule.

### 5.5 Review and replay

1. Open **Run History**.
2. Filter by run type and inspect a run.
3. For an order run, inspect the decision record and loss matrix, then click
   **Replay this decision**.
4. The replay reruns the engine from the stored parameters and dataset. If the
   run hash matches, the app says so. A mismatch is surfaced, not hidden.

---

## 6. Reproducibility contract

Every run stores:

- `dataset_id` and the dataset `content_hash`;
- `weight_history_id` and weight `content_hash`, when applicable;
- `parameters` (including the ambiguity set, risk price, risk aversion, tolerance,
  and schedule menu);
- `summary` and `decision_record`;
- `package_version`;
- `run_hash`, a SHA-256 of the dataset hash, weight hash, parameters, and package
  version;
- `parent_run_id` when the run is a replay.

The dataset and weight history are immutable and content-hashed. The replay
button is the operational test of the contract.

---

## 7. Setup

### Option A — the existing PostgreSQL server

Set a SQLAlchemy URL in the environment (or `.env`):

```bash
EXECUTION_LAB_DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@127.0.0.1:5433/execution_lab
```

Create the database once:

```bash
createdb -h 127.0.0.1 -p 5433 -U postgres execution_lab
python scripts/init_db.py
```

### Option B — a project-local cluster

This uses the installed PostgreSQL binaries and creates a trust-authenticated
cluster inside `.pgdata/` on port 55432. It does not touch your main server.

```bash
python scripts/setup_local_postgres.py
python scripts/init_db.py
```

The default URL is
`postgresql+psycopg://postgres@127.0.0.1:55432/execution_lab`.

### Install and run

```bash
pip install -e ".[app]"
streamlit run app.py
```

Open the URL Streamlit prints. The app needs a reachable database; if it cannot
connect, it shows the setup commands instead of silently falling back to memory.

### Seed

```bash
python scripts/init_db.py
```

This creates the schema and seeds:

- `Synthetic demo (seed 20261108)` — 6 tickers, 1,825 daily rows;
- `Example 3-rebalance history` — the bridge example.

No vendor data is seeded or redistributed.

---

## 8. Tests and CI

```bash
# Unit and synthetic tests (no database required)
python -m pytest

# PostgreSQL integration tests
EXECUTION_LAB_TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/execution_lab_test \
  python -m pytest
```

Integration tests cover dataset round-trips and idempotence, name conflicts,
order-run persistence, normalized losses, portfolio bridge records, replay
equality, and a Streamlit navigation smoke test. CI runs a `postgres:18`
service.

---

## 9. Scope and limitations

- **Single-user local MVP.** There is no authentication, multi-tenancy, or
  role-based access. Do not expose it publicly as-is.
- **No live trading.** No broker, router, or order connection.
- **No fill data.** The risk calibration is a daily execution-price proxy test,
  not a fill study.
- **The credal set is a judgment.** The certification label is conditional on the
  declared set and tolerance.
- **The bridge is one snapshot.** It is not a re-run of RobustFolio's eight-gate
  conjunction.
- **The schema is versioned by the repository.** A production deployment would
  need migrations; this MVP recreates the schema idempotently.

The product inherits every limitation in [`LIMITATIONS.md`](LIMITATIONS.md).
