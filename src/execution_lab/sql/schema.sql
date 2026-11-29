-- Execution Lab product schema (PostgreSQL 15+).
-- The schema is intentionally normalized where the data is queried (datasets,
-- runs, losses, bridge records) and JSONB where the payload is an audit artifact
-- (parameters, summaries, decision records).

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id      BIGSERIAL PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    source          TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    start_date      DATE NOT NULL,
    end_date        DATE NOT NULL,
    n_rows          INTEGER NOT NULL CHECK (n_rows > 0),
    n_tickers       INTEGER NOT NULL CHECK (n_tickers > 0),
    tickers         TEXT[] NOT NULL,
    has_spread      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS prices (
    dataset_id      BIGINT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    trade_date      DATE NOT NULL,
    ticker          TEXT NOT NULL,
    open            DOUBLE PRECISION,
    high            DOUBLE PRECISION,
    low             DOUBLE PRECISION,
    close           DOUBLE PRECISION NOT NULL,
    volume          DOUBLE PRECISION NOT NULL,
    spread_bps      DOUBLE PRECISION,
    PRIMARY KEY (dataset_id, trade_date, ticker)
);

CREATE TABLE IF NOT EXISTS weight_histories (
    weight_history_id BIGSERIAL PRIMARY KEY,
    name              TEXT NOT NULL UNIQUE,
    source            TEXT NOT NULL,
    content_hash      TEXT NOT NULL,
    start_date        DATE NOT NULL,
    end_date          DATE NOT NULL,
    n_dates           INTEGER NOT NULL CHECK (n_dates > 0),
    n_tickers         INTEGER NOT NULL CHECK (n_tickers > 0),
    tickers           TEXT[] NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS weights (
    weight_history_id BIGINT NOT NULL REFERENCES weight_histories(weight_history_id) ON DELETE CASCADE,
    as_of             DATE NOT NULL,
    ticker            TEXT NOT NULL,
    weight            DOUBLE PRECISION NOT NULL CHECK (weight >= 0),
    PRIMARY KEY (weight_history_id, as_of, ticker)
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id          BIGSERIAL PRIMARY KEY,
    run_type        TEXT NOT NULL CHECK (run_type IN ('order_decision', 'portfolio_audit')),
    dataset_id      BIGINT REFERENCES datasets(dataset_id),
    weight_history_id BIGINT REFERENCES weight_histories(weight_history_id),
    parent_run_id   BIGINT REFERENCES analysis_runs(run_id),
    label           TEXT,
    status          TEXT NOT NULL CHECK (status IN ('completed', 'failed')),
    parameters      JSONB NOT NULL,
    summary         JSONB NOT NULL,
    decision_record JSONB,
    manifest_hash   TEXT NOT NULL,
    run_hash        TEXT NOT NULL,
    package_version TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS decision_scenarios (
    run_id            BIGINT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    scenario_id       INTEGER NOT NULL,
    impact_k          DOUBLE PRECISION NOT NULL,
    spread_multiplier DOUBLE PRECISION NOT NULL,
    impact_exponent   DOUBLE PRECISION NOT NULL,
    is_reference      BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (run_id, scenario_id)
);

CREATE TABLE IF NOT EXISTS decision_losses (
    run_id            BIGINT NOT NULL,
    scenario_id       INTEGER NOT NULL,
    schedule          TEXT NOT NULL,
    expected_cost_bps DOUBLE PRECISION NOT NULL,
    timing_risk_bps   DOUBLE PRECISION NOT NULL,
    loss_bps          DOUBLE PRECISION NOT NULL,
    regret_bps        DOUBLE PRECISION NOT NULL,
    is_optimal        BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (run_id, scenario_id, schedule),
    FOREIGN KEY (run_id, scenario_id)
        REFERENCES decision_scenarios(run_id, scenario_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS implementation_rebalances (
    run_id          BIGINT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    rebalance_date  DATE NOT NULL,
    rule            TEXT NOT NULL,
    pv_pre          DOUBLE PRECISION,
    n_trades        INTEGER,
    traded_notional DOUBLE PRECISION,
    cost_dollars    DOUBLE PRECISION,
    cost_bps        DOUBLE PRECISION,
    risk_multiplier DOUBLE PRECISION,
    certified_share DOUBLE PRECISION,
    max_regret_bps  DOUBLE PRECISION,
    point_optimal   TEXT,
    schedules       TEXT,
    PRIMARY KEY (run_id, rebalance_date, rule)
);

CREATE TABLE IF NOT EXISTS implementation_trades (
    run_id           BIGINT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    rebalance_date   DATE NOT NULL,
    rule             TEXT NOT NULL,
    ticker           TEXT NOT NULL,
    side             TEXT,
    schedule         TEXT,
    notional         DOUBLE PRECISION,
    expected_bps     DOUBLE PRECISION,
    timing_risk_bps  DOUBLE PRECISION,
    charge_bps       DOUBLE PRECISION,
    risk_multiplier  DOUBLE PRECISION,
    PRIMARY KEY (run_id, rebalance_date, rule, ticker)
);

CREATE INDEX IF NOT EXISTS ix_runs_type_created
    ON analysis_runs (run_type, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_runs_dataset
    ON analysis_runs (dataset_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_losses_run_schedule
    ON decision_losses (run_id, schedule);
CREATE INDEX IF NOT EXISTS ix_rebalances_run_rule
    ON implementation_rebalances (run_id, rule);

CREATE OR REPLACE VIEW run_overview AS
SELECT
    r.run_id,
    r.run_type,
    r.status,
    r.label,
    r.created_at,
    d.name AS dataset_name,
    r.summary->>'recommended' AS recommended,
    r.summary->>'certification' AS certification,
    NULLIF(r.summary->>'worst_case_regret_bps', '')::NUMERIC AS worst_case_regret_bps,
    NULLIF(r.summary->>'sharpe', '')::NUMERIC AS sharpe,
    NULLIF(r.summary->>'cost_drag_bps', '')::NUMERIC AS cost_drag_bps,
    r.run_hash,
    r.parent_run_id
FROM analysis_runs r
LEFT JOIN datasets d ON d.dataset_id = r.dataset_id;

CREATE OR REPLACE VIEW run_regret AS
SELECT
    run_id,
    schedule,
    MAX(regret_bps) AS worst_case_regret_bps,
    AVG(regret_bps) AS mean_regret_bps
FROM decision_losses
GROUP BY run_id, schedule;
