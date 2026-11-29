"""Execution decisions under cost-model ambiguity.

The existing simulator answers: *given* an impact coefficient ``k``, a spread,
and a risk aversion, what does a schedule cost? That is a pricing question. The
decision question is different:

    Given a pre-declared menu of schedules and a defensible set of cost models,
    is there a schedule whose choice is justified without knowing which model is
    true -- and if not, how much can the choice cost?

The module treats the unidentified cost parameters as a *credal set* (a set of
models), not as a probability distribution. For every schedule ``a`` and model
``theta`` it computes a loss

    L(a, theta) = expected_cost(a, theta)
                  + lambda * risk_multiplier * timing_risk(a, theta),

where ``lambda`` is a preference, not an estimated parameter. It then reports
four decision rules:

``point``
    Minimise loss at the reference model ``theta_hat``. This is the usual
    plug-in answer and is the one that is easiest to over-trust.
``minimax``
    Minimise the worst-case loss over ``Theta``.
``minimax_regret``
    Minimise the worst-case regret
    ``max_theta [L(a, theta) - min_b L(b, theta)]``. Regret is scale-free with
    respect to additive model shifts and is the recommended default when the
    parameters are not identified.
``certified``
    A schedule that is optimal (within ``tolerance_bps``) for every model in
    ``Theta``. If no schedule is certified by dominance, the audit falls back to
    minimax regret and reports whether its worst-case regret is below a
    pre-declared certification tolerance.

The distinction between *dominance* and *regret certification* matters. A
schedule can be the best available hedge without being optimal in any single
model; conversely, a schedule can be optimal at the reference model and have a
large worst-case regret. The audit reports both rather than collapsing them into
one label.

This is deliberately not called distributionally robust optimisation. The
ambiguity is over execution-model parameters, not over the return distribution;
there is no probability law over ``Theta`` and no worst-case expectation over
scenarios. The connection to the portfolio's uncertainty project is the
*discipline* -- a declared ambiguity set, a decision rule, a gate, and a
falsifier -- not the object being made robust.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from .config import CostConfig
from .costs import half_spread_bps
from .schedules import Schedule

__all__ = [
    "BASE_AMBIGUITY",
    "CORE_AMBIGUITY",
    "STRESS_AMBIGUITY",
    "AmbiguitySet",
    "CostScenario",
    "DecisionAudit",
    "LossTable",
    "audit_order",
    "certification_frontier",
    "optimal_schedule_by_scenario",
    "schedule_loss_table",
]


class AmbiguityError(ValueError):
    """Raised when an ambiguity set or a decision table is malformed."""


# --------------------------------------------------------------------------- #
# Models and ambiguity sets
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CostScenario:
    """One defensible cost model.

    ``impact_k`` is only comparable across scenarios with the same
    ``impact_exponent``: the units of the coefficient change with the exponent.
    The audit treats each exponent as a separate model family, not as a point on
    a continuous k axis.
    """

    impact_k: float
    spread_multiplier: float
    impact_exponent: float = 0.5

    def __post_init__(self) -> None:
        if not np.isfinite(self.impact_k) or self.impact_k < 0:
            raise AmbiguityError("impact_k must be finite and non-negative")
        if not np.isfinite(self.spread_multiplier) or self.spread_multiplier <= 0:
            raise AmbiguityError("spread_multiplier must be finite and positive")
        if not np.isfinite(self.impact_exponent) or self.impact_exponent <= 0:
            raise AmbiguityError("impact_exponent must be finite and positive")

    @property
    def label(self) -> str:
        return (
            f"k={self.impact_k:g}|spread={self.spread_multiplier:g}x|exp={self.impact_exponent:g}"
        )


@dataclass(frozen=True)
class AmbiguitySet:
    """A finite credal set over execution-model parameters.

    The set is deliberately finite and pre-declared. A continuous set would look
    more elegant but would hide the fact that the endpoints are judgments; a
    grid makes every model that enters the worst case inspectable.
    """

    k_values: tuple[float, ...] = (0.1, 0.25, 0.5, 1.0, 2.0)
    spread_multipliers: tuple[float, ...] = (0.5, 0.75, 1.0, 1.5, 2.0)
    impact_exponents: tuple[float, ...] = (0.5,)

    def __post_init__(self) -> None:
        for name, values in (
            ("k_values", self.k_values),
            ("spread_multipliers", self.spread_multipliers),
            ("impact_exponents", self.impact_exponents),
        ):
            if len(values) == 0:
                raise AmbiguityError(f"{name} must be non-empty")
            if any(not np.isfinite(v) or v <= 0 for v in values):
                raise AmbiguityError(f"{name} must contain finite positive values")
        if len(set(self.impact_exponents)) != len(self.impact_exponents):
            raise AmbiguityError("impact_exponents must not contain duplicates")

    def scenarios(self) -> tuple[CostScenario, ...]:
        """The Cartesian product, ordered deterministically."""
        return tuple(
            CostScenario(k, s, e)
            for e in self.impact_exponents
            for s in self.spread_multipliers
            for k in self.k_values
        )

    def reference(self) -> CostScenario:
        """The plug-in model: middle-of-the-range k, no spread adjustment."""
        exponent = 0.5 if 0.5 in self.impact_exponents else self.impact_exponents[0]
        k = 0.5 if 0.5 in self.k_values else float(np.median(self.k_values))
        spread = (
            1.0 if 1.0 in self.spread_multipliers else float(np.median(self.spread_multipliers))
        )
        return CostScenario(float(k), float(spread), float(exponent))

    def __len__(self) -> int:
        return len(self.k_values) * len(self.spread_multipliers) * len(self.impact_exponents)


#: The primary ambiguity set. k spans an optimistic-to-punitive range, the spread
#: proxy is allowed to be half or double the daily estimate, and the square-root
#: law is held fixed. This is the set used for the headline certificate.
BASE_AMBIGUITY = AmbiguitySet(
    k_values=(0.1, 0.25, 0.5, 1.0, 2.0),
    spread_multipliers=(0.5, 0.75, 1.0, 1.5, 2.0),
    impact_exponents=(0.5,),
)

#: A narrower set around the defensible middle. If a decision is certified here
#: but not under ``BASE_AMBIGUITY``, the certification is sensitive to the tails
#: of the declared range, not to the central case.
CORE_AMBIGUITY = AmbiguitySet(
    k_values=(0.25, 0.5, 1.0),
    spread_multipliers=(0.75, 1.0, 1.5),
    impact_exponents=(0.5,),
)

#: A stress set that also admits linear impact. The coefficient is not
#: comparable across exponents; the set is a collection of model families.
STRESS_AMBIGUITY = AmbiguitySet(
    k_values=(0.1, 0.25, 0.5, 1.0, 2.0),
    spread_multipliers=(0.5, 0.75, 1.0, 1.5, 2.0),
    impact_exponents=(0.5, 1.0),
)


# --------------------------------------------------------------------------- #
# Loss table
# --------------------------------------------------------------------------- #


def _as_positive(name: str, value: float) -> float:
    value = float(value)
    if not np.isfinite(value) or value <= 0:
        raise AmbiguityError(f"{name} must be finite and positive")
    return value


def _schedule_terms(
    schedule: Schedule,
    *,
    shares: float,
    adv_shares: float,
    sigma_daily: float,
    expected_spread_bps: float,
    commission_bps: float,
    impact_k: float,
    impact_exponent: float,
    risk_aversion: float,
    risk_multiplier: float,
) -> tuple[float, float, float]:
    """Expected cost, timing risk, and loss in bps for one schedule/model.

    This is the same arithmetic as ``simulator.simulate_order``, written without
    the pandas bookkeeping. A test asserts equality at the reference model.
    """
    participation = shares * schedule.fractions / (adv_shares * schedule.volume_fractions)
    impact_by_slice = impact_k * sigma_daily * 1e4 * np.power(participation, impact_exponent)
    impact_total = float(np.sum(schedule.fractions * impact_by_slice))
    expected_cost = half_spread_bps(expected_spread_bps) + commission_bps + impact_total

    times = schedule.times_days
    covariance = np.minimum.outer(times, times)
    variance = float(schedule.fractions @ covariance @ schedule.fractions)
    timing_risk = float(sigma_daily * 1e4 * np.sqrt(max(variance, 0.0)))

    loss = expected_cost + risk_aversion * risk_multiplier * timing_risk
    return expected_cost, timing_risk, loss


@dataclass(frozen=True)
class LossTable:
    """Loss for every schedule/model pair.

    Arrays are indexed ``[schedule, scenario]``. The schedule order is the menu
    order supplied by the caller; all reductions return names, not indices, so a
    reordered menu cannot silently change a label.
    """

    schedule_names: tuple[str, ...]
    scenarios: tuple[CostScenario, ...]
    expected_cost_bps: np.ndarray
    timing_risk_bps: np.ndarray
    loss_bps: np.ndarray
    reference_index: int

    def __post_init__(self) -> None:
        shape = (len(self.schedule_names), len(self.scenarios))
        for name, array in (
            ("expected_cost_bps", self.expected_cost_bps),
            ("timing_risk_bps", self.timing_risk_bps),
            ("loss_bps", self.loss_bps),
        ):
            if array.shape != shape:
                raise AmbiguityError(f"{name} has shape {array.shape}, expected {shape}")
            if not np.isfinite(array).all():
                raise AmbiguityError(f"{name} contains non-finite values")
        if not 0 <= self.reference_index < len(self.scenarios):
            raise AmbiguityError("reference_index is outside the scenario grid")

    @property
    def n_schedules(self) -> int:
        return len(self.schedule_names)

    @property
    def n_scenarios(self) -> int:
        return len(self.scenarios)

    def _argmin(self, values: np.ndarray, tolerance_bps: float = 0.0) -> int:
        """Index of the lowest value, with a deterministic name tie-break."""
        if tolerance_bps < 0:
            raise AmbiguityError("tolerance_bps must be non-negative")
        best = float(np.min(values))
        eligible = [i for i in range(self.n_schedules) if float(values[i]) <= best + tolerance_bps]
        return min(eligible, key=lambda i: self.schedule_names[i])

    def optimal_by_scenario(self, tolerance_bps: float = 0.0) -> tuple[tuple[str, ...], ...]:
        """Optimal schedule set for each scenario."""
        out: list[tuple[str, ...]] = []
        for j in range(self.n_scenarios):
            column = self.loss_bps[:, j]
            best = float(np.min(column))
            names = tuple(
                sorted(
                    self.schedule_names[i]
                    for i in range(self.n_schedules)
                    if float(column[i]) <= best + tolerance_bps
                )
            )
            out.append(names)
        return tuple(out)

    def point_optimal(self, tolerance_bps: float = 0.0) -> str:
        return self.schedule_names[
            self._argmin(self.loss_bps[:, self.reference_index], tolerance_bps)
        ]

    def minimax(self, tolerance_bps: float = 0.0) -> str:
        return self.schedule_names[self._argmin(self.loss_bps.max(axis=1), tolerance_bps)]

    def regret_bps(self) -> np.ndarray:
        """Regret of every schedule in every scenario, in bps."""
        best = self.loss_bps.min(axis=0, keepdims=True)
        return self.loss_bps - best

    def minimax_regret(self, tolerance_bps: float = 0.0) -> str:
        return self.schedule_names[self._argmin(self.regret_bps().max(axis=1), tolerance_bps)]

    def certified_set(self, tolerance_bps: float = 0.0) -> tuple[str, ...]:
        """Schedules that are optimal in every scenario, up to tolerance."""
        sets = self.optimal_by_scenario(tolerance_bps)
        common = set(sets[0])
        for names in sets[1:]:
            common &= set(names)
        return tuple(sorted(common))

    def worst_case_regret(self) -> pd.Series:
        values = self.regret_bps().max(axis=1)
        return pd.Series(values, index=list(self.schedule_names), name="worst_case_regret_bps")

    def mean_regret(self) -> pd.Series:
        values = self.regret_bps().mean(axis=1)
        return pd.Series(values, index=list(self.schedule_names), name="mean_regret_bps")

    def sign_stability(self, tolerance_bps: float = 0.0) -> pd.Series:
        """Share of scenarios in which a schedule is optimal."""
        sets = self.optimal_by_scenario(tolerance_bps)
        counts = {name: 0 for name in self.schedule_names}
        for names in sets:
            for name in names:
                counts[name] += 1
        return pd.Series(
            {name: counts[name] / self.n_scenarios for name in self.schedule_names},
            name="sign_stability",
        )

    def decision_margin_bps(self) -> pd.Series:
        """Best-minus-second-best loss in each scenario.

        A small margin means the model itself barely distinguishes the top two
        schedules. This is separate from cross-model ambiguity: a decision can
        be fragile even inside one model.
        """
        margins = []
        for j in range(self.n_scenarios):
            column = np.sort(self.loss_bps[:, j])
            second = float(column[1]) if len(column) > 1 else float("inf")
            margins.append(second - float(column[0]))
        return pd.Series(margins, index=[s.label for s in self.scenarios])

    def optimal_table(self, tolerance_bps: float = 0.0) -> pd.DataFrame:
        """Scenario-level table with the optimal schedule and loss."""
        optimal = self.optimal_by_scenario(tolerance_bps)
        return pd.DataFrame(
            {
                "scenario": [s.label for s in self.scenarios],
                "impact_k": [s.impact_k for s in self.scenarios],
                "spread_multiplier": [s.spread_multiplier for s in self.scenarios],
                "impact_exponent": [s.impact_exponent for s in self.scenarios],
                "optimal": [";".join(names) for names in optimal],
                "best_loss_bps": self.loss_bps.min(axis=0),
                "margin_bps": self.decision_margin_bps().to_numpy(),
            }
        )

    def long_frame(self) -> pd.DataFrame:
        """Tidy schedule x scenario table for plotting and export."""
        rows = []
        for i, name in enumerate(self.schedule_names):
            for j, scenario in enumerate(self.scenarios):
                rows.append(
                    {
                        "schedule": name,
                        "scenario": scenario.label,
                        "impact_k": scenario.impact_k,
                        "spread_multiplier": scenario.spread_multiplier,
                        "impact_exponent": scenario.impact_exponent,
                        "expected_cost_bps": self.expected_cost_bps[i, j],
                        "timing_risk_bps": self.timing_risk_bps[i, j],
                        "loss_bps": self.loss_bps[i, j],
                        "regret_bps": self.loss_bps[i, j] - float(self.loss_bps[:, j].min()),
                    }
                )
        return pd.DataFrame(rows)


def schedule_loss_table(
    schedules: Sequence[Schedule],
    *,
    shares: float,
    price: float,
    adv_shares: float,
    sigma_daily: float,
    spread_bps: float,
    ambiguity: AmbiguitySet = BASE_AMBIGUITY,
    risk_aversion: float = 0.05,
    risk_multiplier: float = 1.0,
    config: CostConfig | None = None,
    spread_floor_bps: float = 1.0,
    spread_cap_bps: float = 100.0,
) -> LossTable:
    """Compute the schedule x model loss table for one parent order.

    ``price`` is accepted for interface parity with the simulator and to make
    the order notional available to callers; the loss is expressed in bps, so it
    cancels out. ``risk_multiplier`` converts the timing-risk standard deviation
    into the chosen risk measure: ``1`` for a standard-deviation penalty,
    ``2.0627`` for a normal 95% CVaR, or an empirical multiplier from
    :mod:`execution_lab.risk_calibration`.
    """
    if len(schedules) == 0:
        raise AmbiguityError("at least one schedule is required")
    names = [s.name for s in schedules]
    if len(names) != len(set(names)):
        raise AmbiguityError(f"duplicate schedule names: {names}")
    _as_positive("price", price)
    shares = _as_positive("shares", abs(shares))
    adv = _as_positive("adv_shares", adv_shares)
    if not np.isfinite(sigma_daily) or sigma_daily < 0:
        raise AmbiguityError("sigma_daily must be finite and non-negative")
    if not np.isfinite(spread_bps) or spread_bps < 0:
        raise AmbiguityError("spread_bps must be finite and non-negative")
    if not np.isfinite(risk_aversion) or risk_aversion < 0:
        raise AmbiguityError("risk_aversion must be finite and non-negative")
    if not np.isfinite(risk_multiplier) or risk_multiplier <= 0:
        raise AmbiguityError("risk_multiplier must be finite and positive")
    if spread_floor_bps < 0 or spread_cap_bps < spread_floor_bps:
        raise AmbiguityError("spread floor/cap are inconsistent")

    cfg = config or CostConfig()
    scenarios = ambiguity.scenarios()
    expected = np.empty((len(schedules), len(scenarios)))
    risk = np.empty_like(expected)
    loss = np.empty_like(expected)

    for j, scenario in enumerate(scenarios):
        model_spread = float(
            np.clip(
                spread_bps * scenario.spread_multiplier,
                spread_floor_bps,
                spread_cap_bps,
            )
        )
        for i, schedule in enumerate(schedules):
            e, r, loss_value = _schedule_terms(
                schedule,
                shares=shares,
                adv_shares=adv,
                sigma_daily=sigma_daily,
                expected_spread_bps=model_spread,
                commission_bps=cfg.commission_bps,
                impact_k=scenario.impact_k,
                impact_exponent=scenario.impact_exponent,
                risk_aversion=risk_aversion,
                risk_multiplier=risk_multiplier,
            )
            expected[i, j] = e
            risk[i, j] = r
            loss[i, j] = loss_value

    reference = ambiguity.reference()
    labels = [s.label for s in scenarios]
    try:
        reference_index = labels.index(reference.label)
    except ValueError as exc:  # pragma: no cover - defensive
        raise AmbiguityError("reference scenario is not in the ambiguity set") from exc

    return LossTable(
        schedule_names=tuple(names),
        scenarios=scenarios,
        expected_cost_bps=expected,
        timing_risk_bps=risk,
        loss_bps=loss,
        reference_index=reference_index,
    )


# --------------------------------------------------------------------------- #
# Decision audit
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class DecisionAudit:
    """A decision record for one parent order.

    The record is deliberately explicit about the two different claims:

    ``dominance``
        One schedule is optimal for every model in the declared set.
    ``regret_certified``
        The recommended schedule's worst-case regret is at most
        ``certification_tolerance_bps``. This is weaker than dominance but is
        the decision-relevant claim when no schedule dominates.
    """

    table: LossTable
    ambiguity: AmbiguitySet
    risk_aversion: float
    risk_multiplier: float
    certification_tolerance_bps: float
    point_optimal: str
    minimax: str
    minimax_regret: str
    certified_schedules: tuple[str, ...]
    recommended: str
    dominance: bool
    regret_certified: bool
    certification: str
    worst_case_regret_bps: float
    point_worst_case_regret_bps: float
    minimax_premium_bps: float
    regret_reduction_bps: float
    min_decision_margin_bps: float
    median_decision_margin_bps: float

    @property
    def scenario_count(self) -> int:
        return self.table.n_scenarios

    def summary(self) -> dict[str, float | str | bool | int]:
        return {
            "scenarios": self.scenario_count,
            "point_optimal": self.point_optimal,
            "minimax": self.minimax,
            "minimax_regret": self.minimax_regret,
            "certified_schedules": ";".join(self.certified_schedules),
            "recommended": self.recommended,
            "dominance": self.dominance,
            "regret_certified": self.regret_certified,
            "certification": self.certification,
            "worst_case_regret_bps": self.worst_case_regret_bps,
            "point_worst_case_regret_bps": self.point_worst_case_regret_bps,
            "minimax_premium_bps": self.minimax_premium_bps,
            "regret_reduction_bps": self.regret_reduction_bps,
            "min_decision_margin_bps": self.min_decision_margin_bps,
            "median_decision_margin_bps": self.median_decision_margin_bps,
        }


def audit_order(
    schedules: Sequence[Schedule],
    *,
    shares: float,
    price: float,
    adv_shares: float,
    sigma_daily: float,
    spread_bps: float,
    ambiguity: AmbiguitySet = BASE_AMBIGUITY,
    risk_aversion: float = 0.05,
    risk_multiplier: float = 1.0,
    certification_tolerance_bps: float = 1.0,
    config: CostConfig | None = None,
) -> DecisionAudit:
    """Build the decision record for one order.

    The recommended schedule is the dominated schedule if one exists; otherwise
    it is the minimax-regret schedule. The certification label is based on the
    recommended schedule's worst-case regret, not on whether it is point-optimal.
    """
    if certification_tolerance_bps < 0:
        raise AmbiguityError("certification_tolerance_bps must be non-negative")
    table = schedule_loss_table(
        schedules,
        shares=shares,
        price=price,
        adv_shares=adv_shares,
        sigma_daily=sigma_daily,
        spread_bps=spread_bps,
        ambiguity=ambiguity,
        risk_aversion=risk_aversion,
        risk_multiplier=risk_multiplier,
        config=config,
    )
    point = table.point_optimal()
    minimax = table.minimax()
    minimax_regret = table.minimax_regret()
    # Dominance is an exact mathematical claim; the tiny tolerance only absorbs
    # floating-point noise, not a decision preference.
    certified = table.certified_set(1e-9)
    dominance = len(certified) > 0
    recommended = certified[0] if dominance else minimax_regret

    regret = table.regret_bps()
    index = {name: i for i, name in enumerate(table.schedule_names)}
    worst = float(regret[index[recommended]].max())
    point_worst = float(regret[index[point]].max())
    minimax_loss = float(table.loss_bps.min(axis=0).max())
    point_max_loss = float(table.loss_bps[index[point]].max())
    margins = table.decision_margin_bps()

    return DecisionAudit(
        table=table,
        ambiguity=ambiguity,
        risk_aversion=float(risk_aversion),
        risk_multiplier=float(risk_multiplier),
        certification_tolerance_bps=float(certification_tolerance_bps),
        point_optimal=point,
        minimax=minimax,
        minimax_regret=minimax_regret,
        certified_schedules=certified,
        recommended=recommended,
        dominance=dominance,
        regret_certified=bool(worst <= certification_tolerance_bps),
        certification="CERTIFIED" if worst <= certification_tolerance_bps else "AMBIGUOUS",
        worst_case_regret_bps=worst,
        point_worst_case_regret_bps=point_worst,
        minimax_premium_bps=point_max_loss - minimax_loss,
        regret_reduction_bps=point_worst - worst,
        min_decision_margin_bps=float(margins.min()),
        median_decision_margin_bps=float(margins.median()),
    )


def certification_frontier(
    schedules_factory,
    *,
    shares: float,
    price: float,
    adv_shares: float,
    sigma_daily: float,
    spread_bps: float,
    risk_aversions: Iterable[float],
    ambiguity: AmbiguitySet = BASE_AMBIGUITY,
    risk_multiplier: float = 1.0,
    certification_tolerance_bps: float = 1.0,
    config: CostConfig | None = None,
) -> pd.DataFrame:
    """Decision label as a function of the risk-aversion preference.

    ``schedules_factory`` is called with no arguments and returns a fresh menu.
    It is a callable rather than a list because POV schedules depend on order
    size; rebuilding the menu keeps the frontier honest if the menu changes.
    """
    rows = []
    for risk_aversion in risk_aversions:
        audit = audit_order(
            schedules_factory(),
            shares=shares,
            price=price,
            adv_shares=adv_shares,
            sigma_daily=sigma_daily,
            spread_bps=spread_bps,
            ambiguity=ambiguity,
            risk_aversion=float(risk_aversion),
            risk_multiplier=risk_multiplier,
            certification_tolerance_bps=certification_tolerance_bps,
            config=config,
        )
        row = audit.summary()
        row["risk_aversion"] = float(risk_aversion)
        rows.append(row)
    columns = [
        "risk_aversion",
        "point_optimal",
        "minimax",
        "minimax_regret",
        "recommended",
        "certification",
        "worst_case_regret_bps",
        "point_worst_case_regret_bps",
        "regret_reduction_bps",
        "dominance",
        "scenarios",
    ]
    return pd.DataFrame(rows)[columns]


def optimal_schedule_by_scenario(
    table: LossTable,
    *,
    impact_exponent: float | None = None,
) -> pd.DataFrame:
    """Pivot the optimal schedule over ``k`` and spread for one exponent.

    The result is a table indexed by ``k`` with one column per spread
    multiplier. Cells contain the optimal schedule name; ties are joined with
    ``";"``. This is the interpretable "reversal map": where in the model space
    does the preferred schedule change?
    """
    frame = table.optimal_table()
    if impact_exponent is not None:
        frame = frame[np.isclose(frame["impact_exponent"], impact_exponent)]
    if frame.empty:
        raise AmbiguityError("no scenarios for the requested exponent")
    pivot = frame.pivot_table(
        index="impact_k",
        columns="spread_multiplier",
        values="optimal",
        aggfunc="first",
    )
    pivot.index.name = "impact_k"
    pivot.columns.name = "spread_multiplier"
    return pivot.sort_index().sort_index(axis=1)
