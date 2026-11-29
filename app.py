"""Execution Lab — Decision Reliability Console.

Run with::

    streamlit run app.py

The console is the product layer over the existing decision engine. PostgreSQL is
the system of record; the app never treats the browser session as the source of
truth.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from execution_lab import __version__
from execution_lab.bridge import load_weight_history
from execution_lab.data import Panel, compute_market_state, load_panel_csv, make_synthetic_panel
from execution_lab.db import Database, DatabaseError, DatasetExistsError
from execution_lab.service import (
    OrderDecisionResult,
    PortfolioAuditResult,
    calibrate_risk_multiplier,
    reproduce_order_run,
    run_order_decision,
    run_portfolio_audit,
)

st.set_page_config(
    page_title="Execution Lab · Decision Reliability Console",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

PAGES = ["Overview", "Data", "Order Decision", "Portfolio Audit", "Run History", "Method"]


# --------------------------------------------------------------------------- #
# Cached resources and small helpers
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner=False)
def get_db() -> Database:
    db = Database()
    db.ensure_schema()
    return db


@st.cache_data(show_spinner=False)
def cached_panel(dataset_id: int, content_hash: str) -> Panel:
    return get_db().load_panel(dataset_id)


@st.cache_data(show_spinner=False)
def cached_calibration(dataset_id: int, content_hash: str, proxy: str) -> dict[str, Any]:
    return calibrate_risk_multiplier(get_db(), dataset_id, horizons=(1, 3, 5), price_proxy=proxy)


def goto(page: str) -> None:
    st.session_state["_nav_target"] = page
    st.rerun()


def flash(kind: str, message: str) -> None:
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    payload = st.session_state.pop("_flash", None)
    if not payload:
        return
    kind, message = payload
    if kind == "success":
        st.success(message)
    elif kind == "warning":
        st.warning(message)
    else:
        st.error(message)


def dataset_label(row: pd.Series) -> str:
    return (
        f"#{int(row.dataset_id)} · {row.name} · "
        f"{row.start_date} → {row.end_date} · {int(row.n_tickers)} tickers"
    )


def _upload_path(upload) -> Path:
    directory = Path(tempfile.mkdtemp(prefix="execution_lab_upload_"))
    suffix = Path(upload.name).suffix or ".csv"
    path = directory / f"upload{suffix}"
    path.write_bytes(upload.getvalue())
    return path


def _resolve_trading_date(index: pd.DatetimeIndex, value) -> pd.Timestamp:
    position = int(index.searchsorted(pd.Timestamp(value), side="right")) - 1
    if position < 0:
        raise ValueError("the selected date is before the first trading day")
    return index[position]


def metric_grid(items: list[tuple[str, str, str | None]]) -> None:
    columns = st.columns(len(items))
    for column, (label, value, help_text) in zip(columns, items):
        column.metric(label, value, help=help_text)


# --------------------------------------------------------------------------- #
# Overview
# --------------------------------------------------------------------------- #
def render_overview(db: Database) -> None:
    st.title("Decision reliability for execution")
    st.markdown(
        "**Turn a cost assumption into an auditable execution decision.** "
        "Execution Lab prices a schedule menu under a declared credal set, certifies "
        "the recommended choice at a tolerance, calibrates the risk price, and audits "
        "a portfolio's implementation margin."
    )
    datasets = db.list_datasets()
    runs = db.list_runs(limit=200)
    order_runs = runs[runs["run_type"] == "order_decision"] if not runs.empty else runs
    metric_grid(
        [
            ("Datasets", f"{len(datasets):,}", "PostgreSQL panel snapshots"),
            ("Analysis runs", f"{len(runs):,}", "Persisted decision and bridge runs"),
            ("Order decisions", f"{len(order_runs):,}", "Certified or ambiguous schedule audits"),
        ]
    )

    st.markdown("### Three findings the console makes inspectable")
    columns = st.columns(3)
    columns[0].markdown(
        "**The schedule is not identified at a tight tolerance.**\n\n"
        "A 10%-of-ADV VNQ order is point-optimal at `vwap_5d` but **AMBIGUOUS at 1 bp**, "
        "with **8.07 bps** worst-case regret over 25 models."
    )
    columns[1].markdown(
        "**The normal risk price undercovers.**\n\n"
        "On the 18-ETF licensed panel, the raw normal 90% interval covers **84.8%**; "
        "the empirical 95% CVaR multiplier is **2.40–2.82**, not 2.06."
    )
    columns[2].markdown(
        "**The cost level is the binding error.**\n\n"
        "On the actual RobustFolio B1/B3/M2 weights the ranking is stable, while naive "
        "10 bps understates B3/M2 cost drag by **2.1–2.3×**."
    )

    st.markdown("### Start here")
    columns = st.columns(3)
    if columns[0].button("1 · Load or upload data", width="stretch"):
        goto("Data")
    if columns[1].button("2 · Audit an order", width="stretch"):
        goto("Order Decision")
    if columns[2].button("3 · Audit a portfolio", width="stretch"):
        goto("Portfolio Audit")

    st.markdown("### Recent runs")
    if runs.empty:
        st.info("No runs yet. Load the synthetic demo in **Data**, then audit an order.")
    else:
        view = runs[
            [
                "run_id",
                "run_type",
                "dataset_name",
                "recommended",
                "certification",
                "worst_case_regret_bps",
                "sharpe",
                "cost_drag_bps",
                "created_at",
            ]
        ].head(8)
        st.dataframe(view, hide_index=True, width="stretch")
        selected = st.selectbox(
            "Open a run",
            options=runs["run_id"].tolist(),
            format_func=lambda value: f"Run #{int(value)}",
            key="overview_run",
        )
        if st.button("Open in Run History"):
            st.session_state["history_run"] = int(selected)
            goto("Run History")

    st.divider()
    st.caption(
        "Evidence tiers: demonstration (synthetic demo), local validation (licensed "
        "snapshot, aggregate only), bridge (actual weight paths). No live-trading claim."
    )


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def render_data(db: Database) -> None:
    st.title("Data workspace")
    st.caption(
        "PostgreSQL stores every panel and target-weight history as an immutable, "
        "content-hashed snapshot. Re-uploading the same content is idempotent."
    )
    show_flash()

    datasets = db.list_datasets()
    if not datasets.empty:
        st.subheader("Panel datasets")
        st.dataframe(datasets, hide_index=True, width="stretch")
        selected = st.selectbox(
            "Preview a dataset",
            options=datasets["dataset_id"].tolist(),
            format_func=lambda value: f"#{int(value)}",
            key="preview_dataset",
        )
        row = datasets[datasets["dataset_id"] == selected].iloc[0]
        panel = cached_panel(int(selected), str(row["content_hash"]))
        metric_grid(
            [
                ("Rows", f"{panel.close.shape[0]:,}", "Daily observations"),
                ("Tickers", f"{panel.close.shape[1]:,}", "Complete panel columns"),
                ("Start", str(panel.close.index.min().date()), None),
                ("End", str(panel.close.index.max().date()), None),
                ("Hash", str(row["content_hash"]), "Content hash in the run manifest"),
            ]
        )
        with st.expander("Preview close prices"):
            st.dataframe(panel.close.tail(10), width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Synthetic demonstration")
        st.markdown(
            "The checked-in synthetic panel is deterministic. It is the public "
            "reproduction path and is safe to share."
        )
        if st.button("Load synthetic demo panel", type="primary"):
            panel = make_synthetic_panel()
            try:
                dataset_id = db.insert_dataset(
                    "Synthetic demo (seed 20261108)",
                    panel,
                    source="synthetic:make_synthetic_panel(seed=20261108)",
                )
                flash("success", f"Synthetic panel stored as dataset #{dataset_id}.")
                st.cache_data.clear()
                st.rerun()
            except DatasetExistsError as exc:
                flash("error", str(exc))
                st.rerun()
            except DatabaseError as exc:
                flash("error", str(exc))
                st.rerun()

    with right:
        st.subheader("Upload a panel CSV")
        st.markdown(
            "Long format: `date,ticker,open,high,low,close,volume[,spread_bps]`. "
            "Prices must be positive; high ≥ low; no duplicate date/ticker rows."
        )
        upload = st.file_uploader("Panel CSV", type=["csv"], key="panel_upload")
        name = st.text_input("Dataset name", key="panel_name")
        if st.button("Validate and ingest", disabled=upload is None or not name.strip()):
            assert upload is not None
            try:
                path = _upload_path(upload)
                panel = load_panel_csv(path)
                dataset_id = db.insert_dataset(name.strip(), panel, source=upload.name)
                flash(
                    "success",
                    f"Dataset #{dataset_id} stored: {panel.close.shape[1]} tickers, "
                    f"{panel.close.shape[0]} rows.",
                )
                st.cache_data.clear()
                st.rerun()
            except (DatasetExistsError, DatabaseError, ValueError) as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not ingest panel: {exc}")

    st.divider()
    st.subheader("Target-weight histories")
    histories = db.list_weight_histories()
    if not histories.empty:
        st.dataframe(histories, hide_index=True, width="stretch")
        selected_history = st.selectbox(
            "Preview a weight history",
            options=histories["weight_history_id"].tolist(),
            format_func=lambda value: f"#{int(value)}",
            key="preview_weights",
        )
        weights = db.load_weight_history(int(selected_history))
        st.dataframe(weights.tail(12), width="stretch")
    else:
        st.info("No weight histories yet. Upload one below to use the portfolio bridge.")

    upload_weights = st.file_uploader(
        "Weight-history CSV (wide `date,ticker...` or long `date,ticker,weight`)",
        type=["csv"],
        key="weights_upload",
    )
    weight_name = st.text_input("Weight-history name", key="weights_name")
    if st.button(
        "Validate and ingest weights",
        disabled=upload_weights is None or not weight_name.strip(),
    ):
        assert upload_weights is not None
        try:
            path = _upload_path(upload_weights)
            weights = load_weight_history(path)
            weight_id = db.insert_weight_history(
                weight_name.strip(), weights, source=upload_weights.name
            )
            flash(
                "success",
                f"Weight history #{weight_id} stored: {weights.shape[0]} rebalances, "
                f"{weights.shape[1]} tickers.",
            )
            st.cache_data.clear()
            st.rerun()
        except (DatasetExistsError, ValueError) as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Could not ingest weight history: {exc}")


# --------------------------------------------------------------------------- #
# Order decision
# --------------------------------------------------------------------------- #
def _render_order_result(result: OrderDecisionResult) -> None:
    audit = result.audit
    status = audit.certification
    if status == "CERTIFIED":
        st.success(
            f"CERTIFIED at {audit.certification_tolerance_bps:g} bp — "
            f"worst-case regret {audit.worst_case_regret_bps:.2f} bps."
        )
    else:
        st.warning(
            f"AMBIGUOUS at {audit.certification_tolerance_bps:g} bp — "
            f"worst-case regret {audit.worst_case_regret_bps:.2f} bps. "
            "The recommendation is robust, but the gate does not clear at this tolerance."
        )

    metric_grid(
        [
            ("Point-optimal", audit.point_optimal, "Best at the reference model"),
            ("Minimax-regret", audit.minimax_regret, "Recommended robust schedule"),
            (
                "Worst-case regret",
                f"{audit.worst_case_regret_bps:.2f} bps",
                "Over the declared set",
            ),
            ("Tolerance", f"{audit.certification_tolerance_bps:g} bp", "Pre-declared gate"),
        ]
    )

    summary = pd.DataFrame(
        [
            ("Point-optimal", result.summary["point_optimal"]),
            ("Minimax", result.summary["minimax"]),
            ("Minimax-regret", result.summary["minimax_regret"]),
            ("Dominant set", result.summary["certified_schedules"] or "—"),
            ("Certification", result.summary["certification"]),
            ("Point worst-case regret", f"{result.summary['point_worst_case_regret_bps']:.2f} bps"),
            ("Recommended worst-case regret", f"{audit.worst_case_regret_bps:.2f} bps"),
            ("Minimum decision margin", f"{audit.min_decision_margin_bps:.2f} bps"),
            ("Run ID", str(result.run_id)),
            ("Run hash", result.run_hash),
        ],
        columns=["Field", "Value"],
    )
    st.dataframe(summary, hide_index=True, width="stretch")

    st.subheader("Regret by schedule")
    regret = audit.table.worst_case_regret().sort_values(ascending=False)
    st.bar_chart(regret, height=280)
    st.caption(
        "Worst-case regret is the maximum bps by which a schedule underperforms the "
        "best schedule in hindsight, over the declared model set."
    )

    left, right = st.columns([1.2, 1.0])
    with left:
        st.subheader("Where the optimal schedule changes")
        from execution_lab.ambiguity import optimal_schedule_by_scenario

        pivot = optimal_schedule_by_scenario(audit.table)
        st.dataframe(pivot, width="stretch")
    with right:
        st.subheader("Decision record")
        st.json(result.record, expanded=False)

    with st.expander("Loss matrix (schedule × model)"):
        losses = audit.table.long_frame()
        st.dataframe(losses, hide_index=True, width="stretch")

    st.download_button(
        "Download decision record (JSON)",
        data=json.dumps(result.record, indent=2, default=str),
        file_name=f"decision_run_{result.run_id}.json",
        mime="application/json",
    )
    if st.button("Open this run in Run History"):
        st.session_state["history_run"] = result.run_id
        goto("Run History")


def render_order(db: Database) -> None:
    st.title("Order decision")
    st.caption(
        "Choose a dataset, a trading date, and a parent order. The audit reports the "
        "point, minimax, and minimax-regret schedules, plus a certification label."
    )
    show_flash()
    datasets = db.list_datasets()
    if datasets.empty:
        st.warning("No datasets. Load the synthetic demo or upload a panel first.")
        if st.button("Go to Data"):
            goto("Data")
        return

    dataset_id = st.selectbox(
        "Dataset",
        options=datasets["dataset_id"].tolist(),
        format_func=lambda value: dataset_label(datasets[datasets["dataset_id"] == value].iloc[0]),
        key="order_dataset",
    )
    dataset_row = datasets[datasets["dataset_id"] == dataset_id].iloc[0]
    panel = cached_panel(int(dataset_id), str(dataset_row["content_hash"]))

    left, right = st.columns([1.0, 1.4])
    with left:
        ticker = st.selectbox(
            "Ticker",
            options=panel.tickers,
            index=(panel.tickers.index("VNQ") if "VNQ" in panel.tickers else 0),
            key=f"order_ticker_{dataset_id}",
        )
        raw_date = st.date_input(
            "As-of date",
            value=panel.close.index.max().date(),
            min_value=panel.close.index.min().date(),
            max_value=panel.close.index.max().date(),
            key=f"order_date_{dataset_id}",
        )
        resolved = _resolve_trading_date(panel.close.index, raw_date)
        st.caption(
            f"Resolved trading day: **{resolved.date()}** · {len(panel.close)} daily observations"
        )
        state = compute_market_state(panel, resolved)
        try:
            state.require_finite([ticker])
        except Exception as exc:
            st.error(f"Market state is unavailable for {ticker} on {resolved.date()}: {exc}")
            return

        participation = st.slider(
            "Order size (% of ADV)",
            min_value=0.5,
            max_value=30.0,
            value=10.0,
            step=0.5,
            key=f"order_pct_{dataset_id}_{ticker}_{resolved.date()}",
        )
        shares = participation / 100.0 * float(state.adv_shares[ticker])
        st.metric(
            "Parent order",
            f"{shares:,.0f} shares",
            help=f"≈ ${shares * float(state.price[ticker]):,.0f} notional",
        )

        with st.expander("Market state (auto-filled, editable)"):
            price = st.number_input(
                "Price",
                min_value=0.0001,
                value=float(state.price[ticker]),
                format="%.4f",
                key=f"order_price_{dataset_id}_{ticker}_{resolved.date()}",
            )
            adv = st.number_input(
                "ADV (shares/day)",
                min_value=1.0,
                value=float(state.adv_shares[ticker]),
                format="%.0f",
                key=f"order_adv_{dataset_id}_{ticker}_{resolved.date()}",
            )
            sigma = st.number_input(
                "Daily volatility",
                min_value=0.0001,
                value=float(state.sigma_daily[ticker]),
                format="%.6f",
                key=f"order_sigma_{dataset_id}_{ticker}_{resolved.date()}",
            )
            spread = st.number_input(
                "Quoted spread (bps)",
                min_value=0.0,
                value=float(state.spread_bps[ticker]),
                format="%.2f",
                key=f"order_spread_{dataset_id}_{ticker}_{resolved.date()}",
            )

    with right:
        st.subheader("Decision policy")
        ambiguity = st.selectbox(
            "Ambiguity set",
            options=["core", "base", "stress"],
            index=1,
            key="order_ambiguity",
            help="Core: 9 models · Base: 25 · Stress: 50, including linear impact.",
        )
        risk_model = st.selectbox(
            "Risk price",
            options=[
                "Standard deviation (q = 1.00)",
                "Normal 95% CVaR (q = 2.06)",
                "Calibrated empirical (q)",
            ],
            index=0,
            key="order_risk_model",
        )
        if risk_model.startswith("Standard"):
            default_q = 1.0
        elif risk_model.startswith("Normal"):
            default_q = 2.0627
        else:
            default_q = 1.0
            calibration_key = (int(dataset_id), str(dataset_row["content_hash"]))
            if st.session_state.get("calibration_key") != calibration_key:
                st.info(
                    "Calibration has not been run for this dataset. It tests the "
                    "timing-risk scale on a later window."
                )
                if st.button("Calibrate risk price now"):
                    with st.spinner("Calibrating realised shortfall coverage..."):
                        calibration = cached_calibration(
                            int(dataset_id), str(dataset_row["content_hash"]), "mid"
                        )
                    st.session_state["calibration"] = calibration
                    st.session_state["calibration_key"] = calibration_key
                    st.rerun()
            calibration = st.session_state.get("calibration")
            if calibration and st.session_state.get("calibration_key") == calibration_key:
                default_q = float(calibration["cvar95"])
                st.metric(
                    "Calibrated q (95% CVaR)",
                    f"{default_q:.3f}",
                    help=(
                        f"Raw normal 90% coverage {calibration['model_coverage_90']:.1%}; "
                        f"conformal {calibration['conformal_coverage_90']:.1%}; "
                        f"proxy mid."
                    ),
                )
        calibration_tag = (
            f"{float(default_q):.4f}" if risk_model.startswith("Calibrated") else "fixed"
        )
        q = st.number_input(
            "Risk multiplier q",
            min_value=0.1,
            max_value=10.0,
            value=float(default_q),
            step=0.01,
            key=(f"order_q_{dataset_id}_{ticker}_{resolved.date()}_{risk_model}_{calibration_tag}"),
        )
        risk_aversion = st.slider(
            "Risk aversion λ",
            min_value=0.0,
            max_value=1.0,
            value=0.05,
            step=0.01,
            key="order_lambda",
        )
        tolerance = st.slider(
            "Certification tolerance (bps)",
            min_value=0.5,
            max_value=20.0,
            value=1.0,
            step=0.5,
            key="order_tolerance",
        )
        label = st.text_input(
            "Run label (optional)",
            placeholder="e.g. VNQ rebalance, 2024-12-30",
            key="order_label",
        )
        st.caption(
            "The recommendation is the dominant schedule if one exists; otherwise it "
            "is minimax regret. Certification is conditional on the declared set and tolerance."
        )
        if st.button("Run decision audit", type="primary", width="stretch"):
            try:
                with st.spinner("Auditing the schedule menu..."):
                    result = run_order_decision(
                        db,
                        int(dataset_id),
                        ticker=ticker,
                        as_of=resolved,
                        shares=shares,
                        price=price,
                        adv_shares=adv,
                        sigma_daily=sigma,
                        spread_bps=spread,
                        ambiguity=ambiguity,
                        risk_aversion=risk_aversion,
                        risk_multiplier=q,
                        certification_tolerance_bps=tolerance,
                        label=label or None,
                    )
                st.session_state["order_result"] = result
                st.session_state["history_run"] = result.run_id
            except Exception as exc:
                st.error(f"Decision audit failed: {exc}")

    result = st.session_state.get("order_result")
    if result is not None:
        same_context = (
            result.parameters.get("dataset_hash") == dataset_row["content_hash"]
            and result.parameters.get("ticker") == ticker
            and result.parameters.get("as_of") == str(resolved.date())
        )
        if same_context:
            st.divider()
            _render_order_result(result)
        else:
            st.info(
                "The last saved decision belongs to a different dataset/ticker/date. "
                "Run the audit again to see the current context."
            )


# --------------------------------------------------------------------------- #
# Portfolio audit
# --------------------------------------------------------------------------- #
def _render_portfolio_result(result: PortfolioAuditResult) -> None:
    audit = result.audit
    summary = result.summary
    st.success(
        f"Bridge audit saved as run #{result.run_id} · "
        f"{summary['n_rebalances']} rebalances · net Sharpe {summary['sharpe']:.3f}."
    )
    metric_grid(
        [
            ("Net Sharpe", f"{summary['sharpe']:.3f}", "Recommended (certified) rule"),
            ("Cost drag", f"{summary['cost_drag_bps']:.2f} bps", "Annualised"),
            ("Certified share", f"{summary['certified_share']:.1%}", "Child orders at tolerance"),
            ("Rebalances", f"{summary['n_rebalances']:,}", None),
        ]
    )
    view = audit.summaries[
        [
            "rule",
            "sharpe",
            "annual_return",
            "max_drawdown",
            "cost_drag_bps",
            "avg_cost_bps",
            "turnover",
        ]
    ]
    st.subheader("Execution-rule comparison")
    st.dataframe(view, hide_index=True, width="stretch")
    st.bar_chart(audit.summaries.set_index("rule")["cost_drag_bps"], height=260)
    certified = audit.records[audit.records["rule"] == "certified"]
    if not certified.empty:
        st.subheader("Certification of the recommended rule")
        st.dataframe(
            certified[
                [
                    "date",
                    "n_trades",
                    "cost_bps",
                    "certified_share",
                    "max_regret_bps",
                    "point_optimal",
                    "schedules",
                ]
            ].tail(20),
            hide_index=True,
            width="stretch",
        )
    st.download_button(
        "Download bridge summary (CSV)",
        data=audit.summaries.to_csv(index=False).encode("utf-8"),
        file_name=f"portfolio_run_{result.run_id}.csv",
        mime="text/csv",
    )
    if st.button("Open this run in Run History"):
        st.session_state["history_run"] = result.run_id
        goto("Run History")


def render_portfolio(db: Database) -> None:
    st.title("Portfolio audit")
    st.caption(
        "Apply the execution decision to a real target-weight history. The bridge "
        "separates ranking stability from cost-level error."
    )
    show_flash()
    datasets = db.list_datasets()
    histories = db.list_weight_histories()
    if datasets.empty or histories.empty:
        st.warning("A panel dataset and a weight history are required.")
        if st.button("Go to Data"):
            goto("Data")
        return

    left, right = st.columns([1.0, 1.0])
    with left:
        dataset_id = st.selectbox(
            "Panel dataset",
            options=datasets["dataset_id"].tolist(),
            format_func=lambda value: dataset_label(
                datasets[datasets["dataset_id"] == value].iloc[0]
            ),
            key="portfolio_dataset",
        )
        dataset_row = datasets[datasets["dataset_id"] == dataset_id].iloc[0]
        weight_id = st.selectbox(
            "Weight history",
            options=histories["weight_history_id"].tolist(),
            format_func=lambda value: (
                f"#{int(value)} · "
                f"{histories[histories['weight_history_id'] == value].iloc[0]['name']}"
            ),
            key="portfolio_weights",
        )
        weight_row = histories[histories["weight_history_id"] == weight_id].iloc[0]
        aum = st.number_input(
            "Assets under management",
            min_value=1_000_000.0,
            value=250_000_000.0,
            step=10_000_000.0,
            format="%.0f",
            key="portfolio_aum",
        )
    with right:
        rules = st.multiselect(
            "Execution rules",
            options=["fixed_10bps", "immediate", "vwap_5d", "point", "minimax_regret", "certified"],
            default=["fixed_10bps", "point", "minimax_regret", "certified"],
            key="portfolio_rules",
        )
        ambiguity = st.selectbox(
            "Ambiguity set",
            options=["core", "base", "stress"],
            index=1,
            key="portfolio_ambiguity",
        )
        risk_aversion = st.slider(
            "Risk aversion λ",
            min_value=0.0,
            max_value=1.0,
            value=0.05,
            step=0.01,
            key="portfolio_lambda",
        )
        q = st.number_input(
            "Risk multiplier q",
            min_value=0.1,
            max_value=10.0,
            value=1.0,
            step=0.01,
            key="portfolio_q",
            help="Use the calibrated empirical value for the real-data bridge if available.",
        )
        tolerance = st.slider(
            "Certification tolerance (bps)",
            min_value=0.5,
            max_value=20.0,
            value=1.0,
            step=0.5,
            key="portfolio_tolerance",
        )
        label = st.text_input("Run label (optional)", key="portfolio_label")
        if st.button("Run portfolio audit", type="primary", width="stretch"):
            if not rules:
                st.error("Select at least one execution rule.")
            else:
                try:
                    with st.spinner("Pricing every child order..."):
                        result = run_portfolio_audit(
                            db,
                            int(dataset_id),
                            int(weight_id),
                            aum=float(aum),
                            rules=tuple(rules),
                            ambiguity=ambiguity,
                            risk_aversion=risk_aversion,
                            risk_multiplier=q,
                            certification_tolerance_bps=tolerance,
                            label=label or None,
                        )
                    st.session_state["portfolio_result"] = result
                    st.session_state["history_run"] = result.run_id
                except Exception as exc:
                    st.error(f"Portfolio audit failed: {exc}")

    result = st.session_state.get("portfolio_result")
    if result is not None:
        same_context = (
            result.parameters.get("dataset_hash") == dataset_row["content_hash"]
            and result.parameters.get("weight_hash") == weight_row["content_hash"]
        )
        if same_context:
            st.divider()
            _render_portfolio_result(result)
        else:
            st.info(
                "The last saved bridge belongs to a different dataset or weight history. "
                "Run the audit again to see the current context."
            )


# --------------------------------------------------------------------------- #
# Run history
# --------------------------------------------------------------------------- #
def render_history(db: Database) -> None:
    st.title("Run history and audit trail")
    st.caption(
        "Every run is stored in PostgreSQL with its parameters, manifest hash, and "
        "reproducibility hash. Replay an order decision to verify it reproduces."
    )
    show_flash()
    runs = db.list_runs(limit=200)
    if runs.empty:
        st.info("No runs yet.")
        return
    run_type = st.selectbox(
        "Filter", options=["all", "order_decision", "portfolio_audit"], key="history_filter"
    )
    view = runs if run_type == "all" else runs[runs["run_type"] == run_type]
    st.dataframe(view, hide_index=True, width="stretch")
    if view.empty:
        st.info("No runs of this type.")
        return
    options = view["run_id"].tolist()
    default = st.session_state.get("history_run")
    index = options.index(default) if default in options else 0
    selected = st.selectbox(
        "Inspect run",
        options=options,
        index=index,
        format_func=lambda value: (
            f"Run #{int(value)} · {view[view['run_id'] == value].iloc[0]['run_type']}"
        ),
        key="history_selected",
    )
    run = db.get_run(int(selected))
    st.subheader(f"Run #{run['run_id']} · {run['run_type']}")
    metric_grid(
        [
            ("Status", run["status"], None),
            ("Dataset", run["dataset_name"] or "—", None),
            ("Created", pd.Timestamp(run["created_at"]).strftime("%Y-%m-%d %H:%M"), None),
            ("Run hash", run["run_hash"], "Reproducibility key"),
        ]
    )
    if run["label"]:
        st.caption(f"Label: {run['label']}")
    if run["parent_run_id"]:
        st.caption(f"Replay of run #{run['parent_run_id']}")

    with st.expander("Parameters", expanded=False):
        st.json(run["parameters"], expanded=True)
    with st.expander("Summary", expanded=False):
        st.json(run["summary"], expanded=True)

    if run["run_type"] == "order_decision" and run["decision_record"]:
        record = run["decision_record"]
        st.subheader("Decision record")
        metric_grid(
            [
                ("Recommended", record.get("chosen_action", "—"), None),
                ("Status", record.get("status", "—"), None),
                ("Tolerance", f"{record.get('tolerance', 0):g} bp", None),
                (
                    "Worst-case regret",
                    f"{float(record.get('worst_case_regret', 0)):.2f} bps",
                    None,
                ),
            ]
        )
        st.json(record, expanded=False)
        losses = db.get_decision_losses(int(selected))
        with st.expander("Loss matrix", expanded=False):
            st.dataframe(losses, hide_index=True, width="stretch")
        st.download_button(
            "Download decision record",
            data=json.dumps(record, indent=2, default=str),
            file_name=f"decision_run_{selected}.json",
            mime="application/json",
        )
        if st.button("Replay this decision"):
            try:
                with st.spinner("Replaying from stored parameters..."):
                    replay = reproduce_order_run(db, int(selected))
                st.session_state["replay_result"] = replay
            except Exception as exc:
                st.error(f"Replay failed: {exc}")
        replay = st.session_state.get("replay_result")
        if replay is not None and replay.original_run_id == int(selected):
            if replay.matches:
                st.success(
                    f"Reproduced exactly. Run hash `{replay.replayed.run_hash}` matches "
                    f"the original. New run #{replay.replayed.run_id}."
                )
            else:
                st.error(
                    "Replay hash differs. Original "
                    f"`{replay.original_run_hash}` vs replay `{replay.replayed.run_hash}`."
                )

        others = runs[(runs["run_type"] == "order_decision") & (runs["run_id"] != selected)]
        if not others.empty:
            compare_id = st.selectbox(
                "Compare with another order run",
                options=[None] + others["run_id"].tolist(),
                format_func=lambda value: "—" if value is None else f"Run #{int(value)}",
                key="history_compare",
            )
            if compare_id is not None:
                other = db.get_run(int(compare_id))
                comparison = pd.DataFrame(
                    [
                        {
                            "field": key,
                            "this run": run["summary"].get(key),
                            "comparison": other["summary"].get(key),
                        }
                        for key in sorted(set(run["summary"]) | set(other["summary"]))
                    ]
                )
                st.dataframe(comparison, hide_index=True, width="stretch")
    elif run["run_type"] == "portfolio_audit":
        summary = run["summary"]
        rules = pd.DataFrame(summary.get("rules", []))
        if not rules.empty:
            st.subheader("Execution-rule comparison")
            st.dataframe(rules, hide_index=True, width="stretch")
        rebalances = db.get_implementation_rebalances(int(selected))
        if not rebalances.empty:
            with st.expander("Rebalance records", expanded=False):
                st.dataframe(rebalances, hide_index=True, width="stretch")
        trades = db.get_implementation_trades(int(selected))
        if not trades.empty:
            with st.expander("Child-order records", expanded=False):
                st.dataframe(trades, hide_index=True, width="stretch")
        st.download_button(
            "Download summary (JSON)",
            data=json.dumps(summary, indent=2, default=str),
            file_name=f"portfolio_run_{selected}.json",
            mime="application/json",
        )


# --------------------------------------------------------------------------- #
# Method
# --------------------------------------------------------------------------- #
def render_method() -> None:
    st.title("Method and boundaries")
    st.markdown(
        "Execution Lab treats the execution schedule as a **decision**, not a cost "
        "number. The cost model is not identified from daily data, so the app asks "
        "whether the schedule choice survives a declared credal set."
    )
    columns = st.columns(3)
    columns[0].markdown(
        "### 1 · Decide\n"
        "A finite menu of immediate, TWAP, VWAP, and POV schedules. A loss matrix "
        "over schedules × models. Point, minimax, minimax-regret, and dominant-set "
        "rules."
    )
    columns[1].markdown(
        "### 2 · Calibrate\n"
        "Realised daily-VWAP shortfalls on a later window. Raw normal, recalibrated "
        "normal, and split-conformal coverage. The empirical 95% CVaR multiplier can "
        "replace the normal risk price."
    )
    columns[2].markdown(
        "### 3 · Bridge\n"
        "Consume a target-weight history, build the trade list, and price every child "
        "order. Compare fixed 10 bps, immediate, VWAP, point, minimax-regret, and "
        "certified rules."
    )
    st.markdown("### Evidence tiers")
    st.table(
        pd.DataFrame(
            [
                ("Demonstration", "Synthetic panel, fixed seed", "Method works; not empirical."),
                (
                    "Local validation",
                    "Licensed snapshot, aggregate",
                    "Conditional on this sample and proxy.",
                ),
                ("Bridge", "Actual weight paths", "Implementation margin, not a portfolio gate."),
                ("Confirmatory", "Pre-registered, blind", "Not claimed."),
            ],
            columns=["Tier", "What it means", "What it supports"],
        )
    )
    st.markdown("### Honest limitations")
    st.markdown(
        "- The credal set is a judgment, not a confidence set.\n"
        "- The risk calibration is a daily execution-price proxy test, not a fill study.\n"
        "- The bridge is one snapshot; it is not a re-run of RobustFolio's eight-gate conjunction.\n"
        "- Daily OHLCV cannot identify queue position or intraday impact.\n"
        "- There is no live-trading, routing, or alpha claim."
    )
    st.markdown(
        "Full method: [docs/METHOD.md](https://github.com/kira-ml/execution-lab/blob/main/docs/METHOD.md) · "
        "Claims: [docs/CLAIMS.md](https://github.com/kira-ml/execution-lab/blob/main/docs/CLAIMS.md) · "
        "Limitations: [docs/LIMITATIONS.md](https://github.com/kira-ml/execution-lab/blob/main/docs/LIMITATIONS.md)"
    )


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    try:
        db = get_db()
    except Exception as exc:
        st.error("PostgreSQL is not available. Start the database and retry.")
        st.code(
            "python scripts/setup_local_postgres.py\n"
            "python scripts/init_db.py\n"
            "streamlit run app.py"
        )
        st.exception(exc)
        st.stop()

    st.sidebar.title("Execution Lab")
    st.sidebar.caption("Decision Reliability Console")
    try:
        info = db.server_info()
        host = str(info.get("host", "?")).split("/")[0]
        st.sidebar.success(
            f"PostgreSQL · {info.get('database', '?')} @ {host}:{info.get('port', '?')}"
        )
    except Exception:
        st.sidebar.warning("Database connected, but server info is unavailable.")

    st.sidebar.markdown("---")
    if "nav" not in st.session_state:
        st.session_state["nav"] = "Overview"
    if "_nav_target" in st.session_state:
        st.session_state["nav"] = st.session_state.pop("_nav_target")
    page = st.sidebar.radio("Workspace", PAGES, key="nav")
    st.sidebar.markdown("---")
    st.sidebar.caption(f"v{__version__} · research artifact\n\nNo live trading · no alpha claim")
    if st.sidebar.button("Clear cached data", width="stretch"):
        st.cache_data.clear()
        st.toast("Cache cleared.")

    if page == "Overview":
        render_overview(db)
    elif page == "Data":
        render_data(db)
    elif page == "Order Decision":
        render_order(db)
    elif page == "Portfolio Audit":
        render_portfolio(db)
    elif page == "Run History":
        render_history(db)
    else:
        render_method()


if __name__ == "__main__":
    main()
