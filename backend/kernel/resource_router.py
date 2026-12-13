"""Zero-hallucination deterministic India helpline and NGO resource router."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Protocol, Set

from .contracts import Category, CrisisPerceptionOutput, VerifiedResource

UNIVERSAL_ERSS_PHONE = "112"
CHILDLINE_PHONE = "1098"
POISON_CONTROL_PHONE = "1800-116-117"

CATEGORY_BASE_PHONES: Dict[Category, List[str]] = {
    "ROAD_ACCIDENT": ["108", "112"],
    "MEDICAL_EMERGENCY": ["108", "112"],
    "FIRE_GAS_LEAK": ["112"],
    "FLOOD_WATERLOGGING": ["1070", "1078", "112"],
    "PUBLIC_SAFETY_VIOLENCE": ["181", "1091", "112"],
    "FOOD_WATER_SHORTAGE": ["1070", "011-26972351", "1800-120-7888", "112"],
    "MISSING_PERSON": ["112", "181"],
    "ELECTRICAL_STRUCTURAL": ["112"],
    "OTHER": ["112"],
}


class ResourceRepository(Protocol):
    """Port for verified emergency resource lookup (reversible across JSON/SQL/Postgres)."""

    def list_all(self) -> List[VerifiedResource]:
        """Return all verified emergency resources."""
        ...


class JsonResourceRepository:
    """Loads verified Indian emergency helplines and NGOs from local JSON."""

    def __init__(self, json_path: Path) -> None:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        self._resources = [VerifiedResource(**item) for item in raw]

    def list_all(self) -> List[VerifiedResource]:
        """Return all verified emergency resources loaded from JSON."""
        return list(self._resources)


def _select_phones(perception: CrisisPerceptionOutput) -> List[str]:
    """Deterministically map structured incident fields to verified Indian phone numbers."""
    phones: List[str] = []
    hazards = {h.strip().lower() for h in perception.secondary_hazards}
    cat = perception.primary_category

    if cat == "ROAD_ACCIDENT" and perception.road_type == "national_highway":
        phones.append("1033")

    if cat == "MEDICAL_EMERGENCY" and perception.ambulance_tier_needed == "MATERNAL_102":
        phones.extend(["102", "108"])
    else:
        phones.extend(CATEGORY_BASE_PHONES[cat])

    if cat == "MEDICAL_EMERGENCY" and ({"poisoning", "poison"} & hazards):
        phones.append(POISON_CONTROL_PHONE)
    if cat == "FIRE_GAS_LEAK" and "gas_leak" in hazards:
        phones.insert(0, "1906")
    if cat != "PUBLIC_SAFETY_VIOLENCE" and "domestic_abuse" in hazards:
        phones.extend(["181", "1091"])
    if "children" in perception.vulnerable_groups:
        phones.append(CHILDLINE_PHONE)

    phones.append(UNIVERSAL_ERSS_PHONE)
    return phones


def resolve_resources(
    perception: CrisisPerceptionOutput,
    repo: ResourceRepository,
) -> List[VerifiedResource]:
    """Resolve verified helplines/NGOs strictly from the repository—never from LLM text."""
    wanted_phones = _select_phones(perception)
    by_phone = {r.phone: r for r in repo.list_all()}

    resolved: List[VerifiedResource] = []
    seen: Set[str] = set()
    for phone in wanted_phones:
        if phone not in seen and phone in by_phone:
            resolved.append(by_phone[phone])
            seen.add(phone)
    return resolved
