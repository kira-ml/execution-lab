"""Command-line interface.

Examples
--------
Run the full synthetic demo::

    execution-lab demo --out results/demo

Price one order::

    execution-lab simulate --ticker VNQ --shares 250000 --price 90 \
        --adv 2000000 --sigma 0.014 --spread-bps 6 --schedule vwap --horizon 5

Fit the impact coefficient from observed execution costs::

    execution-lab calibrate --observations costs.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

import pandas as pd

from . import __version__
from .ambiguity import (
    BASE_AMBIGUITY,
    CORE_AMBIGUITY,
    STRESS_AMBIGUITY,
    audit_order,
)
from .bridge import audit_weight_history, load_weight_history
from .calibration import bootstrap_k, fit_k
from .config import (
    DEFAULT_PARTICIPATION_GRID,
    CostConfig,
    MarketConfig,
)
from .data import load_panel_csv
from .decision_record import from_audit
from .demo import DEFAULT_COST_MODELS, STRATEGIES, run_demo
from .portfolio import run_ranking_experiment
from .report import md_table
from .risk_calibration import (
    coverage_by_regime,
    coverage_table,
    proxy_sensitivity,
    realized_vwap_shortfalls,
    summarise_calibration,
)
from .schedules import make_schedule, schedule_candidates
from .simulator import compare_schedules, cost_curve, simulate_order


def _add_cost_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--k", type=float, default=0.5, help="impact coefficient")
    parser.add_argument("--commission-bps", type=float, default=0.5)
    parser.add_argument("--risk-aversion", type=float, default=0.05)
    parser.add_argument("--impact-mode", choices=("per_slice", "total"), default="per_slice")


def _config(args: argparse.Namespace) -> CostConfig:
    return CostConfig(
        commission_bps=args.commission_bps,
        impact_k=args.k,
        impact_mode=args.impact_mode,
        risk_aversion=args.risk_aversion,
    )


def _schedule(args: argparse.Namespace):
    if args.schedule == "immediate":
        return make_schedule("immediate")
    if args.schedule in {"twap", "vwap"}:
        return make_schedule(args.schedule, horizon_days=args.horizon)
    return make_schedule(
        "pov",
        order_shares=args.shares,
        adv_shares=args.adv,
        participation_rate=args.pov_rate,
    )


def _cmd_demo(args: argparse.Namespace) -> int:
    config = CostConfig(
        commission_bps=args.commission_bps,
        impact_k=args.k,
        impact_mode=args.impact_mode,
        risk_aversion=args.risk_aversion,
    )
    result = run_demo(
        out_dir=args.out,
        data_path=args.panel,
        seed=args.seed,
        start=args.start,
        end=args.end,
        aum=args.aum,
        force_data=args.force_data,
        config=config,
    )
    print(f"wrote {result['out_dir']}")
    print(f"report: {Path(result['out_dir']) / 'report.md'}")
    print(f"panel hash: {result['manifest']['panel_hash']}")
    ranking = result["ranking"]["table"]
    view = ranking[ranking["model"].isin(["gross", "fixed_10bps", "impact_vwap_5d"])]
    pivot = view.pivot(index="strategy", columns="model", values="sharpe")
    print("\nNet Sharpe (selected models):")
    print(md_table(pivot, floatfmt=".3f"))
    return 0


def _cmd_simulate(args: argparse.Namespace) -> int:
    config = _config(args)
    schedule = _schedule(args)
    result = simulate_order(
        ticker=args.ticker,
        shares=args.shares,
        price=args.price,
        adv_shares=args.adv,
        sigma_daily=args.sigma,
        spread_bps=args.spread_bps,
        schedule=schedule,
        config=config,
    )
    print(json.dumps(result.to_dict(), indent=2, default=str))
    if args.slices_out:
        path = Path(args.slices_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        result.slices.to_csv(path, index=False)
        print(f"\nslices: {path}", file=sys.stderr)
    return 0


def _cmd_sensitivity(args: argparse.Namespace) -> int:
    config = _config(args)
    if args.compare:
        schedules = schedule_candidates(args.shares, args.adv)
        table = compare_schedules(
            ticker=args.ticker,
            shares=args.shares,
            price=args.price,
            adv_shares=args.adv,
            sigma_daily=args.sigma,
            spread_bps=args.spread_bps,
            schedules=schedules,
            config=config,
        )
        if args.out:
            path = Path(args.out)
            path.parent.mkdir(parents=True, exist_ok=True)
            table.to_csv(path, index=False)
        print(
            md_table(
                table[
                    [
                        "schedule",
                        "participation",
                        "expected_cost_bps",
                        "timing_risk_bps",
                        "objective_bps",
                    ]
                ],
                floatfmt=".3f",
            )
        )
        return 0

    schedule = _schedule(args)
    table = cost_curve(
        ticker=args.ticker,
        price=args.price,
        adv_shares=args.adv,
        sigma_daily=args.sigma,
        spread_bps=args.spread_bps,
        participation_grid=args.participation,
        schedule=schedule,
        config=config,
    )
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(path, index=False)
    print(
        md_table(
            table[
                [
                    "target_participation",
                    "expected_cost_bps",
                    "timing_risk_bps",
                    "objective_bps",
                ]
            ],
            floatfmt=".3f",
        )
    )
    return 0


def _cmd_rank(args: argparse.Namespace) -> int:
    panel = load_panel_csv(args.panel)
    if args.start is None:
        start = panel.close.index[min(252, len(panel.close) - 2)]
    else:
        start = pd.Timestamp(args.start)
    end = pd.Timestamp(args.end) if args.end else panel.close.index[-1]
    config = CostConfig(
        commission_bps=args.commission_bps,
        impact_k=args.k,
        risk_aversion=args.risk_aversion,
    )
    result = run_ranking_experiment(
        panel,
        STRATEGIES,
        DEFAULT_COST_MODELS,
        start=start,
        end=end,
        portfolio_value=args.aum,
        market_config=MarketConfig(),
        config=config,
    )
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        result.table.to_csv(path, index=False)
    print(md_table(result.sharpes(), floatfmt=".3f"))
    return 0


def _cmd_calibrate(args: argparse.Namespace) -> int:
    frame = pd.read_csv(args.observations)
    columns = {c.lower(): c for c in frame.columns}
    needed = [args.cost_column, args.sigma_column, args.participation_column]
    missing = [c for c in needed if c not in columns]
    if missing:
        raise SystemExit(f"missing columns: {missing}")
    fit = fit_k(
        frame[columns[args.cost_column]],
        frame[columns[args.sigma_column]],
        frame[columns[args.participation_column]],
        exponent=args.exponent,
    )
    payload = fit.to_dict()
    if args.bootstrap and fit.n_observations >= 2:
        _, lo, hi = bootstrap_k(
            frame[columns[args.cost_column]],
            frame[columns[args.sigma_column]],
            frame[columns[args.participation_column]],
            exponent=args.exponent,
            n_boot=args.n_boot,
            seed=args.seed,
        )
        payload["bootstrap_95_low"] = lo
        payload["bootstrap_95_high"] = hi
    print(json.dumps(payload, indent=2))
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return 0


def _ambiguity(name: str):
    mapping = {
        "core": CORE_AMBIGUITY,
        "base": BASE_AMBIGUITY,
        "stress": STRESS_AMBIGUITY,
    }
    if name not in mapping:
        raise SystemExit(f"unknown ambiguity set: {name}")
    return mapping[name]


def _cmd_decide(args: argparse.Namespace) -> int:
    ambiguity = _ambiguity(args.ambiguity)
    config = _config(args)
    schedules = schedule_candidates(args.shares, args.adv)
    audit = audit_order(
        schedules,
        shares=args.shares,
        price=args.price,
        adv_shares=args.adv,
        sigma_daily=args.sigma,
        spread_bps=args.spread_bps,
        ambiguity=ambiguity,
        risk_aversion=args.risk_aversion,
        certification_tolerance_bps=args.certification_bps,
        config=config,
    )
    regret = audit.table.worst_case_regret().sort_values()
    record = from_audit(
        audit,
        decision_id=f"{args.ticker}-{args.shares:g}-{args.spread_bps:g}",
        as_of=args.as_of,
        ambiguity_label=args.ambiguity,
        evidence_tier="demonstration",
    )
    payload = {
        "decision": audit.summary(),
        "record": record.to_dict(),
        "risk_aversion": args.risk_aversion,
        "certification_tolerance_bps": args.certification_bps,
        "ambiguity_set": args.ambiguity,
        "regret_bps": {name: float(value) for name, value in regret.items()},
        "optimal_by_scenario": audit.table.optimal_table().to_dict(orient="records"),
    }
    print(json.dumps(payload, indent=2, default=str))
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
        print(f"\nwrote {path}", file=sys.stderr)
    if args.table:
        print("\nWorst-case regret by schedule:\n")
        print(
            md_table(
                regret.rename_axis("schedule").reset_index(name="worst_case_regret_bps"),
                floatfmt=".3f",
            )
        )
        print("\nOptimal schedule by scenario:\n")
        print(md_table(audit.table.optimal_table(), floatfmt=".2f", max_rows=60))
    return 0


def _cmd_calibrate_risk(args: argparse.Namespace) -> int:
    panel = load_panel_csv(args.panel)
    frame = realized_vwap_shortfalls(
        panel,
        horizons=tuple(int(h) for h in args.horizons),
        sigma_window=args.sigma_window,
        price_proxy=args.price_proxy,
    )
    summary = summarise_calibration(
        frame,
        calibration_fraction=args.calibration_fraction,
        n_boot=args.n_boot,
    )
    coverage = coverage_table(
        frame,
        levels=(0.5, 0.8, 0.9, 0.95),
        calibration_fraction=args.calibration_fraction,
        n_boot=args.n_boot,
    )
    regime = coverage_by_regime(
        frame,
        level=0.9,
        calibration_fraction=args.calibration_fraction,
    )
    proxy = (
        proxy_sensitivity(
            panel,
            horizons=tuple(int(h) for h in args.horizons),
            sigma_window=args.sigma_window,
            calibration_fraction=args.calibration_fraction,
            n_boot=max(100, args.n_boot // 2),
        )
        if args.proxy_sensitivity
        else None
    )
    print(md_table(coverage, floatfmt=".3f"))
    print("\nRisk calibration summary:\n")
    print(json.dumps(summary.to_dict(), indent=2))
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        frame.to_csv(out / "shortfalls.csv", index=False)
        coverage.to_csv(out / "coverage.csv", index=False)
        regime.to_csv(out / "coverage_by_regime.csv", index=False)
        if proxy is not None:
            proxy.to_csv(out / "proxy_sensitivity.csv", index=False)
        (out / "summary.json").write_text(
            json.dumps(summary.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        print(f"\nwrote {out}", file=sys.stderr)
    return 0


def _cmd_audit_weights(args: argparse.Namespace) -> int:
    panel = load_panel_csv(args.panel)
    weights = load_weight_history(args.weights)
    rules = tuple(part.strip() for part in args.rules.split(",") if part.strip())
    audit = audit_weight_history(
        panel,
        weights,
        initial_value=args.aum,
        rules=rules,
        ambiguity=_ambiguity(args.ambiguity),
        risk_aversion=args.risk_aversion,
        certification_tolerance_bps=args.certification_bps,
        charge=args.charge,
        end=args.end,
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
            "total_cost",
        ]
    ]
    print(md_table(view, floatfmt=".4f"))
    print("\nCertification of the recommended rule:\n")
    certified = audit.records[audit.records["rule"] == "certified"]
    certification = pd.DataFrame(
        [
            {
                "certified_share": float(certified["certified_share"].mean()),
                "mean_max_regret_bps": float(certified["max_regret_bps"].mean()),
                "p95_max_regret_bps": float(certified["max_regret_bps"].quantile(0.95)),
                "n_rebalances": int(len(certified)),
            }
        ]
    )
    print(md_table(certification, floatfmt=".3f"))
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        audit.summaries.to_csv(out / "summaries.csv", index=False)
        audit.records.to_csv(out / "records.csv", index=False)
        audit.trades.to_csv(out / "trades.csv", index=False)
        certification.to_csv(out / "certification.csv", index=False)
        print(f"\nwrote {out}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="execution-lab",
        description="Transparent execution-cost and market-impact laboratory.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo = subparsers.add_parser("demo", help="run the full synthetic demo")
    demo.add_argument("--out", default="results/demo")
    demo.add_argument("--panel", default=None, help="optional long-format CSV panel")
    demo.add_argument("--seed", type=int, default=20261108)
    demo.add_argument("--start", default=None)
    demo.add_argument("--end", default=None)
    demo.add_argument("--aum", type=float, default=250e6)
    demo.add_argument("--force-data", action="store_true")
    _add_cost_args(demo)
    demo.set_defaults(func=_cmd_demo)

    simulate = subparsers.add_parser("simulate", help="price one parent order")
    simulate.add_argument("--ticker", default="ASSET")
    simulate.add_argument("--shares", type=float, required=True)
    simulate.add_argument("--price", type=float, required=True)
    simulate.add_argument("--adv", type=float, required=True, help="average daily volume in shares")
    simulate.add_argument("--sigma", type=float, required=True, help="daily return volatility")
    simulate.add_argument("--spread-bps", type=float, required=True)
    simulate.add_argument(
        "--schedule", choices=("immediate", "twap", "vwap", "pov"), default="vwap"
    )
    simulate.add_argument("--horizon", type=int, default=5)
    simulate.add_argument("--pov-rate", type=float, default=0.10)
    simulate.add_argument("--slices-out", default=None)
    _add_cost_args(simulate)
    simulate.set_defaults(func=_cmd_simulate)

    sensitivity = subparsers.add_parser("sensitivity", help="cost curve or schedule comparison")
    sensitivity.add_argument("--ticker", default="ASSET")
    sensitivity.add_argument("--shares", type=float, required=True)
    sensitivity.add_argument("--price", type=float, required=True)
    sensitivity.add_argument("--adv", type=float, required=True)
    sensitivity.add_argument("--sigma", type=float, required=True)
    sensitivity.add_argument("--spread-bps", type=float, required=True)
    sensitivity.add_argument(
        "--schedule", choices=("immediate", "twap", "vwap", "pov"), default="vwap"
    )
    sensitivity.add_argument("--horizon", type=int, default=5)
    sensitivity.add_argument("--pov-rate", type=float, default=0.10)
    sensitivity.add_argument("--compare", action="store_true", help="compare the schedule menu")
    sensitivity.add_argument(
        "--participation",
        type=float,
        nargs="+",
        default=list(DEFAULT_PARTICIPATION_GRID),
    )
    sensitivity.add_argument("--out", default=None)
    _add_cost_args(sensitivity)
    sensitivity.set_defaults(func=_cmd_sensitivity)

    rank = subparsers.add_parser("rank", help="run the strategy-ranking experiment")
    rank.add_argument("--panel", required=True, help="long-format CSV panel")
    rank.add_argument("--start", default=None)
    rank.add_argument("--end", default=None)
    rank.add_argument("--aum", type=float, default=250e6)
    rank.add_argument("--out", default=None)
    _add_cost_args(rank)
    rank.set_defaults(func=_cmd_rank)

    calibrate = subparsers.add_parser("calibrate", help="fit the impact coefficient")
    calibrate.add_argument("--observations", required=True)
    calibrate.add_argument("--cost-column", default="cost_bps")
    calibrate.add_argument("--sigma-column", default="sigma_daily")
    calibrate.add_argument("--participation-column", default="participation")
    calibrate.add_argument("--exponent", type=float, default=0.5)
    calibrate.add_argument("--bootstrap", action="store_true")
    calibrate.add_argument("--n-boot", type=int, default=1000)
    calibrate.add_argument("--seed", type=int, default=20261108)
    calibrate.add_argument("--out", default=None)
    calibrate.set_defaults(func=_cmd_calibrate)

    decide = subparsers.add_parser(
        "decide", help="audit one order's schedule choice under cost-model ambiguity"
    )
    decide.add_argument("--ticker", default="ASSET")
    decide.add_argument("--shares", type=float, required=True)
    decide.add_argument("--price", type=float, required=True)
    decide.add_argument("--adv", type=float, required=True)
    decide.add_argument("--sigma", type=float, required=True)
    decide.add_argument("--spread-bps", type=float, required=True)
    decide.add_argument("--ambiguity", choices=("core", "base", "stress"), default="base")
    decide.add_argument("--certification-bps", type=float, default=1.0)
    decide.add_argument("--as-of", default="unspecified")
    decide.add_argument("--table", action="store_true", help="print the scenario tables")
    decide.add_argument("--out", default=None)
    _add_cost_args(decide)
    decide.set_defaults(func=_cmd_decide)

    calibrate_risk = subparsers.add_parser(
        "calibrate-risk",
        help="test the timing-risk model against realised VWAP shortfalls",
    )
    calibrate_risk.add_argument("--panel", required=True, help="long-format CSV panel")
    calibrate_risk.add_argument("--horizons", type=int, nargs="+", default=[1, 3, 5])
    calibrate_risk.add_argument("--sigma-window", type=int, default=20)
    calibrate_risk.add_argument("--price-proxy", choices=("mid", "typical", "close"), default="mid")
    calibrate_risk.add_argument("--calibration-fraction", type=float, default=0.6)
    calibrate_risk.add_argument("--n-boot", type=int, default=300)
    calibrate_risk.add_argument(
        "--no-proxy-sensitivity", dest="proxy_sensitivity", action="store_false"
    )
    calibrate_risk.set_defaults(proxy_sensitivity=True)
    calibrate_risk.add_argument("--out", default=None)
    calibrate_risk.set_defaults(func=_cmd_calibrate_risk)

    audit_weights = subparsers.add_parser(
        "audit-weights",
        help="audit a target-weight history's implementation decisions",
    )
    audit_weights.add_argument("--panel", required=True, help="long-format CSV panel")
    audit_weights.add_argument("--weights", required=True, help="wide or long weight CSV")
    audit_weights.add_argument("--aum", type=float, default=250e6)
    audit_weights.add_argument("--end", default=None)
    audit_weights.add_argument(
        "--rules",
        default="fixed_10bps,point,minimax_regret,certified",
        help="comma-separated execution rules",
    )
    audit_weights.add_argument("--ambiguity", choices=("core", "base", "stress"), default="base")
    audit_weights.add_argument("--risk-aversion", type=float, default=0.05)
    audit_weights.add_argument("--certification-bps", type=float, default=1.0)
    audit_weights.add_argument(
        "--charge", choices=("expected", "risk_adjusted"), default="expected"
    )
    audit_weights.add_argument("--out", default=None)
    audit_weights.set_defaults(func=_cmd_audit_weights)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
