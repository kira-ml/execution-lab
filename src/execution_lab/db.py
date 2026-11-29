"""PostgreSQL persistence for the Execution Lab product.

The database is the product's system of record: datasets, weight histories,
analysis runs, the normalized decision-loss matrix, and the bridge audit. The
repository layer keeps SQL explicit and parameterized; the Streamlit app never
writes files as its primary state.

Configuration
-------------
Set ``EXECUTION_LAB_DATABASE_URL`` (preferred) or ``DATABASE_URL`` to a
SQLAlchemy URL, for example::

    postgresql+psycopg://postgres:password@127.0.0.1:5433/execution_lab

If neither is set, the development default is the project-local cluster on port
55432 created by ``scripts/setup_local_postgres.py``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from .data import Panel

__all__ = [
    "DEFAULT_DATABASE_URL",
    "Database",
    "DatabaseError",
    "DatasetExistsError",
    "NotFoundError",
    "database_url",
]

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:55432/execution_lab"


class DatabaseError(RuntimeError):
    """Raised when the product database cannot complete an operation."""


class DatasetExistsError(DatabaseError):
    """Raised when a dataset/weight-history name exists with different content."""


class NotFoundError(DatabaseError):
    """Raised when a requested record does not exist."""


def database_url() -> str:
    """Resolve the database URL from the environment, with a local default."""
    return (
        os.environ.get("EXECUTION_LAB_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )


def _sha(text_value: str) -> str:
    return hashlib.sha256(text_value.encode("utf-8")).hexdigest()[:16]


def _clean(value: Any) -> Any:
    """Convert numpy/pandas values into psycopg-friendly Python values."""
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.date()
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _jsonable(value: Any) -> Any:
    """Recursively convert numpy/pandas values for JSONB payloads.

    ``default=str`` at ``json.dumps`` time is not enough: it would turn a
    numpy float into a JSON string, and the SQL view would later cast it back
    incorrectly. This keeps numbers numeric.
    """
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _records(frame: pd.DataFrame, columns: Sequence[str]) -> list[dict[str, Any]]:
    records = []
    for row in frame.to_dict(orient="records"):
        records.append({column: _clean(row.get(column)) for column in columns})
    return records


class Database:
    """Thin, explicit repository over the PostgreSQL product schema."""

    def __init__(self, url: str | None = None) -> None:
        self.url = url or database_url()
        self.engine: Engine = create_engine(self.url, pool_pre_ping=True, future=True)

    @property
    def safe_url(self) -> str:
        """The connection URL with any password redacted, safe to log."""
        return make_url(self.url).render_as_string(hide_password=True)

    # ------------------------------------------------------------------ #
    # Schema and health
    # ------------------------------------------------------------------ #
    def ensure_schema(self) -> None:
        schema_path = Path(__file__).with_name("sql") / "schema.sql"
        if not schema_path.exists():
            raise DatabaseError(f"schema file not found: {schema_path}")
        sql = schema_path.read_text(encoding="utf-8")
        try:
            with self.engine.begin() as conn:
                conn.exec_driver_sql(sql)
        except Exception as exc:  # pragma: no cover - depends on the server
            raise DatabaseError(f"could not initialize schema: {exc}") from exc

    def ping(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def server_info(self) -> dict[str, str]:
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        "SELECT current_database() AS database, "
                        "current_user AS username, "
                        "inet_server_addr()::text AS host, "
                        "inet_server_port() AS port, "
                        "version() AS version"
                    )
                )
                .mappings()
                .one()
            )
        return {key: str(value) for key, value in row.items()}

    # ------------------------------------------------------------------ #
    # Datasets
    # ------------------------------------------------------------------ #
    def list_datasets(self) -> pd.DataFrame:
        query = text(
            """
            SELECT dataset_id, name, source, content_hash, start_date, end_date,
                   n_rows, n_tickers, has_spread, created_at
            FROM datasets
            ORDER BY created_at DESC, dataset_id DESC
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn)

    def get_dataset(self, dataset_id: int) -> dict[str, Any]:
        query = text("SELECT * FROM datasets WHERE dataset_id = :dataset_id")
        with self.engine.connect() as conn:
            row = conn.execute(query, {"dataset_id": int(dataset_id)}).mappings().first()
        if row is None:
            raise NotFoundError(f"dataset {dataset_id} not found")
        return dict(row)

    def insert_dataset(self, name: str, panel: Panel, source: str) -> int:
        name = name.strip()
        if not name:
            raise DatabaseError("dataset name must be non-empty")
        content_hash = panel.content_hash()
        with self.engine.connect() as conn:
            existing = (
                conn.execute(
                    text("SELECT dataset_id, content_hash FROM datasets WHERE name = :name"),
                    {"name": name},
                )
                .mappings()
                .first()
            )
        if existing is not None:
            if existing["content_hash"] == content_hash:
                return int(existing["dataset_id"])
            raise DatasetExistsError(f"dataset name {name!r} already exists with different content")

        long = panel.to_long().rename(columns={"date": "trade_date"})
        price_columns = [
            "trade_date",
            "ticker",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "spread_bps",
        ]
        price_records = _records(long, price_columns)

        try:
            with self.engine.begin() as conn:
                dataset_id = conn.execute(
                    text(
                        """
                        INSERT INTO datasets
                            (name, source, content_hash, start_date, end_date,
                             n_rows, n_tickers, tickers, has_spread)
                        VALUES
                            (:name, :source, :content_hash, :start_date, :end_date,
                             :n_rows, :n_tickers, :tickers, :has_spread)
                        RETURNING dataset_id
                        """
                    ),
                    {
                        "name": name,
                        "source": source,
                        "content_hash": content_hash,
                        "start_date": panel.close.index.min().date(),
                        "end_date": panel.close.index.max().date(),
                        "n_rows": int(panel.close.shape[0]),
                        "n_tickers": int(panel.close.shape[1]),
                        "tickers": list(panel.tickers),
                        "has_spread": panel.spread_bps is not None,
                    },
                ).scalar_one()
                for record in price_records:
                    record["dataset_id"] = int(dataset_id)
                conn.execute(
                    text(
                        """
                        INSERT INTO prices
                            (dataset_id, trade_date, ticker, open, high, low, close,
                             volume, spread_bps)
                        VALUES
                            (:dataset_id, :trade_date, :ticker, :open, :high, :low,
                             :close, :volume, :spread_bps)
                        """
                    ),
                    price_records,
                )
        except Exception as exc:  # pragma: no cover - depends on the server
            raise DatabaseError(f"could not insert dataset: {exc}") from exc
        return int(dataset_id)

    def load_panel(self, dataset_id: int) -> Panel:
        dataset = self.get_dataset(dataset_id)
        query = text(
            """
            SELECT trade_date, ticker, open, high, low, close, volume, spread_bps
            FROM prices
            WHERE dataset_id = :dataset_id
            ORDER BY trade_date, ticker
            """
        )
        with self.engine.connect() as conn:
            frame = pd.read_sql_query(query, conn, params={"dataset_id": int(dataset_id)})
        if frame.empty:
            raise NotFoundError(f"dataset {dataset_id} has no prices")
        frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        tickers = list(dataset["tickers"])

        def wide(field: str) -> pd.DataFrame:
            return (
                frame.pivot(index="trade_date", columns="ticker", values=field)
                .sort_index()
                .reindex(columns=tickers)
            )

        close = wide("close")
        spread = wide("spread_bps") if dataset["has_spread"] else None
        if spread is not None and spread.isna().all().all():
            spread = None
        return Panel(
            close=close,
            high=wide("high"),
            low=wide("low"),
            open=wide("open"),
            volume=wide("volume"),
            spread_bps=spread,
            source=f"postgres dataset {dataset_id}: {dataset['name']}",
        )

    # ------------------------------------------------------------------ #
    # Weight histories
    # ------------------------------------------------------------------ #
    def list_weight_histories(self) -> pd.DataFrame:
        query = text(
            """
            SELECT weight_history_id, name, source, content_hash, start_date,
                   end_date, n_dates, n_tickers, created_at
            FROM weight_histories
            ORDER BY created_at DESC, weight_history_id DESC
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn)

    def insert_weight_history(self, name: str, weights: pd.DataFrame, source: str) -> int:
        name = name.strip()
        if not name:
            raise DatabaseError("weight-history name must be non-empty")
        if weights.empty:
            raise DatabaseError("weight history is empty")
        ordered = weights.sort_index().sort_index(axis=1)
        payload = ordered.to_csv(float_format="%.12g")
        content_hash = _sha(payload)
        with self.engine.connect() as conn:
            existing = (
                conn.execute(
                    text(
                        "SELECT weight_history_id, content_hash FROM weight_histories "
                        "WHERE name = :name"
                    ),
                    {"name": name},
                )
                .mappings()
                .first()
            )
        if existing is not None:
            if existing["content_hash"] == content_hash:
                return int(existing["weight_history_id"])
            raise DatasetExistsError(
                f"weight-history name {name!r} already exists with different content"
            )

        long = ordered.stack(future_stack=True).rename("weight").reset_index()
        long.columns = ["as_of", "ticker", "weight"]
        long["as_of"] = pd.to_datetime(long["as_of"]).dt.date
        records = _records(long, ["as_of", "ticker", "weight"])
        try:
            with self.engine.begin() as conn:
                weight_history_id = conn.execute(
                    text(
                        """
                        INSERT INTO weight_histories
                            (name, source, content_hash, start_date, end_date,
                             n_dates, n_tickers, tickers)
                        VALUES
                            (:name, :source, :content_hash, :start_date, :end_date,
                             :n_dates, :n_tickers, :tickers)
                        RETURNING weight_history_id
                        """
                    ),
                    {
                        "name": name,
                        "source": source,
                        "content_hash": content_hash,
                        "start_date": ordered.index.min().date(),
                        "end_date": ordered.index.max().date(),
                        "n_dates": int(ordered.shape[0]),
                        "n_tickers": int(ordered.shape[1]),
                        "tickers": list(ordered.columns),
                    },
                ).scalar_one()
                for record in records:
                    record["weight_history_id"] = int(weight_history_id)
                conn.execute(
                    text(
                        """
                        INSERT INTO weights (weight_history_id, as_of, ticker, weight)
                        VALUES (:weight_history_id, :as_of, :ticker, :weight)
                        """
                    ),
                    records,
                )
        except Exception as exc:  # pragma: no cover - depends on the server
            raise DatabaseError(f"could not insert weight history: {exc}") from exc
        return int(weight_history_id)

    def load_weight_history(self, weight_history_id: int) -> pd.DataFrame:
        query = text(
            """
            SELECT as_of, ticker, weight
            FROM weights
            WHERE weight_history_id = :weight_history_id
            ORDER BY as_of, ticker
            """
        )
        with self.engine.connect() as conn:
            frame = pd.read_sql_query(
                query, conn, params={"weight_history_id": int(weight_history_id)}
            )
        if frame.empty:
            raise NotFoundError(f"weight history {weight_history_id} has no rows")
        frame["as_of"] = pd.to_datetime(frame["as_of"])
        return frame.pivot(index="as_of", columns="ticker", values="weight").sort_index()

    # ------------------------------------------------------------------ #
    # Runs
    # ------------------------------------------------------------------ #
    @staticmethod
    def compute_run_hash(
        *,
        dataset_hash: str,
        parameters: Mapping[str, Any],
        package_version: str,
        weight_hash: str = "",
    ) -> str:
        payload = json.dumps(
            {
                "dataset_hash": dataset_hash,
                "weight_hash": weight_hash,
                "parameters": parameters,
                "package_version": package_version,
            },
            sort_keys=True,
            default=str,
        )
        return _sha(payload)

    def _insert_run(
        self,
        conn,
        *,
        run_type: str,
        dataset_id: int,
        weight_history_id: int | None,
        parent_run_id: int | None,
        label: str | None,
        parameters: Mapping[str, Any],
        summary: Mapping[str, Any],
        decision_record: Mapping[str, Any] | None,
        manifest_hash: str,
        run_hash: str,
        package_version: str,
    ) -> int:
        row = conn.execute(
            text(
                """
                INSERT INTO analysis_runs
                    (run_type, dataset_id, weight_history_id, parent_run_id, label,
                     status, parameters, summary, decision_record, manifest_hash,
                     run_hash, package_version)
                VALUES
                    (:run_type, :dataset_id, :weight_history_id, :parent_run_id,
                     :label, 'completed', CAST(:parameters AS JSONB),
                     CAST(:summary AS JSONB), CAST(:decision_record AS JSONB),
                     :manifest_hash, :run_hash, :package_version)
                RETURNING run_id
                """
            ),
            {
                "run_type": run_type,
                "dataset_id": int(dataset_id),
                "weight_history_id": (
                    None if weight_history_id is None else int(weight_history_id)
                ),
                "parent_run_id": (None if parent_run_id is None else int(parent_run_id)),
                "label": label,
                "parameters": json.dumps(_jsonable(parameters), default=str),
                "summary": json.dumps(_jsonable(summary), default=str),
                "decision_record": (
                    None
                    if decision_record is None
                    else json.dumps(_jsonable(decision_record), default=str)
                ),
                "manifest_hash": manifest_hash,
                "run_hash": run_hash,
                "package_version": package_version,
            },
        ).scalar_one()
        return int(row)

    def insert_order_run(
        self,
        *,
        dataset_id: int,
        parameters: Mapping[str, Any],
        summary: Mapping[str, Any],
        decision_record: Mapping[str, Any] | None,
        manifest_hash: str,
        run_hash: str,
        package_version: str,
        label: str | None = None,
        parent_run_id: int | None = None,
        scenarios: Iterable[Mapping[str, Any]] = (),
        losses: Iterable[Mapping[str, Any]] = (),
    ) -> int:
        try:
            with self.engine.begin() as conn:
                run_id = self._insert_run(
                    conn,
                    run_type="order_decision",
                    dataset_id=dataset_id,
                    weight_history_id=None,
                    parent_run_id=parent_run_id,
                    label=label,
                    parameters=parameters,
                    summary=summary,
                    decision_record=decision_record,
                    manifest_hash=manifest_hash,
                    run_hash=run_hash,
                    package_version=package_version,
                )
                scenario_records = []
                for record in scenarios:
                    payload = dict(record)
                    payload["run_id"] = run_id
                    scenario_records.append(payload)
                if scenario_records:
                    conn.execute(
                        text(
                            """
                            INSERT INTO decision_scenarios
                                (run_id, scenario_id, impact_k, spread_multiplier,
                                 impact_exponent, is_reference)
                            VALUES
                                (:run_id, :scenario_id, :impact_k,
                                 :spread_multiplier, :impact_exponent,
                                 :is_reference)
                            """
                        ),
                        scenario_records,
                    )
                loss_records = []
                for record in losses:
                    payload = dict(record)
                    payload["run_id"] = run_id
                    loss_records.append(payload)
                if loss_records:
                    conn.execute(
                        text(
                            """
                            INSERT INTO decision_losses
                                (run_id, scenario_id, schedule, expected_cost_bps,
                                 timing_risk_bps, loss_bps, regret_bps, is_optimal)
                            VALUES
                                (:run_id, :scenario_id, :schedule,
                                 :expected_cost_bps, :timing_risk_bps, :loss_bps,
                                 :regret_bps, :is_optimal)
                            """
                        ),
                        loss_records,
                    )
        except Exception as exc:  # pragma: no cover - depends on the server
            raise DatabaseError(f"could not insert order run: {exc}") from exc
        return run_id

    def insert_portfolio_run(
        self,
        *,
        dataset_id: int,
        weight_history_id: int,
        parameters: Mapping[str, Any],
        summary: Mapping[str, Any],
        manifest_hash: str,
        run_hash: str,
        package_version: str,
        label: str | None = None,
        parent_run_id: int | None = None,
        rebalances: Iterable[Mapping[str, Any]] = (),
        trades: Iterable[Mapping[str, Any]] = (),
    ) -> int:
        try:
            with self.engine.begin() as conn:
                run_id = self._insert_run(
                    conn,
                    run_type="portfolio_audit",
                    dataset_id=dataset_id,
                    weight_history_id=weight_history_id,
                    parent_run_id=parent_run_id,
                    label=label,
                    parameters=parameters,
                    summary=summary,
                    decision_record=None,
                    manifest_hash=manifest_hash,
                    run_hash=run_hash,
                    package_version=package_version,
                )
                rebalance_records = []
                for record in rebalances:
                    payload = dict(record)
                    payload["run_id"] = run_id
                    rebalance_records.append(payload)
                if rebalance_records:
                    conn.execute(
                        text(
                            """
                            INSERT INTO implementation_rebalances
                                (run_id, rebalance_date, rule, pv_pre, n_trades,
                                 traded_notional, cost_dollars, cost_bps,
                                 risk_multiplier, certified_share, max_regret_bps,
                                 point_optimal, schedules)
                            VALUES
                                (:run_id, :rebalance_date, :rule, :pv_pre,
                                 :n_trades, :traded_notional, :cost_dollars,
                                 :cost_bps, :risk_multiplier, :certified_share,
                                 :max_regret_bps, :point_optimal, :schedules)
                            """
                        ),
                        rebalance_records,
                    )
                trade_records = []
                for record in trades:
                    payload = dict(record)
                    payload["run_id"] = run_id
                    trade_records.append(payload)
                if trade_records:
                    conn.execute(
                        text(
                            """
                            INSERT INTO implementation_trades
                                (run_id, rebalance_date, rule, ticker, side,
                                 schedule, notional, expected_bps, timing_risk_bps,
                                 charge_bps, risk_multiplier)
                            VALUES
                                (:run_id, :rebalance_date, :rule, :ticker, :side,
                                 :schedule, :notional, :expected_bps,
                                 :timing_risk_bps, :charge_bps, :risk_multiplier)
                            """
                        ),
                        trade_records,
                    )
        except Exception as exc:  # pragma: no cover - depends on the server
            raise DatabaseError(f"could not insert portfolio run: {exc}") from exc
        return run_id

    def list_runs(self, run_type: str | None = None, limit: int = 100) -> pd.DataFrame:
        where = "WHERE run_type = :run_type" if run_type else ""
        query = text(
            f"""
            SELECT run_id, run_type, status, label, created_at, dataset_name,
                   recommended, certification, worst_case_regret_bps, sharpe,
                   cost_drag_bps, run_hash, parent_run_id
            FROM run_overview
            {where}
            ORDER BY created_at DESC, run_id DESC
            LIMIT :limit
            """
        )
        params: dict[str, Any] = {"limit": int(limit)}
        if run_type:
            params["run_type"] = run_type
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_run(self, run_id: int) -> dict[str, Any]:
        query = text(
            """
            SELECT r.*, d.name AS dataset_name, w.name AS weight_history_name
            FROM analysis_runs r
            LEFT JOIN datasets d ON d.dataset_id = r.dataset_id
            LEFT JOIN weight_histories w ON w.weight_history_id = r.weight_history_id
            WHERE r.run_id = :run_id
            """
        )
        with self.engine.connect() as conn:
            row = conn.execute(query, {"run_id": int(run_id)}).mappings().first()
        if row is None:
            raise NotFoundError(f"run {run_id} not found")
        return dict(row)

    def get_decision_scenarios(self, run_id: int) -> pd.DataFrame:
        query = text(
            """
            SELECT scenario_id, impact_k, spread_multiplier, impact_exponent,
                   is_reference
            FROM decision_scenarios
            WHERE run_id = :run_id
            ORDER BY scenario_id
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn, params={"run_id": int(run_id)})

    def get_decision_losses(self, run_id: int) -> pd.DataFrame:
        query = text(
            """
            SELECT scenario_id, schedule, expected_cost_bps, timing_risk_bps,
                   loss_bps, regret_bps, is_optimal
            FROM decision_losses
            WHERE run_id = :run_id
            ORDER BY scenario_id, schedule
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn, params={"run_id": int(run_id)})

    def get_implementation_rebalances(self, run_id: int) -> pd.DataFrame:
        query = text(
            """
            SELECT rebalance_date, rule, pv_pre, n_trades, traded_notional,
                   cost_dollars, cost_bps, risk_multiplier, certified_share,
                   max_regret_bps, point_optimal, schedules
            FROM implementation_rebalances
            WHERE run_id = :run_id
            ORDER BY rebalance_date, rule
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn, params={"run_id": int(run_id)})

    def get_implementation_trades(self, run_id: int) -> pd.DataFrame:
        query = text(
            """
            SELECT rebalance_date, rule, ticker, side, schedule, notional,
                   expected_bps, timing_risk_bps, charge_bps, risk_multiplier
            FROM implementation_trades
            WHERE run_id = :run_id
            ORDER BY rebalance_date, rule, ticker
            """
        )
        with self.engine.connect() as conn:
            return pd.read_sql_query(query, conn, params={"run_id": int(run_id)})
