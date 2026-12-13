"""Incident clustering, creation, corroboration, refinement, and listing."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from ..kernel.contracts import (
    Category,
    CrisisPerceptionOutput,
    ExifMetadata,
    Severity,
    VerificationTier,
)
from ..kernel.provenance import haversine_meters
from ..kernel.triage_engine import SEVERITY_ORDER
from . import sql
from .schema import connect_sqlite

SUPPLY_CAP_RADIUS_METERS = 50.0
SUPPLY_CAP_WINDOW_HOURS = 12


@dataclass(frozen=True)
class ClusterOutcome:
    incident_id: str
    created: bool
    corroboration_count: int
    final_severity: Severity
    escalated: bool
    supply_cap_flagged: bool = False


@dataclass(frozen=True)
class IncidentDraft:
    incident_id: str
    report_id: str
    primary_category: Category
    evaluated_severity: Severity
    verification_tier: VerificationTier
    urgency_rubric: List[str]
    is_safeguarded: bool
    sachet_alert_id: Optional[str]
    lat: Optional[float]
    lng: Optional[float]
    plus_code: Optional[str]
    landmark: Optional[str]
    device_hash: str
    raw_text: Optional[str]
    exif: ExifMetadata
    perception_json: str
    ts: str
    supply_cap_flagged: bool = False


def build_incident_draft(
    *,
    perception: CrisisPerceptionOutput,
    evaluated_severity: Severity,
    verification_tier: VerificationTier,
    urgency_rubric: List[str],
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
) -> IncidentDraft:
    """Construct an IncidentDraft with generated IDs and normalized timestamp."""
    ref_now = now or datetime.now(timezone.utc)
    return IncidentDraft(
        incident_id=f"INC-{uuid.uuid4().hex[:8].upper()}",
        report_id=str(uuid.uuid4()),
        primary_category=perception.primary_category,
        evaluated_severity=evaluated_severity,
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
        perception_json=perception.model_dump_json(),
        ts=ref_now.isoformat(),
    )


class IncidentRepository:
    """Handles atomic 300m/30min incident clustering, refinement, and queries."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def find_matching_incident(
        self,
        category: Category,
        lat: Optional[float],
        lng: Optional[float],
        radius_m: float = 300.0,
        window_minutes: int = 30,
        now: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """Find an active incident of the same category within 300m and 30 minutes."""
        if lat is None or lng is None:
            return None
        ref_now = now or datetime.now(timezone.utc)
        cutoff = (ref_now - timedelta(minutes=window_minutes)).isoformat()
        with connect_sqlite(self.db_path) as conn:
            return self._find_matching_on_conn(conn, category, lat, lng, radius_m, cutoff)

    def _find_matching_on_conn(
        self,
        conn: sqlite3.Connection,
        category: Category,
        lat: Optional[float],
        lng: Optional[float],
        radius_m: float,
        cutoff_iso: str,
    ) -> Optional[Dict[str, Any]]:
        if lat is None or lng is None:
            return None
        rows = conn.execute(sql.SELECT_ACTIVE_INCIDENTS_IN_WINDOW, (category, cutoff_iso)).fetchall()
        for row in rows:
            if haversine_meters(lat, lng, row["lat"], row["lng"]) <= radius_m:
                return dict(row)
        return None

    def _has_recent_supply_request(
        self, conn: sqlite3.Connection, draft: IncidentDraft, cutoff_iso: str
    ) -> bool:
        rows = conn.execute(sql.SELECT_RECENT_SUPPLY_REPORTS, (cutoff_iso,)).fetchall()
        for row in rows:
            if row["device_hash"] == draft.device_hash:
                return True
            if (
                draft.lat is not None
                and draft.lng is not None
                and row["lat"] is not None
                and row["lng"] is not None
                and haversine_meters(draft.lat, draft.lng, row["lat"], row["lng"])
                <= SUPPLY_CAP_RADIUS_METERS
            ):
                return True
        return False

    def _insert_incident(
        self, conn: sqlite3.Connection, draft: IncidentDraft, supply_flagged: bool
    ) -> None:
        conn.execute(
            sql.INSERT_INCIDENT,
            (
                draft.incident_id,
                draft.primary_category,
                draft.evaluated_severity,
                draft.lat,
                draft.lng,
                draft.plus_code,
                draft.landmark,
                draft.verification_tier,
                draft.sachet_alert_id,
                draft.perception_json,
                json.dumps(draft.urgency_rubric),
                int(draft.is_safeguarded),
                int(supply_flagged),
                draft.ts,
                draft.ts,
            ),
        )

    def _insert_raw_report(
        self, conn: sqlite3.Connection, incident_id: str, draft: IncidentDraft
    ) -> None:
        conn.execute(
            sql.INSERT_RAW_REPORT,
            (
                draft.report_id,
                incident_id,
                draft.device_hash,
                draft.raw_text,
                draft.exif.model_dump_json(),
                draft.perception_json,
                int(draft.is_safeguarded),
                draft.lat,
                draft.lng,
                draft.ts,
            ),
        )

    def _update_corroborated_incident(
        self,
        conn: sqlite3.Connection,
        existing: Dict[str, Any],
        draft: IncidentDraft,
        supply_flagged: bool,
    ) -> tuple[int, Severity, bool, bool]:
        existing_sev: Severity = existing["final_severity"]
        escalated = SEVERITY_ORDER[draft.evaluated_severity] > SEVERITY_ORDER[existing_sev]
        merged_sev: Severity = draft.evaluated_severity if escalated else existing_sev
        merged_supply = supply_flagged or bool(existing["supply_cap_flagged"])
        merged_safeguard = draft.is_safeguarded or bool(existing["is_safeguarded"])

        if escalated:
            conn.execute(
                sql.UPDATE_INCIDENT_WITH_UPGRADE,
                (
                    merged_sev,
                    draft.verification_tier,
                    draft.sachet_alert_id,
                    draft.perception_json,
                    json.dumps(draft.urgency_rubric),
                    int(merged_safeguard),
                    int(merged_supply),
                    draft.ts,
                    existing["id"],
                ),
            )
        else:
            conn.execute(
                sql.UPDATE_INCIDENT_CORROBORATION_ONLY,
                (
                    draft.verification_tier,
                    draft.sachet_alert_id,
                    int(merged_safeguard),
                    int(merged_supply),
                    draft.ts,
                    existing["id"],
                ),
            )
        row = conn.execute(sql.SELECT_CORROBORATION_COUNT, (existing["id"],)).fetchone()
        return int(row["corroboration_count"]), merged_sev, escalated, merged_supply

    def _persist_tx(
        self,
        conn: sqlite3.Connection,
        draft: IncidentDraft,
        existing: Optional[Dict[str, Any]],
        supply_flagged: bool,
    ) -> ClusterOutcome:
        if existing is None:
            self._insert_incident(conn, draft, supply_flagged)
            target_id = draft.incident_id
            outcome = ClusterOutcome(
                incident_id=target_id,
                created=True,
                corroboration_count=1,
                final_severity=draft.evaluated_severity,
                escalated=False,
                supply_cap_flagged=supply_flagged,
            )
        else:
            target_id = existing["id"]
            count, merged_sev, escalated, merged_supply = self._update_corroborated_incident(
                conn, existing, draft, supply_flagged
            )
            outcome = ClusterOutcome(
                incident_id=target_id,
                created=False,
                corroboration_count=count,
                final_severity=merged_sev,
                escalated=escalated,
                supply_cap_flagged=merged_supply,
            )

        self._insert_raw_report(conn, target_id, draft)
        conn.commit()
        return outcome

    def cluster_and_persist_atomic(
        self,
        draft: IncidentDraft,
        radius_m: float = 300.0,
        window_minutes: int = 30,
        now: Optional[datetime] = None,
    ) -> ClusterOutcome:
        """Atomically cluster within 300m/30min and persist inside BEGIN IMMEDIATE."""
        ref_now = now or datetime.fromisoformat(draft.ts)
        cluster_cutoff = (ref_now - timedelta(minutes=window_minutes)).isoformat()
        supply_cutoff = (ref_now - timedelta(hours=SUPPLY_CAP_WINDOW_HOURS)).isoformat()

        conn = connect_sqlite(self.db_path)
        try:
            conn.execute(sql.BEGIN_IMMEDIATE)
            supply_flagged = (
                self._has_recent_supply_request(conn, draft, supply_cutoff)
                if draft.primary_category == "FOOD_WATER_SHORTAGE"
                else False
            )
            existing = self._find_matching_on_conn(
                conn, draft.primary_category, draft.lat, draft.lng, radius_m, cluster_cutoff
            )
            return self._persist_tx(conn, draft, existing, supply_flagged)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single incident row by ID, or None if not found."""
        with connect_sqlite(self.db_path) as conn:
            row = conn.execute(sql.SELECT_INCIDENT_BY_ID, (incident_id,)).fetchone()
        return dict(row) if row else None

    def get_latest_raw_report(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Fetch the most recent raw_report row for an incident."""
        with connect_sqlite(self.db_path) as conn:
            row = conn.execute(sql.SELECT_LATEST_RAW_REPORT, (incident_id,)).fetchone()
        return dict(row) if row else None

    def update_incident_after_refine(
        self,
        *,
        incident_id: str,
        final_severity: Severity,
        perception: CrisisPerceptionOutput,
        urgency_rubric: List[str],
        landmark: Optional[str],
        now: Optional[datetime] = None,
    ) -> None:
        """Update severity, perception, rubric, and landmark after slot refinement."""
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with connect_sqlite(self.db_path) as conn:
            conn.execute(
                sql.UPDATE_INCIDENT_AFTER_REFINE,
                (
                    final_severity,
                    perception.model_dump_json(),
                    json.dumps(urgency_rubric),
                    landmark,
                    ts,
                    incident_id,
                ),
            )

    def list_incidents(
        self,
        *,
        severity: Optional[str] = None,
        verification_tier: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Return paginated active incidents filtered by severity, tier, or category."""
        clauses = ["status = 'ACTIVE'"]
        params: List[Any] = []
        if severity:
            clauses.append("final_severity = ?")
            params.append(severity)
        if verification_tier:
            clauses.append("verification_tier = ?")
            params.append(verification_tier)
        if category:
            clauses.append("primary_category = ?")
            params.append(category)

        where_sql = " AND ".join(clauses)
        params.extend([min(max(limit, 1), 200), max(offset, 0)])
        with connect_sqlite(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM incidents WHERE {where_sql} ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]
