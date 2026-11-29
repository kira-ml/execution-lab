# Method — Execution & Market-Impact Lab

This document is the model contract. It states the equations, the units, the
point-in-time rules, and what the model deliberately does not do. If the code and
this document disagree, the code is wrong.

---

## 1. Notation

| Symbol | Meaning | Units |
|---|---|---|
| `Q` | Parent order size (absolute shares) | shares |
| `P` | Arrival price | currency / share |
| `N = QP` | Parent order notional | currency |
| `V` | Average daily volume (ADV) | shares / day |
| `σ` | Daily return volatility | return / day |
| `s` | Quoted bid-ask spread | bps |
| `k` | Impact coefficient | dimensionless |
| `x_i` | Fraction of the parent order in slice `i` | dimensionless, Σx = 1 |
| `v_i` | Volume available in slice `i`, in ADV-days | ADV-days |
| `t_i` | Slice midpoint time from arrival | trading days |
| `p_i` | Participation of slice `i` | fraction of slice volume |

All costs are reported in basis points of the parent notional unless the name
says dollars. One basis point is `1e-4` in return units.

---

## 2. Point-in-time rules

For a rebalance at date `d`:

1. Target weights use prices through the **previous trading day** `d-1`.
2. The execution price is the close of `d`.
3. ADV, volatility, and spread are measured through `d-1`, so the execution
   day's volume is not used to size the order.
4. The gross return path is close-to-close.
5. Costs are deducted in dollars on `d` and compound thereafter.

`compute_market_state(panel, asof)` slices the panel first and computes second.
A test asserts that calling it on the full panel and on a panel truncated at
`asof` returns identical values.

The one deliberate exception is the single-order illustration in the demo: it
prices an order at the final panel date using that day's observed state. It is an
ex-post illustration, not a backtest and not a tradable signal.

---

## 3. Cost decomposition

```
expected_cost_bps = s/2 + commission_bps + impact_bps
expected_cost      = expected_cost_bps / 1e4 · N
```

The half-spread is the cost of crossing the quoted spread. The commission is a
flat bps fee. Impact is the square-root model below. The decomposition is
additive by construction, and a test checks that the slice costs sum to the
parent cost.

### Why half-spread, not the full spread

A marketable order pays roughly half the quoted spread to cross; the other half
is the compensation to the resting side. Using the full spread would double-count
the cost for a one-way order. If the order is patient and posts, the sign could
reverse; the model does not simulate limit orders.

---

## 4. Spread proxy

If the panel supplies `spread_bps`, it is treated as an observed quoted spread,
winsorised to the configured floor and cap, and a trailing median is used. If it
does not, the Corwin-Schultz (2012) high-low estimator is computed:

```
H_t, L_t              daily high and low
h_t = ln(H_t / L_t)

β  = h_t² + h_{t+1}²
γ  = [ln(max(H_t, H_{t+1}) / min(L_t, L_{t+1}))]²
α  = (√(2β) − √β) / (3 − 2√2) − √(γ / (3 − 2√2))
S  = 2(e^α − 1) / (1 + e^α)
```

Negative `S` values are set to NaN rather than zero: a negative estimate means
the estimator is outside its assumptions, not that the spread is zero. The
trailing median is taken over `spread_window` days, then floored and capped.

This is a daily-data proxy. It is not a quote, and it cannot separate spread from
news-driven range on a given day.

`MarketConfig.spread_multiplier` scales the proxy before the floor and cap. It is
a robustness knob, not a calibration: the real-data check reruns the ranking at
0.5x, 0.75x, 1x, 1.5x, and 2x the proxy to see whether a conclusion survives a
different spread assumption. If a quoted-spread series is available, it should be
supplied through the panel's `spread_bps` column instead.

---

## 5. Impact model

For each slice:

```
participation_i = Q · x_i / (V · v_i)
impact_i        = k · σ_bps · participation_i^exponent
impact_total    = Σ x_i · impact_i
```

where `σ_bps = σ · 1e4`. The default exponent is `0.5` (square-root law); `1.0`
is available as a linear falsification case.

Two modes:

- **`per_slice` (default):** impact is computed slice by slice. A schedule that
  trades more in a high-volume slice has lower impact. This is the economically
  meaningful mode.
- **`total`:** impact is computed once on the total order using
  `Q / (V · Σv_i)`, so schedules with the same horizon have the same impact and
  differ only in timing risk. This is a sensitivity case, not the primary model.

### The coefficient is not identified

Daily OHLCV cannot identify `k`. The demo therefore reports:

