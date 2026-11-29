"""A portable decision record.

The three portfolio projects answer different questions, but a reviewer should
not have to learn three unrelated output formats to audit them. This module
defines the smallest common record:

    project, decision_id, as_of, action_set, chosen_action, decision_rule,
    loss_units, ambiguity_set, gate, tolerance, status, worst_case_regret,
    evidence_tier, falsifier, manifest_hash.

The schema is deliberately narrow. It does not try to encode every diagnostic;
it encodes the fields without which a decision cannot be audited. A project can
attach its own tables by reference.

Execution Lab emits this record from :func:`from_audit`. RobustFolio and
Epistemic DRO can emit the same fields from their own decision objects without
importing this package; the schema is the contract, not the code.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from .ambiguity import DecisionAudit

__all__ = ["DecisionRecord", "from_audit"]


@dataclass(frozen=True)
class DecisionRecord:
    """A minimal, portable record of one decision."""

    project: str
    decision_id: str
    as_of: str
    action_set: tuple[str, ...]
    chosen_action: str
    decision_rule: str
    loss_units: str
    ambiguity_set: str
    gate: str
    tolerance: float
    status: str
    worst_case_regret: float
    evidence_tier: str
    falsifier: str
    manifest_hash: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.project:
            raise ValueError("project must be non-empty")
        if not self.decision_id:
            raise ValueError("decision_id must be non-empty")
        if not self.action_set:
            raise ValueError("action_set must be non-empty")
        if self.chosen_action not in self.action_set:
            raise ValueError("chosen_action must be in action_set")
        if self.tolerance < 0:
            raise ValueError("tolerance must be non-negative")
        if self.status not in {"CERTIFIED", "AMBIGUOUS"}:
            raise ValueError("status must be CERTIFIED or AMBIGUOUS")
        if self.evidence_tier not in {
            "demonstration",
            "local-validation",
            "bridge",
            "confirmatory",
        }:
            raise ValueError("unknown evidence tier")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["action_set"] = list(self.action_set)
        return payload

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, default=str)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "DecisionRecord":
        data = dict(payload)
        data["action_set"] = tuple(data["action_set"])
        return cls(**data)


def from_audit(
    audit: DecisionAudit,
    *,
    project: str = "execution-lab",
    decision_id: str,
    as_of: str,
    ambiguity_label: str = "declared",
    evidence_tier: str = "demonstration",
    falsifier: str = (
        "A declared model set in which the recommended schedule is dominated by "
        "another schedule with lower worst-case regret."
    ),
    manifest_hash: str = "",
    notes: str = "",
) -> DecisionRecord:
    """Build the portable record from a schedule decision audit."""
    return DecisionRecord(
        project=project,
        decision_id=decision_id,
        as_of=as_of,
        action_set=tuple(audit.table.schedule_names),
        chosen_action=audit.recommended,
        decision_rule="minimax_regret" if not audit.dominance else "dominance",
        loss_units="bps_of_notional",
        ambiguity_set=f"{ambiguity_label}_{audit.scenario_count}_models",
        gate="worst_case_regret<=tolerance",
        tolerance=audit.certification_tolerance_bps,
        status=audit.certification,
        worst_case_regret=audit.worst_case_regret_bps,
        evidence_tier=evidence_tier,
        falsifier=falsifier,
        manifest_hash=manifest_hash,
        notes=notes,
    )
