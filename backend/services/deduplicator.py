"""Spatio-temporal 300m / 30-minute incident deduplication and supply cap service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from ..db import SQLiteStore
from ..kernel.contracts import CrisisPerceptionOutput, ExifMetadata, Severity, VerificationTier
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
    verification_tier: VerificationTier,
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
    """Cluster reports within 300m and 30 minutes atomically inside BEGIN IMMEDIATE."""
    candidate_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    incident_id, is_new, count, merged_sev, supply_cap_flagged = store.cluster_and_persist_atomic(
        new_incident_id=candidate_id,
        primary_category=perception.primary_category,
        evaluated_severity=evaluated_severity,
        severity_order=SEVERITY_ORDER,
        verification_tier=verification_tier,
        urgency_rubric=urgency_rubric,
        is_safeguarded=is_safeguarded,
        sachet_alert_id=sachet_alert_id,
        lat=lat,
        lng=lng,
        plus_code=plus_code,
        landmark=landmark,
        device_hash=device_hash,
        raw_text=raw_text,
        exif=exif,
        perception=perception,
        now=now,
    )
    return ClusterResolution(
        incident_id=incident_id,
        is_new_incident=is_new,
        corroboration_count=count,
        merged_severity=merged_sev,
        supply_cap_flagged=supply_cap_flagged,
    )