- a grid `k ∈ {0.1, 0.25, 0.5, 1.0, 2.0}`;
- a break-even `k` at which a strategy's net Sharpe equals its fixed-10bps
  Sharpe or zero;
- an implied `k` for any observed cost, if the user has execution data.

A point estimate of `k` from this dataset would be false precision. The range is
the result.

---

## 6. Schedules

A schedule is a vector of slices, each with `(x_i, v_i, t_i)`.

### Immediate

```
x = [1], v = [1], t = [0]
```

Impact is paid on the full order against one day's volume. Timing risk is zero
relative to arrival by construction.

### TWAP

Equal shares per time bin:

```
x_i = 1 / (D · B)
v_i = profile_b
t_i = d + (b + 0.5) / B
```

for day `d = 0..D-1` and bin `b = 0..B-1`, where `profile` is a U-shaped
intraday volume profile summing to one. Because `x` is uniform but `v` is not,
TWAP over-participates in quiet periods and has higher impact than VWAP at the
same horizon.

### VWAP

Shares proportional to expected volume:

```
x_i = w_d · profile_b
v_i = w_d · D · profile_b
t_i = d + (b + 0.5) / B
```

where `w_d` are day weights summing to one. Then:

```
participation_i = Q · x_i / (V · v_i) = Q / (V · D)
```

constant across every slice. That is the defining property of VWAP and the reason
it is impact-efficient for a fixed horizon under a concave impact model.

### POV

Given a target participation rate `p`:

```
D = ceil(Q / (p · V))
```

The schedule is VWAP over `D` days. The achieved rate is `Q / (V · D) ≤ p`.
If `D` exceeds `max_days`, the horizon is capped and the achieved rate is higher
than requested; the metadata records `capped=True`, `required_days`, and both
rates. A POV rate above the order's participation collapses to one day and is
identical to VWAP 1d; the menu de-duplicates it rather than counting the same
schedule twice.

### The menu

The comparison menu is pre-declared, not optimised over a large grid:

```
immediate
twap_{1,3,5}d
vwap_{1,3,5}d
pov_{5,10,20}pct
```

with 8 intraday bins. This keeps the multiple-testing problem small and the
comparison interpretable.

---

## 7. Timing risk

For slice fractions `x` and midpoint times `t` in trading days, the
implementation shortfall under a zero-drift random walk has variance:

```
Var = σ² · x' M x,    M_ij = min(t_i, t_j)
timing_risk_bps = σ_bps · sqrt(x' M x)
```

The dollar risk is `timing_risk_bps / 1e4 · N`. Immediate execution has all
`t_i = 0`, so `M = 0` and the risk is exactly zero. A 1-day VWAP has
`x' M x ≈ 1/3`; a 5-day VWAP has `≈ 5/3`, so the risk grows with the square root
of the horizon.

This is a risk measure, not an expected cost. It is never added to expected cost
unless the schedule objective explicitly does so.

Under a normal approximation:

```
95% cost = expected_cost + 1.6449 · timing_risk
95% CVaR = expected_cost + 2.0627 · timing_risk
```

The normal approximation is a reporting comparator, not a claim about the tail.
On the licensed panel the raw normal interval covers 84.8% at nominal 90% (mid
proxy), and the empirical 95% CVaR multiplier is 2.40–2.82 versus the normal
2.06. §15 tests this; §14.2 uses the calibrated multiplier in the decision.

---

## 8. Schedule objective and frontier

The default objective is:

```
objective = expected_cost_bps + λ · q · timing_risk_bps
```

`λ` is a preference, not a measured constant. `q` is the risk multiplier: `1`
for a standard-deviation penalty, `2.0627` for a normal 95% CVaR, or the
calibrated empirical multiplier from §16. The demo uses `λ = 0.05`, `q = 1` for
the standard-deviation audit, and the calibrated `q` for the CVaR audit. It
reports the frontier over:

```
λ ∈ {0, 0.01, 0.05, 0.1, 0.25, 0.5, 1.0}
```

At `λ = 0` the cheapest expected-cost schedule wins. At high `λ` immediate
execution wins because its timing risk is zero. The switch point is an output,
not an assumption.

This is a **mean-risk score**, not an expected utility. The two terms are in the
same units, the preference is explicit, and the frontier shows what the
preference buys. No claim is made that `λ` is a von Neumann–Morgenstern
coefficient.

---

## 9. Portfolio integration

A target-weight strategy produces weights `w_t`. At each rebalance:

```
PV_pre       = cash + Σ shares_i · price_i
current_i    = shares_i · price_i / PV_pre
target_i     = w_i
target_shares_i = w_i · PV_pre / price_i
trade_i      = target_shares_i − shares_i
```

