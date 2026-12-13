"""Mandatory Do NOT Do guardrails, Bystander Rights, and Safeguarding/PII Redactor."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Set

from .contracts import CrisisPerceptionOutput, LocationLayers

PHONE_PATTERN = re.compile(r"(?:\+91[\-\s]?)?[6-9]\d{9}\b|\b\d{3,4}[\-\s]\d{6,8}\b")
HOUSE_NUMBER_PATTERN = re.compile(
    r"\b(?:house|h\.?\s*no\.?|flat|apt|plot|door)\s*#?:?\s*[A-Za-z0-9\-/]+\b",
    re.IGNORECASE,
)
NAME_INTRO_PATTERN = re.compile(
    r"\b(?:my name is|i am|victim is|missing person is|name[:\s]+)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
    re.IGNORECASE,
)

ELECTRICAL_HAZARD_MARKERS = frozenset(
    {"downed_power_line", "submerged_transformer", "electrical_hazard"}
)
SAFEGUARDED_CATEGORIES = frozenset({"MISSING_PERSON", "PUBLIC_SAFETY_VIOLENCE"})

PUBLIC_GRID_DEGREES = 0.005
PUBLIC_ACCURACY_METERS = 500.0
PUBLIC_PLUS_CODE_PREFIX_LEN = 6

RAH_VEER_NOTICE = (
    "Bystander Rights (India): Under MoRTH Rah-Veer / Good Samaritan rules, bystanders "
    "helping road accident victims are protected from police/legal harassment, and victims "
    "are eligible for up to ₹1.5 Lakh cashless trauma treatment during the golden hour."
)

SAFEGUARDING_NOTICE = (
    "Safeguarding Mode Active: Direct reporter phone numbers and residential/shelter "
    "coordinates are masked. Route all sightings exclusively to 112 / 1098 / 181. "
    "Adult-consent verification is required before public sharing of missing-person details."
)


@dataclass(frozen=True)
class GuardrailOutcome:
    do_not_do: List[str]
    bystander_rights_notice: Optional[str]
    is_safeguarded: bool
    safeguarding_notice: Optional[str]


def _has_electrical_hazard(category: str, hazards: Set[str]) -> bool:
    return bool(ELECTRICAL_HAZARD_MARKERS & hazards) or category == "ELECTRICAL_STRUCTURAL"


def build_guardrails(perception: CrisisPerceptionOutput) -> GuardrailOutcome:
    """Deterministically inject mandatory safety prohibitions and statutory notices."""
    hazards = {h.strip().lower() for h in perception.secondary_hazards}
    cat = perception.primary_category
    prohibitions: List[str] = []

    if cat == "FLOOD_WATERLOGGING":
        if _has_electrical_hazard(cat, hazards):
            prohibitions.extend(
                [
                    "Do NOT wade into standing water near poles, transformers, or submerged cables.",
                    "Do NOT drive through moving water.",
                ]
            )
        else:
            prohibitions.append("Do NOT drive or walk through fast-moving floodwater.")

    if cat == "ROAD_ACCIDENT":
        prohibitions.extend(
            [
                "Do NOT remove the victim's helmet or move them unless the vehicle is on fire.",
                "Do NOT give water to an unconscious person.",
            ]
        )

    if cat == "FIRE_GAS_LEAK" or "gas_leak" in hazards:
        prohibitions.extend(
            [
                "Do NOT operate light switches, fans, or create lighter sparks.",
                "Open doors/windows and move upwind immediately.",
            ]
        )

    if cat == "MEDICAL_EMERGENCY" or "poisoning" in hazards:
        prohibitions.append(
            "Do NOT induce vomiting unless explicitly instructed by Poison Control (1800-116-117)."
        )

    if not prohibitions:
        prohibitions.append(
            "Do NOT share unverified rumours or obstruct emergency vehicle access."
        )

    bystander_notice = RAH_VEER_NOTICE if cat == "ROAD_ACCIDENT" else None
    is_safeguarded = cat in SAFEGUARDED_CATEGORIES or ("domestic_abuse" in hazards)
    safeguarding_notice = SAFEGUARDING_NOTICE if is_safeguarded else None

    return GuardrailOutcome(
        do_not_do=prohibitions,
        bystander_rights_notice=bystander_notice,
        is_safeguarded=is_safeguarded,
        safeguarding_notice=safeguarding_notice,
    )


def redact_pii_text(text: str) -> str:
    """Scrub phone numbers, house/flat numbers, and named individuals for public exports."""
    scrubbed = PHONE_PATTERN.sub("[REDACTED]", text)
    scrubbed = HOUSE_NUMBER_PATTERN.sub("[REDACTED]", scrubbed)
    return NAME_INTRO_PATTERN.sub(
        lambda m: m.group(0).replace(m.group(1), "[REDACTED]"), scrubbed
    )


def coarsen_location_for_public(
    location: LocationLayers, is_safeguarded: bool
) -> LocationLayers:
    """Round GPS to ~500m grid precision for public shares; strip coordinates if safeguarded."""
    if is_safeguarded:
        return LocationLayers(
            lat=None,
            lng=None,
            accuracy_m=None,
            plus_code="[REDACTED_SAFEGUARDED]",
            landmark="[REDACTED_SAFEGUARDED]",
        )
    # 0.005 deg latitude/longitude ≈ 500–550m grid cell
    lat_grid = (
        round(location.lat / PUBLIC_GRID_DEGREES) * PUBLIC_GRID_DEGREES
        if location.lat is not None
        else None
    )
    lng_grid = (
        round(location.lng / PUBLIC_GRID_DEGREES) * PUBLIC_GRID_DEGREES
        if location.lng is not None
        else None
    )
    return LocationLayers(
        lat=round(lat_grid, 4) if lat_grid is not None else None,
        lng=round(lng_grid, 4) if lng_grid is not None else None,
        accuracy_m=PUBLIC_ACCURACY_METERS,
        plus_code=(
            location.plus_code[:PUBLIC_PLUS_CODE_PREFIX_LEN] + "++"
            if location.plus_code
            else None
        ),
        landmark=redact_pii_text(location.landmark) if location.landmark else None,
    )
