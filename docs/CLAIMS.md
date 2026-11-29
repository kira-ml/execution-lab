# Claims and Evidence

This is the one-page claim card for Execution Lab v0.2.0. A claim is listed only
if the repository contains the artifact that supports it. The evidence tiers are
defined at the bottom; they are not interchangeable.

---

## 1. Claim card

| # | Claim | Evidence | Tier | What would falsify it | Limitation |
|---|---|---|---|---|---|
| C1 | For a 10%-of-ADV VNQ order on the synthetic panel, the point-optimal schedule (vwap_5d) is not certified at a 1 bp tolerance; its worst-case regret over the base credal set is 8.07 bps. | `decision_audit.csv`; `decision_regret.csv`; `fig_decision_regret.png` | Demonstration | A cost-model set in which one schedule dominates and the point rule is always optimal. | Synthetic panel; the credal set is a judgment; `k` is not identified. |
| C2 | The schedule choice changes with order size: immediate at 1–5% of ADV, vwap_5d at 10–20%, pov_5pct at 30%; the minimax-regret choice moves from vwap_3d to vwap_5d. | `decision_sizes.csv` | Demonstration | A size sweep in which the point and minimax-regret choices are constant. | One asset, one date, one menu; not a general size law. |
| C3 | The risk measure changes the decision: the standard-deviation penalty recommends vwap_5d; the calibrated 95% CVaR penalty recommends vwap_3d, and the point rule's worst-case regret rises from 8.07 to 34.82 bps. | `decision_audit.csv`; `risk_calibration_summary.json` | Demonstration | A risk-multiplier range in which the recommendation and certification are unchanged. | The CVaR multiplier is estimated on the same synthetic panel; the risk measure is a preference. |
| C4 | A ±20% perturbation of sigma, ADV, and spread does not change the recommended schedule in the demo, but no perturbation is certified at 1 bp; worst-case regret reaches 10.0 bps. | `decision_state_sensitivity.csv` | Demonstration | A perturbation grid in which the recommendation flips, or a grid in which every perturbation is certified. | The grid is coarse; the state error is not a credal set. |
| C5 | On the licensed 18-ETF panel, the raw normal timing-risk interval covers 84.8% at a nominal 90% (mid proxy), 83.4% (typical), and 79.7% (close); the standardised residual SD is 1.25 and excess kurtosis is 4.26. | `docs/real-data/risk_coverage.csv`; `docs/real-data/risk_proxy_sensitivity.csv`; `docs/real-data/risk_calibration_summary.json`; `docs/REAL_DATA_DECISION_CHECK.md` | Local validation | Coverage at or above nominal on the later window under any of the three proxies. | Single split; daily proxy; overlapping horizons; not fills. |
| C6 | The empirical 95% CVaR multiplier is 2.40–2.82 across the three proxies, against the normal 2.06; the conformal interval is tighter than the recalibrated normal interval and covers 89.1%–89.7% at 90%. | `docs/real-data/risk_proxy_sensitivity.csv`; `docs/REAL_DATA_DECISION_CHECK.md` | Local validation | A proxy or split in which the raw normal interval is calibrated and the empirical multiplier is not larger. | Proxy-dependent magnitude; conformal exchangeability is approximate. |
| C7 | On the actual RobustFolio B1/B3/M2 weight paths, the naive 10 bps assumption understates annual cost drag by about 2.1–2.3× for B3/M2 and 2.6× for B1. | `docs/real-data/robustfolio_bridge_summaries.csv`; `docs/PORTFOLIO_LINK.md` | Bridge | A bridge run on the same paths in which the implementation-aware cost drag is at or below 10 bps. | One snapshot; 250M AUM; cost charged after sizing; not a portfolio-gate replication. |
| C8 | The B1 < B3 < M2 ranking is stable across fixed 10 bps, immediate, VWAP 5d, point, minimax-regret, and certified execution rules. | `docs/real-data/robustfolio_bridge_summaries.csv` | Bridge | A rank change between the fixed rule and the recommended rule on the same paths. | This sample; the ranking can change with a different period, AUM, or universe. |
| C9 | The bridge's M2−B3 net-Sharpe gap is 0.101 under 10 bps and 0.104 under the recommended rule, both below RobustFolio's 0.20 materiality bar in this bridge. | `docs/real-data/robustfolio_bridge_summaries.csv` | Bridge | A bridge gap above the bar, or a gap that reverses sign under the recommended rule. | The bridge is not RobustFolio's eight-gate conjunction; the published gap is different. |
| C10 | The certification rate for child orders is 92–97% at a 1 bp tolerance on the bridge, while the mean worst-case regret is 3.8–6.8 bps and the 95th percentile is 15–17 bps. | `docs/real-data/robustfolio_bridge_certification.csv` | Bridge | A bridge run in which certification is low or regret is negligible. | The share and the mean describe different units; the tail is the decision-relevant part. |
| C11 | Execution Lab emits a portable decision record with action set, rule, ambiguity set, gate, tolerance, status, worst-case regret, evidence tier, and falsifier. | `src/execution_lab/decision_record.py`; `decision_record.json`; `tests/test_decision_record.py` | Engineering | A record that cannot round-trip or whose chosen action is not in the action set. | The other projects do not yet emit the schema. |

---

## 2. What is not claimed

- **No alpha.** The project does not generate or validate a return signal.
- **No live execution.** There is no broker, router, or order connection.
- **No fill prediction.** The risk calibration tests a scale against a daily
  proxy; it does not predict fills.
- **No full RobustFolio replication.** The bridge consumes the weight paths; it
  does not re-run the portfolio gate.
- **No confirmatory test.** The synthetic demo is a demonstration; the local
  checks are conditional validations on one snapshot.
- **No universal schedule.** The recommendation is conditional on the menu, the
  credal set, the tolerance, the risk preference, and the order.

---

## 3. Evidence tiers

| Tier | What it means | What it supports |
|---|---|---|
| **Demonstration** | Synthetic panel, fixed seed, method illustration. | The method works; the numbers are not empirical. |
| **Local validation** | Licensed snapshot, aggregate results, fixed split. | A conditional empirical statement about this sample and proxy. |
| **Bridge** | Actual weight paths from another project, aggregate results. | A conditional statement about the implementation margin of those paths. |
| **Confirmatory** | Pre-registered rule, blind sample. | Not claimed. |

The report and the README use these labels. A number without a tier is not a
claim.

---

## 4. How to audit a claim

1. Open the artifact named in the evidence column.
2. Check the tier. If it is a demonstration, do not read the number as empirical.
3. Check the limitation. If the limitation could reverse the claim, the claim is
   conditional.
4. Run the falsifier. If it succeeds, the claim is withdrawn or demoted.
5. Check the decision record. The `chosen_action` must be in the `action_set`,
   the `status` must match the gate, and the `tolerance` must be the one used.

The project's own review standard is: **a claim that cannot be falsified is not a
claim; a gate that cannot fail is not a gate.**