The first rebalance is funded from cash. The backtest is buy-and-hold between
rebalances: shares are constant, cash is zero after the first rebalance, and the
portfolio value is `Σ shares_i · price_i`. There is no forced liquidation at the
end.

Costs are deducted in dollars on the rebalance date:

```
net_PV_t = net_PV_{t−1} · (1 + gross_return_t) − cost_t
```

This compounds the net path rather than subtracting a constant bps drag. The
gross path is scale-free; only the cost depends on AUM.

### Cost models

| Name | Definition |
|---|---|
| `gross` | zero |
| `fixed_10bps` | 10 bps × trade notional |
| `spread_plus_fee` | half-spread + commission |
| `impact_*` | schedule-specific square-root impact |
| `impact_optimal` | min objective over the pre-declared menu, per trade |

Every model sees the same trade list and the same gross path. That is what makes
the ranking comparison fair.

---

## 10. Ranking experiment

For each strategy and cost model, report:

- annualised net return and volatility;
- net Sharpe (risk-free rate zero);
- maximum drawdown;
- one-way annualised turnover;
- annualised cost drag in bps;
- average cost per traded notional in bps;
- rank by net Sharpe.

`rank_change_vs_gross = rank_model − rank_gross`; positive means worse.

A rank change requires the **cost difference** between two strategies to exceed
their **gross Sharpe gap**. If the gap is larger, the ranking is stable even when
costs are material. The report says which case occurred rather than forcing a
rank flip.

---

## 11. Break-even `k` and capacity

Because impact is linear in `k` for a fixed schedule:

```
cost_t(k) = cost0_t + k · cost1_t
```

The demo runs the backtest once, extracts `cost0` and `cost1` per rebalance, and
evaluates net Sharpe at any `k` analytically. `break_even_k` bisects for the `k`
at which net Sharpe equals a target (the fixed-10bps Sharpe or zero). The bracket
is `[0, 10]`; a target outside it is reported as `None`.

The AUM sensitivity reruns the backtest at each AUM and reports net Sharpe and
rank. The zero-crossing AUM is a linear interpolation between grid points, not a
capacity estimate.

---

## 12. Calibration

If observed execution costs are available:

```
cost_bps = k · σ_bps · participation^exponent + error
```

Fit `k` by OLS through the origin, report the standard error and a percentile
bootstrap interval. With one observation, report the implied `k` and say it is an
assumption, not a calibration. With no observations, report the sensitivity
range.

---

## 13. Validation that could fail

The tests are designed to fail if the model is internally inconsistent:

- slice costs sum to the parent cost;
- slice shares sum to the parent order;
- immediate timing risk is exactly zero;
- longer horizons have higher timing risk;
- VWAP has lower impact than TWAP at the same horizon;
- spreading reduces impact under `per_slice`;
- total mode is schedule-independent for the same horizon;
- larger orders, higher volatility, and larger `k` do not reduce impact;
- the analytic `k` decomposition matches a direct cost run;
- point-in-time state on a truncated panel equals the full-panel state.

What the tests cannot establish is external validity: that the model predicts
real fills. That requires execution data and an out-of-sample calibration.

---

## 14. Decision under cost-model ambiguity

### 14.1 Credal set

The cost model is a tuple

```
θ = (k, spread multiplier, impact exponent).
```

The ambiguity set `Θ` is a finite Cartesian product of declared values. It is a
**credal set**, not a probability distribution: no likelihood is assigned to a
model, and no coverage statement is made over models. The endpoints are
judgments and are reported as such.

Three nested sets are used:

```
core:    k ∈ {0.25, 0.5, 1.0}, spread ∈ {0.75, 1.0, 1.5}, exponent = 0.5
base:    k ∈ {0.1, 0.25, 0.5, 1.0, 2.0}, spread ∈ {0.5, 0.75, 1.0, 1.5, 2.0}, exponent = 0.5
stress:  base plus exponent ∈ {0.5, 1.0}
```

The `k` range is comparable only within one exponent. The stress set is a
collection of model families, not a continuous parameter space.

### 14.2 Loss matrix

For every schedule `a` and model `θ`, compute

```
L(a, θ) = expected_cost(a, θ) + λ · q · timing_risk(a, θ),
```

with the cost and risk terms from §5 and §7. The result is a matrix
`L ∈ R^{|A| × |Θ|}`. The reference model `θ̂` is `k = 0.5`, spread multiplier
`1`, exponent `0.5`.

### 14.3 Decision rules

