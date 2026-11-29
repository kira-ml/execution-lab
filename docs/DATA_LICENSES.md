# Data Licenses and Provenance

## 1. Code and synthetic demo

The code and the synthetic demo panel are released under the MIT License. The
panel is generated deterministically by `scripts/make_demo_data.py` from
`execution_lab.data.make_synthetic_panel` with seed `20261108`. It contains no
vendor data. You may redistribute it with the repository.

## 2. Vendor market data

No raw vendor market data is included in this repository, its releases, or its
public demo. The `data/` directory contains only the synthetic demo panel. The
`results/` directory is generated and ignored by git.

If you use a licensed vendor snapshot:

- keep the raw snapshot outside the repository;
- convert it to the documented long-format CSV in a local or temporary path;
- do not commit the raw file, a parquet snapshot, or a derived series that
  reconstructs raw values;
- check the vendor's terms before publishing derived tables or figures.

The owner's local check on a Yahoo Finance ETF snapshot (via the sibling
`robustfolio` project) is recorded in [`REAL_DATA_CHECK.md`](REAL_DATA_CHECK.md)
and [`REAL_DATA_DECISION_CHECK.md`](REAL_DATA_DECISION_CHECK.md) as **aggregate**
results only. The snapshot itself is not redistributed.

### 2.1 Derived RobustFolio weight paths

The bridge consumes the actual RobustFolio B1/B3/M2 target-weight paths. Those
paths are derived from the licensed snapshot. They are not raw prices, but they
are portfolio positions; the project treats them as local data:

- the weight CSVs live in `results/bridge/` and are git-ignored;
- the public repository contains only aggregate bridge summaries, certification,
  and per-rebalance cost records;
- the export script (`scripts/export_robustfolio_weights.py`) documents how to
  regenerate them from the sibling snapshot;
- the audit script (`scripts/run_robustfolio_bridge.py`) documents how to
  regenerate the aggregate tables.

Do not commit the weight CSVs or the shortfall rows without checking the vendor's
terms.

### 2.2 Execution-risk calibration

The calibration uses daily OHLCV to compute realised VWAP shortfalls. The
shortfall rows are not committed; only aggregate coverage, width, regime, proxy,
and split tables are in `docs/real-data/`.

## 3. Spread proxy

The Corwin-Schultz estimator is implemented from the published formula. It is a
statistical proxy computed from high, low, and close prices. It is not a quote and
carries no vendor quote license.

## 4. Third-party references

- Almgren, Thum, Hauptmann, and Li (2005), *Direct estimation of equity market
  impact*.
- Corwin and Schultz (2012), *A simple way to estimate bid-ask spreads from daily
  high and low prices*.
- Perold (1988), *The implementation shortfall*.

These are cited for method, not redistributed.

## 5. What a user may publish

Safe to publish:

- the code and synthetic panel;
- aggregate cost tables and figures produced by the demo;
- the method and limitations;
- a description of a local data run without raw values.

Not safe without a license check:

- raw or snapshot prices and volumes;
- a derived series that reconstructs a vendor's raw values;
- intraday bars or order-book data from an unauthorized source.

When in doubt, publish the method and the aggregate result, not the data.
