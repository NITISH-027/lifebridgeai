"""Deterministic maximum-severity escalation and explainable urgency rubric builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .contracts import CrisisPerceptionOutput, SachetAlert, Severity

SEVERITY_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

HARD_RED_FLAGS = frozenset(
    {
        "downed_power_line",
        "submerged_transformer",
        "rising_water",
        "trapped_minors",
        "unconscious",
        "severe_bleeding",
        "chest_pain",
        "gas_leak",
        "structural_collapse",
        "fire_smoke",
    }
)

ACTIVE_FLOOD_OR_FIRE = frozenset({"FLOOD_WATERLOGGING", "FIRE_GAS_LEAK"})
HIGH_RISK_VULNERABLE = frozenset({"children", "elderly", "pregnant"})
SACHET_ELEVATED_LEVELS = frozenset({"EXTREME", "SEVERE", "RED"})


@dataclass(frozen=True)
class TriageDecision:
    final_severity: Severity
    urgency_rubric: List[str]
    matched_red_flags: List[str]


def _max_severity(severities: List[Severity]) -> Severity:
    if not severities:
        return "LOW"
    return max(severities, key=lambda s: SEVERITY_ORDER[s])


def _higher_severity(current: Severity, floor: Severity) -> Severity:
    return floor if SEVERITY_ORDER[current] < SEVERITY_ORDER[floor] else current


def _collect_modality_rubric(
    perception: CrisisPerceptionOutput,
    text_sev: Severity,
    visual_sev: Severity,
    audio_sev: Severity,
) -> List[str]:
    rubric: List[str] = []
    if perception.visual_hazards and SEVERITY_ORDER[visual_sev] >= SEVERITY_ORDER["HIGH"]:
        rubric.append(f"+2 Visual: {perception.visual_hazards[0].claim}")
    if perception.audio_cues and SEVERITY_ORDER[audio_sev] >= SEVERITY_ORDER["HIGH"]:
        rubric.append(f"+1 Audio: {perception.audio_cues[0].claim}")
    if perception.text_claims and SEVERITY_ORDER[text_sev] >= SEVERITY_ORDER["MEDIUM"]:
        rubric.append(f"+1 Text: {perception.text_claims[0].claim}")
    return rubric


def evaluate_severity(
    perception: CrisisPerceptionOutput,
    sachet_alert: Optional[SachetAlert] = None,
) -> TriageDecision:
    """Compute final severity and explainable urgency rubric deterministically.

    LLM-inferred severity can never suppress a hard red flag, a lethal visual
    hazard, or a vulnerable group in an active flood/fire.
    """
    text_sev = _max_severity([f.inferred_severity for f in perception.text_claims])
    visual_sev = _max_severity([f.inferred_severity for f in perception.visual_hazards])
    audio_sev = _max_severity([f.inferred_severity for f in perception.audio_cues])

    final_severity = _max_severity([text_sev, visual_sev, audio_sev])
    rubric = _collect_modality_rubric(perception, text_sev, visual_sev, audio_sev)

    normalized_hazards = {h.strip().lower() for h in perception.secondary_hazards}
    matched_flags = sorted(normalized_hazards & HARD_RED_FLAGS)
    if matched_flags:
        final_severity = "CRITICAL"
        rubric.append(f"+3 Hard Red Flag(s): {', '.join(matched_flags)}")

    vulnerable_match = sorted(set(perception.vulnerable_groups) & HIGH_RISK_VULNERABLE)
    if vulnerable_match and perception.primary_category in ACTIVE_FLOOD_OR_FIRE:
        final_severity = "CRITICAL"
        rubric.append(
            f"+2 Vulnerable Group in {perception.primary_category}: {', '.join(vulnerable_match)}"
        )
    elif vulnerable_match:
        final_severity = _higher_severity(final_severity, "HIGH")
        rubric.append(f"+1 Vulnerable Group: {', '.join(vulnerable_match)}")

    if sachet_alert is not None:
        if sachet_alert.severity.upper() in SACHET_ELEVATED_LEVELS:
            final_severity = _higher_severity(final_severity, "HIGH")
        rubric.append(
            f"+1 Official SACHET {sachet_alert.severity} Alert active: {sachet_alert.event_type}"
        )

    if not rubric:
        rubric.append(f"Base Modality Max: {final_severity}")

    return TriageDecision(
        final_severity=final_severity,
        urgency_rubric=rubric,
        matched_red_flags=matched_flags,
    )