- **Point:** `a_point = argmin_a L(a, θ̂)`.
- **Minimax:** `a_minimax = argmin_a max_θ L(a, θ)`.
- **Minimax regret:** with
  `R(a, θ) = L(a, θ) − min_b L(b, θ)`,
  `a_regret = argmin_a max_θ R(a, θ)`.
- **Dominant set:** `D = {a : L(a, θ) = min_b L(b, θ) for all θ}` up to a
  numerical tolerance.

The recommended schedule is the first element of `D` if `D` is non-empty;
otherwise it is `a_regret`. Ties are broken by schedule name, not by menu order,
so a reordered menu cannot change the label.

### 14.4 Certification gate

The gate has two independent notions:

```
certified = (D non-empty) or (max_θ R(a_recommended, θ) ≤ τ).
```

The first is **dominance**; the second is **regret certification**. The tolerance
`τ` is a decision parameter, not a significance level. The audit reports both
the label and the worst-case regret, so a reader can apply a different `τ`
without re-running the model.

If the true model `θ*` is in the declared set `Θ`, then

```
R(a_recommended, θ*) ≤ max_θ R(a_recommended, θ) ≤ τ
```

whenever the regret gate passes. This is a **conditional guarantee**: it is only
as credible as the claim that `θ* ∈ Θ`. The lab does not claim that the declared
set contains the true model; it claims that the decision is robust over the
declared set. That distinction is the reason the set is reported explicitly.

### 14.5 State-estimation fragility

The credal set covers the cost model, not the market-state estimate. The lab
separately perturbs `σ`, `ADV`, and the spread proxy by multiplicative factors
and re-runs the audit. The output is the share of perturbations in which the
point and recommended schedules change, the certification rate, and the
worst-case regret. This is a different axis of uncertainty and is not folded
into `Θ`, because a state perturbation is not a defensible *model*; it is an
estimation error.

### 14.6 Preference sensitivity

`λ` is not part of `Θ`. The audit is repeated over a pre-declared preference
grid, and the report shows where the recommendation and certification change.
A decision that is certified at one preference and ambiguous at another is a
conditional decision, not a universal one.

---

## 15. Risk calibration

### 15.1 Realised shortfall

For arrival date `t`, horizon `h`, and ticker `i`, let `P_t` be the arrival
close. The execution price is the volume-weighted average of a within-day price
proxy over the next `h` trading days:

```
E_{t,h} = Σ_{j=1}^{h} V_{t+j} · X_{t+j} / Σ_{j=1}^{h} V_{t+j},
```

where `X` is the mid price `(H+L)/2` by default. The realised shortfall is

```
y_{t,h} = (E_{t,h} / P_t − 1) · 1e4   (bps, buy side).
```

The benchmark is ex post: it uses the volume that was realised after the arrival
decision. It is a validation proxy, not a tradable schedule.

### 15.2 Predicted risk

For the daily-VWAP schedule with equal day weights, the predicted standard
deviation is

```
ŝ_{t,h} = σ_t · 1e4 · sqrt(x' M x),
```

with `x_i = 1/h`, `t_i = i − 0.5`, and `M_ij = min(t_i, t_j)`. `σ_t` is the
trailing 20-day return standard deviation through the arrival close.

The standardised residual is

```
z_{t,h} = y_{t,h} / ŝ_{t,h}.
```

### 15.3 Chronological split

Sort the distinct dates and cut at a fraction `f` (default 0.6). All tickers and
horizons on a date go to the same side. Splitting by row would leak the same
date into both windows.

### 15.4 Intervals

Let `m = median(z_cal)` and `s = sd(z_cal)`.

```
normal:     m ± z_{1−α/2} · s
conformal:  m ± Q,   Q = the ⌈(n+1)(1−α)⌉-th smallest |z_cal − m|
```

The conformal interval has finite-sample marginal coverage under exchangeability
of the standardised residuals. Financial time series are not exchangeable, so
the guarantee is an approximation and the empirical coverage is measured on the
later window. The block bootstrap resamples dates, not rows, and the report says
that overlapping horizons remain dependent.

### 15.5 Tail multiplier

The decision layer uses a single risk multiplier `q`. The empirical 95% CVaR
multiplier is

```
q = mean(z_cal | z_cal ≥ quantile_{0.95}(z_cal)).
```

For a standard normal, `q ≈ 2.06`. A larger `q` means the normal tail is too
thin. The multiplier is computed on the calibration window and applied to the
test window; the report also shows the multiplier by horizon and the coverage
under different calibration fractions.

### 15.6 What is and is not calibrated

