"""Spatio-temporal 300m / 30-minute incident deduplication and supply cap service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from ..db import SQLiteStore
from ..kernel.contracts import CrisisPerceptionOutput, ExifMetadata, Severity
from ..kernel.triage_engine import SEVERITY_ORDER


@dataclass(frozen=True)
class ClusterResolution:
    incident_id: str
    is_new_incident: bool
    corroboration_count: int
    merged_severity: Severity
    supply_cap_flagged: bool


def resolve_cluster_and_persist(
    *,
    store: SQLiteStore,
    perception: CrisisPerceptionOutput,
    evaluated_severity: Severity,
    verification_tier: str,
    urgency_rubric: list[str],
    is_safeguarded: bool,
    sachet_alert_id: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
    plus_code: Optional[str],
    landmark: Optional[str],
    device_hash: str,
    raw_text: Optional[str],
    exif: ExifMetadata,
    now: Optional[datetime] = None,
) -> ClusterResolution:
    """Cluster reports within 300m and 30 minutes of the same primary_category."""
    supply_cap_flagged = False
    if perception.primary_category == "FOOD_WATER_SHORTAGE":
        supply_cap_flagged = store.has_recent_supply_request(
            device_hash=device_hash, lat=lat, lng=lng, hours=12, now=now
        )

    existing = store.find_matching_incident(
        category=perception.primary_category,
        lat=lat,
        lng=lng,
        radius_m=300.0,
        window_minutes=30,
        now=now,
    )

    if existing is None:
        incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
        store.create_incident_and_report(
            incident_id=incident_id,
            primary_category=perception.primary_category,
            final_severity=evaluated_severity,
            lat=lat,
            lng=lng,
            plus_code=plus_code,
            landmark=landmark,
            verification_tier=verification_tier,  # type: ignore[arg-type]
            sachet_alert_id=sachet_alert_id,
            perception=perception,
            urgency_rubric=urgency_rubric,
            is_safeguarded=is_safeguarded,
            supply_cap_flagged=supply_cap_flagged,
            device_hash=device_hash,
            raw_text=raw_text,
            exif=exif,
            now=now,
        )
        return ClusterResolution(
            incident_id=incident_id,
            is_new_incident=True,
            corroboration_count=1,
            merged_severity=evaluated_severity,
            supply_cap_flagged=supply_cap_flagged,
        )

    existing_sev: Severity = existing["final_severity"]
    merged_sev: Severity = (
        evaluated_severity
        if SEVERITY_ORDER[evaluated_severity] >= SEVERITY_ORDER[existing_sev]
        else existing_sev
    )

    _, count = store.attach_corroborating_report(
        incident_id=existing["id"],
        final_severity=merged_sev,
        verification_tier=verification_tier,  # type: ignore[arg-type]
        sachet_alert_id=sachet_alert_id,
        perception=perception,
        urgency_rubric=urgency_rubric,
        is_safeguarded=is_safeguarded,
        supply_cap_flagged=supply_cap_flagged or bool(existing["supply_cap_flagged"]),
        device_hash=device_hash,
        raw_text=raw_text,
        exif=exif,
        lat=lat,
        lng=lng,
        now=now,
    )

    return ClusterResolution(
        incident_id=existing["id"],
        is_new_incident=False,
        corroboration_count=count,
        merged_severity=merged_sev,
        supply_cap_flagged=supply_cap_flagged or bool(existing["supply_cap_flagged"]),
    )
