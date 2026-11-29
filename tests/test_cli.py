from __future__ import annotations

import json

import pandas as pd

from execution_lab.cli import main
from execution_lab.data import make_synthetic_panel, save_panel_csv
from execution_lab.portfolio import month_end_dates


def test_simulate_cli(capsys):
    code = main(
        [
            "simulate",
            "--ticker",
            "TEST",
            "--shares",
            "100000",
            "--price",
            "100",
            "--adv",
            "1000000",
            "--sigma",
            "0.01",
            "--spread-bps",
            "4",
            "--schedule",
            "vwap",
            "--horizon",
            "5",
            "--k",
            "0.5",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["ticker"] == "TEST"
    assert payload["schedule"] == "vwap_5d"
    assert payload["expected_cost_bps"] > 0


def test_sensitivity_compare_cli(capsys):
    code = main(
        [
            "sensitivity",
            "--ticker",
            "TEST",
            "--shares",
            "100000",
            "--price",
            "100",
            "--adv",
            "1000000",
            "--sigma",
            "0.01",
            "--spread-bps",
            "4",
            "--compare",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "immediate" in output
    assert "vwap_5d" in output


def test_calibrate_cli(tmp_path, capsys):
    path = tmp_path / "obs.csv"
    pd.DataFrame(
        {
            "cost_bps": [5.0, 10.0, 20.0],
            "sigma_daily": [0.01, 0.01, 0.01],
            "participation": [0.01, 0.04, 0.16],
        }
    ).to_csv(path, index=False)
    code = main(["calibrate", "--observations", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["k"] == 0.5
    assert payload["n_observations"] == 3


def test_decide_cli(capsys):
    code = main(
        [
            "decide",
            "--ticker",
            "TEST",
            "--shares",
            "100000",
            "--price",
            "100",
            "--adv",
            "1000000",
            "--sigma",
            "0.01",
            "--spread-bps",
            "4",
            "--ambiguity",
            "core",
            "--certification-bps",
            "1",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["decision"]["scenarios"] == 9
    assert payload["decision"]["recommended"]
    assert len(payload["regret_bps"]) > 1
    assert payload["record"]["project"] == "execution-lab"
    assert payload["record"]["status"] in {"CERTIFIED", "AMBIGUOUS"}


def test_calibrate_risk_cli(tmp_path, capsys):
    panel = make_synthetic_panel(periods=220, start="2021-01-04")
    path = save_panel_csv(panel, tmp_path / "panel.csv")
    code = main(
        [
            "calibrate-risk",
            "--panel",
            str(path),
            "--horizons",
            "1",
            "--n-boot",
            "50",
            "--no-proxy-sensitivity",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "coverage" in output
    assert "model" in output


def test_audit_weights_cli(tmp_path, capsys):
    panel = make_synthetic_panel(periods=420, start="2022-01-03")
    panel_path = save_panel_csv(panel, tmp_path / "panel.csv")
    dates = month_end_dates(panel.close.index, panel.close.index[300], panel.close.index[-1])[:3]
    weights = pd.DataFrame(1.0 / len(panel.tickers), index=dates, columns=panel.tickers)
    weights.index.name = "date"
    weights_path = tmp_path / "weights.csv"
    weights.reset_index().to_csv(weights_path, index=False)
    code = main(
        [
            "audit-weights",
            "--panel",
            str(panel_path),
            "--weights",
            str(weights_path),
            "--aum",
            "10000000",
            "--rules",
            "fixed_10bps,point",
            "--ambiguity",
            "core",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "fixed_10bps" in output
    assert "point" in output