The calibration tests the **risk scale**, not the expected cost. The mean
shortfall contains drift, spread, and impact; daily data cannot separate them.
The expected-cost model remains unidentified. A calibrated `q` does not make the
impact coefficient identified; it makes the risk price less arbitrary.

---

## 16. Portfolio bridge

### 16.1 Input

A wide `date × ticker` target-weight frame, or a long `date,ticker,weight` frame.
Weights are non-negative and sum to one on every date. A weight within `1e-10`
of zero is treated as numerical zero; a real short position is rejected.

### 16.2 Timing

The weight date is the decision date. Execution is the **next** trading day's
close. This one-day lag makes it impossible for the execution close to have
informed the weight. ADV, volatility, and spread are measured through the
previous trading day.

### 16.3 Gross path and trade list

At each rebalance `d`:

```
PV_pre          = cash + Σ shares_i · P_i(d)
current_i       = shares_i · P_i(d) / PV_pre
target_shares_i = w_i · PV_pre / P_i(d)
trade_i         = target_shares_i − shares_i
```

The first rebalance is funded from cash. The gross path holds the target shares
between rebalances. The trade list is built once and reused across execution
rules, so the comparison isolates the execution decision.

### 16.4 Cost rules

For each child order, the bridge computes:

- `fixed_10bps`: `10 bps × notional`;
- `immediate` / `vwap_5d`: the expected cost of the fixed schedule;
- `point`: the reference-model schedule from the audit;
- `minimax_regret`: the minimax-regret schedule;
- `certified`: the dominant schedule if one exists, otherwise minimax regret.

The primary accounting charges **expected cost** only. The risk multiplier
affects the schedule choice, not the cash cost. A `risk_adjusted` charge is
available as a conservative sensitivity; it is not the primary net return.

`risk_multiplier` may be a scalar or a date-indexed `pandas.Series`. For a
Series, each rebalance uses the most recent value at or before its execution date.
An expanding calibration therefore enters the decision without using later data.

### 16.5 Net path

The net path compounds the gross return and deducts the cost on each rebalance:

```
net_PV_t = net_PV_{t−1} · (1 + gross_return_t) − cost_t.
```

The first point is `gross_PV_0 − cost_0`. The audit period is the weight history
plus one typical rebalance interval after the last weight date; holding the last
weights to the end of a much longer price panel would dilute the cost drag.

### 16.6 Implementation margin

For each rule, report net Sharpe, annual return, maximum drawdown, one-way
turnover, annualised cost drag, average cost per traded notional, and the
certification share. The **implementation margin** is the difference between the
naive 10 bps path and the recommended path. The **decision margin** is the gap
between the top two strategies under the same rule. The two are different:
a ranking can be stable while the cost level is wrong by a factor of two.

---

## 17. Validation that could fail (v0.2.0)

The v0.1.0 tests are retained. The decision layer adds:

- the loss table matches `simulate_order` at the reference model;
- minimax regret is never worse than point regret over the same set;
- a dominant schedule is certified and all rules agree;
- the certification tolerance creates the expected tie;
- `spread_multiplier` is clipped before the cost is computed;
- the risk prediction at date `t` is unchanged when future prices are perturbed;
- conformal coverage is near nominal on Gaussian data and tighter than a
  fat-tailed normal recalibration;
- the bridge executes strictly after the weight date;
- the bridge charges cost and the net path is below the gross path;
- the decision record round-trips and rejects an invalid action/status/tier.

The falsifiers for the claims are listed in
[`DECISION_RELIABILITY.md`](DECISION_RELIABILITY.md) §7. The tests check the
mechanics; the falsifiers check the claims.

---

## 18. References

- Almgren, R., Thum, C., Hauptmann, E., & Li, H. (2005). Direct estimation of
  equity market impact. *Risk*, 18(7), 57–62.
- Corwin, S. A., & Schultz, P. (2012). A simple way to estimate bid-ask spreads
  from daily high and low prices. *Journal of Finance*, 67(2), 719–760.
- Perold, A. F. (1988). The implementation shortfall: Paper versus reality.
  *Journal of Portfolio Management*, 14(3), 4–9.
- Rockafellar, R. T., & Uryasev, S. (2000). Optimization of conditional
  value-at-risk. *Journal of Risk*, 2(3), 21–42.
- Savage, L. J. (1951). The theory of statistical decision. *Journal of the
  American Statistical Association*, 46(253), 55–67.
- Vovk, V., Gammerman, A., & Shafer, G. (2005). *Algorithmic Learning in a
  Random World*. Springer.
- Romano, J. P., & Wolf, M. (2005). Stepwise multiple testing as formalized data
  snooping. *Econometrica*, 73(4), 1237–1282.
