"""SQLite persistence layer with Haversine clustering queries and SACHET alert cache."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .kernel.contracts import (
    Category,
    CrisisPerceptionOutput,
    ExifMetadata,
    SachetAlert,
    Severity,
    VerificationTier,
    VerifiedResource,
)
from .kernel.provenance import haversine_meters


class SQLiteStore:
    """Thread-safe SQLite repository for incidents, raw_reports, resources, and SACHET cache."""

    def __init__(self, db_path: str = "lifebridge.db") -> None:
        self.db_path = db_path
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    primary_category TEXT NOT NULL,
                    final_severity TEXT NOT NULL,
                    lat REAL,
                    lng REAL,
                    plus_code TEXT,
                    landmark TEXT,
                    corroboration_count INTEGER NOT NULL DEFAULT 1,
                    verification_tier TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    sachet_alert_id TEXT,
                    perception_json TEXT NOT NULL,
                    urgency_rubric_json TEXT NOT NULL,
                    is_safeguarded INTEGER NOT NULL DEFAULT 0,
                    supply_cap_flagged INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_incidents_cluster
                    ON incidents (primary_category, status, created_at);

                CREATE TABLE IF NOT EXISTS raw_reports (
                    id TEXT PRIMARY KEY,
                    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
                    device_hash TEXT NOT NULL,
                    raw_text TEXT,
                    exif_json TEXT NOT NULL,
                    perception_json TEXT NOT NULL,
                    is_safeguarded INTEGER NOT NULL DEFAULT 0,
                    lat REAL,
                    lng REAL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_raw_reports_device
                    ON raw_reports (device_hash, created_at);

                CREATE TABLE IF NOT EXISTS verified_resources (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category_tags_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    district TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    sms_supported INTEGER NOT NULL DEFAULT 0,
                    is_24x7 INTEGER NOT NULL DEFAULT 1,
                    verified_source TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sachet_alerts_cache (
                    identifier TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    area_desc TEXT NOT NULL,
                    polygon_or_district TEXT NOT NULL,
                    expires_at TEXT,
                    etag TEXT,
                    fetched_at TEXT NOT NULL
                );
                """
            )

    def seed_verified_resources(self, resources: List[VerifiedResource]) -> None:
        with self._connect() as conn:
            for r in resources:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO verified_resources
                    (id, name, category_tags_json, state, district, phone, sms_supported, is_24x7, verified_source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r.id,
                        r.name,
                        json.dumps(r.category_tags),
                        r.state,
                        r.district,
                        r.phone,
                        int(r.sms_supported),
                        int(r.is_24x7),
                        r.verified_source,
                    ),
                )

    def list_verified_resources(self) -> List[VerifiedResource]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM verified_resources").fetchall()
        return [
            VerifiedResource(
                id=row["id"],
                name=row["name"],
                category_tags=json.loads(row["category_tags_json"]),
                state=row["state"],
                district=row["district"],
                phone=row["phone"],
                sms_supported=bool(row["sms_supported"]),
                is_24x7=bool(row["is_24x7"]),
                verified_source=row["verified_source"],
            )
            for row in rows
        ]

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

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM incidents
                WHERE primary_category = ?
                  AND status = 'ACTIVE'
                  AND created_at >= ?
                  AND lat IS NOT NULL
                  AND lng IS NOT NULL
                ORDER BY created_at DESC
                """,
                (category, cutoff),
            ).fetchall()

        for row in rows:
            dist = haversine_meters(lat, lng, row["lat"], row["lng"])
            if dist <= radius_m:
                return dict(row)
        return None

    def has_recent_supply_request(
        self,
        device_hash: str,
        lat: Optional[float],
        lng: Optional[float],
        hours: int = 12,
        now: Optional[datetime] = None,
    ) -> bool:
        """Flag repeated FOOD_WATER_SHORTAGE requests from same device or coordinate within 12h."""
        ref_now = now or datetime.now(timezone.utc)
        cutoff = (ref_now - timedelta(hours=hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.device_hash, r.lat, r.lng, i.primary_category
                FROM raw_reports r
                JOIN incidents i ON i.id = r.incident_id
                WHERE i.primary_category = 'FOOD_WATER_SHORTAGE'
                  AND r.created_at >= ?
                """,
                (cutoff,),
            ).fetchall()

        for row in rows:
            if row["device_hash"] == device_hash:
                return True
            if (
                lat is not None
                and lng is not None
                and row["lat"] is not None
                and row["lng"] is not None
                and haversine_meters(lat, lng, row["lat"], row["lng"]) <= 50.0
            ):
                return True
        return False

    def create_incident_and_report(
        self,
        *,
        incident_id: str,
        primary_category: Category,
        final_severity: Severity,
        lat: Optional[float],
        lng: Optional[float],
        plus_code: Optional[str],
        landmark: Optional[str],
        verification_tier: VerificationTier,
        sachet_alert_id: Optional[str],
        perception: CrisisPerceptionOutput,
        urgency_rubric: List[str],
        is_safeguarded: bool,
        supply_cap_flagged: bool,
        device_hash: str,
        raw_text: Optional[str],
        exif: ExifMetadata,
        now: Optional[datetime] = None,
    ) -> str:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        report_id = str(uuid.uuid4())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO incidents (
                    id, primary_category, final_severity, lat, lng, plus_code, landmark,
                    corroboration_count, verification_tier, status, sachet_alert_id,
                    perception_json, urgency_rubric_json, is_safeguarded, supply_cap_flagged,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    primary_category,
                    final_severity,
                    lat,
                    lng,
                    plus_code,
                    landmark,
                    verification_tier,
                    sachet_alert_id,
                    perception.model_dump_json(),
                    json.dumps(urgency_rubric),
                    int(is_safeguarded),
                    int(supply_cap_flagged),
                    ts,
                    ts,
                ),
            )
            conn.execute(
                """
                INSERT INTO raw_reports (
                    id, incident_id, device_hash, raw_text, exif_json,
                    perception_json, is_safeguarded, lat, lng, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    incident_id,
                    device_hash,
                    raw_text,
                    exif.model_dump_json(),
                    perception.model_dump_json(),
                    int(is_safeguarded),
                    lat,
                    lng,
                    ts,
                ),
            )
        return report_id

    def attach_corroborating_report(
        self,
        *,
        incident_id: str,
        final_severity: Severity,
        verification_tier: VerificationTier,
        sachet_alert_id: Optional[str],
        perception: CrisisPerceptionOutput,
        urgency_rubric: List[str],
        is_safeguarded: bool,
        supply_cap_flagged: bool,
        device_hash: str,
        raw_text: Optional[str],
        exif: ExifMetadata,
        lat: Optional[float],
        lng: Optional[float],
        now: Optional[datetime] = None,
    ) -> Tuple[str, int]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        report_id = str(uuid.uuid4())
        sev_rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT final_severity, is_safeguarded, supply_cap_flagged FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            should_upgrade = (
                existing is None
                or sev_rank[final_severity] > sev_rank.get(existing["final_severity"], 0)
            )
            if should_upgrade:
                conn.execute(
                    """
                    UPDATE incidents
                    SET corroboration_count = corroboration_count + 1,
                        final_severity = ?,
                        verification_tier = ?,
                        sachet_alert_id = COALESCE(?, sachet_alert_id),
                        perception_json = ?,
                        urgency_rubric_json = ?,
                        is_safeguarded = ?,
                        supply_cap_flagged = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        final_severity,
                        verification_tier,
                        sachet_alert_id,
                        perception.model_dump_json(),
                        json.dumps(urgency_rubric),
                        int(is_safeguarded or (existing and existing["is_safeguarded"])),
                        int(supply_cap_flagged or (existing and existing["supply_cap_flagged"])),
                        ts,
                        incident_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE incidents
                    SET corroboration_count = corroboration_count + 1,
                        verification_tier = ?,
                        sachet_alert_id = COALESCE(?, sachet_alert_id),
                        is_safeguarded = is_safeguarded OR ?,
                        supply_cap_flagged = supply_cap_flagged OR ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        verification_tier,
                        sachet_alert_id,
                        int(is_safeguarded),
                        int(supply_cap_flagged),
                        ts,
                        incident_id,
                    ),
                )
            conn.execute(
                """
                INSERT INTO raw_reports (
                    id, incident_id, device_hash, raw_text, exif_json,
                    perception_json, is_safeguarded, lat, lng, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    incident_id,
                    device_hash,
                    raw_text,
                    exif.model_dump_json(),
                    perception.model_dump_json(),
                    int(is_safeguarded),
                    lat,
                    lng,
                    ts,
                ),
            )
            row = conn.execute(
                "SELECT corroboration_count FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
        return report_id, int(row["corroboration_count"])

    def cluster_and_persist_atomic(
        self,
        *,
        new_incident_id: str,
        primary_category: Category,
        evaluated_severity: Severity,
        severity_order: Dict[str, int],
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
        perception: CrisisPerceptionOutput,
        radius_m: float = 300.0,
        window_minutes: int = 30,
        now: Optional[datetime] = None,
    ) -> Tuple[str, bool, int, Severity, bool]:
        """Atomically match 300m/30min cluster and create or attach inside BEGIN IMMEDIATE."""
        ref_now = now or datetime.now(timezone.utc)
        ts = ref_now.isoformat()
        report_id = str(uuid.uuid4())
        cluster_cutoff = (ref_now - timedelta(minutes=window_minutes)).isoformat()
        supply_cutoff = (ref_now - timedelta(hours=12)).isoformat()

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")

            supply_cap_flagged = False
            if primary_category == "FOOD_WATER_SHORTAGE":
                supply_rows = conn.execute(
                    """
                    SELECT r.device_hash, r.lat, r.lng
                    FROM raw_reports r
                    JOIN incidents i ON i.id = r.incident_id
                    WHERE i.primary_category = 'FOOD_WATER_SHORTAGE'
                      AND r.created_at >= ?
                    """,
                    (supply_cutoff,),
                ).fetchall()
                for srow in supply_rows:
                    if srow["device_hash"] == device_hash or (
                        lat is not None
                        and lng is not None
                        and srow["lat"] is not None
                        and srow["lng"] is not None
                        and haversine_meters(lat, lng, srow["lat"], srow["lng"]) <= 50.0
                    ):
                        supply_cap_flagged = True
                        break

            existing = None
            if lat is not None and lng is not None:
                cand_rows = conn.execute(
                    """
                    SELECT * FROM incidents
                    WHERE primary_category = ?
                      AND status = 'ACTIVE'
                      AND created_at >= ?
                      AND lat IS NOT NULL
                      AND lng IS NOT NULL
                    ORDER BY created_at DESC
                    """,
                    (primary_category, cluster_cutoff),
                ).fetchall()
                for crow in cand_rows:
                    if haversine_meters(lat, lng, crow["lat"], crow["lng"]) <= radius_m:
                        existing = dict(crow)
                        break

            if existing is None:
                conn.execute(
                    """
                    INSERT INTO incidents (
                        id, primary_category, final_severity, lat, lng, plus_code, landmark,
                        corroboration_count, verification_tier, status, sachet_alert_id,
                        perception_json, urgency_rubric_json, is_safeguarded, supply_cap_flagged,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_incident_id,
                        primary_category,
                        evaluated_severity,
                        lat,
                        lng,
                        plus_code,
                        landmark,
                        verification_tier,
                        sachet_alert_id,
                        perception.model_dump_json(),
                        json.dumps(urgency_rubric),
                        int(is_safeguarded),
                        int(supply_cap_flagged),
                        ts,
                        ts,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO raw_reports (
                        id, incident_id, device_hash, raw_text, exif_json,
                        perception_json, is_safeguarded, lat, lng, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_id,
                        new_incident_id,
                        device_hash,
                        raw_text,
                        exif.model_dump_json(),
                        perception.model_dump_json(),
                        int(is_safeguarded),
                        lat,
                        lng,
                        ts,
                    ),
                )
                conn.commit()
                return new_incident_id, True, 1, evaluated_severity, supply_cap_flagged

            existing_sev: Severity = existing["final_severity"]
            should_upgrade = (
                severity_order[evaluated_severity] > severity_order[existing_sev]
            )
            merged_sev: Severity = evaluated_severity if should_upgrade else existing_sev
            merged_supply = supply_cap_flagged or bool(existing["supply_cap_flagged"])
            merged_safeguard = is_safeguarded or bool(existing["is_safeguarded"])

            if should_upgrade:
                conn.execute(
                    """
                    UPDATE incidents
                    SET corroboration_count = corroboration_count + 1,
                        final_severity = ?,
                        verification_tier = ?,
                        sachet_alert_id = COALESCE(?, sachet_alert_id),
                        perception_json = ?,
                        urgency_rubric_json = ?,
                        is_safeguarded = ?,
                        supply_cap_flagged = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        merged_sev,
                        verification_tier,
                        sachet_alert_id,
                        perception.model_dump_json(),
                        json.dumps(urgency_rubric),
                        int(merged_safeguard),
                        int(merged_supply),
                        ts,
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE incidents
                    SET corroboration_count = corroboration_count + 1,
                        verification_tier = ?,
                        sachet_alert_id = COALESCE(?, sachet_alert_id),
                        is_safeguarded = ?,
                        supply_cap_flagged = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        verification_tier,
                        sachet_alert_id,
                        int(merged_safeguard),
                        int(merged_supply),
                        ts,
                        existing["id"],
                    ),
                )
            conn.execute(
                """
                INSERT INTO raw_reports (
                    id, incident_id, device_hash, raw_text, exif_json,
                    perception_json, is_safeguarded, lat, lng, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    existing["id"],
                    device_hash,
                    raw_text,
                    exif.model_dump_json(),
                    perception.model_dump_json(),
                    int(is_safeguarded),
                    lat,
                    lng,
                    ts,
                ),
            )
            row = conn.execute(
                "SELECT corroboration_count FROM incidents WHERE id = ?", (existing["id"],)
            ).fetchone()
            conn.commit()
            return existing["id"], False, int(row["corroboration_count"]), merged_sev, merged_supply
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_latest_raw_report(self, incident_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM raw_reports WHERE incident_id = ? ORDER BY created_at DESC LIMIT 1",
                (incident_id,),
            ).fetchone()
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
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE incidents
                SET final_severity = ?,
                    perception_json = ?,
                    urgency_rubric_json = ?,
                    landmark = COALESCE(?, landmark),
                    updated_at = ?
                WHERE id = ?
                """,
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
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM incidents WHERE {where_sql} ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_sachet_alerts(self, alerts: List[SachetAlert], etag: Optional[str]) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for a in alerts:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO sachet_alerts_cache
                    (identifier, event_type, severity, area_desc, polygon_or_district, expires_at, etag, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a.identifier,
                        a.event_type,
                        a.severity,
                        a.area_desc,
                        a.polygon_or_district,
                        a.expires_at.isoformat() if a.expires_at else None,
                        etag or a.etag,
                        now_iso,
                    ),
                )

    def get_cached_etag(self) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT etag FROM sachet_alerts_cache WHERE etag IS NOT NULL ORDER BY fetched_at DESC LIMIT 1"
            ).fetchone()
        return row["etag"] if row else None

    def list_sachet_alerts(self, district: Optional[str] = None) -> List[SachetAlert]:
        with self._connect() as conn:
            if district:
                like = f"%{district.strip()}%"
                rows = conn.execute(
                    """
                    SELECT * FROM sachet_alerts_cache
                    WHERE area_desc LIKE ? OR polygon_or_district LIKE ?
                    ORDER BY fetched_at DESC
                    LIMIT 50
                    """,
                    (like, like),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM sachet_alerts_cache ORDER BY fetched_at DESC LIMIT 50"
                ).fetchall()

        return [
            SachetAlert(
                identifier=r["identifier"],
                event_type=r["event_type"],
                severity=r["severity"],
                area_desc=r["area_desc"],
                polygon_or_district=r["polygon_or_district"],
                expires_at=datetime.fromisoformat(r["expires_at"]) if r["expires_at"] else None,
                etag=r["etag"],
                fetched_at=datetime.fromisoformat(r["fetched_at"]) if r["fetched_at"] else None,
            )
            for r in rows
        ]

    def health_check(self) -> Dict[str, Any]:
        with self._connect() as conn:
            res_count = conn.execute("SELECT COUNT(*) AS c FROM verified_resources").fetchone()["c"]
            inc_count = conn.execute("SELECT COUNT(*) AS c FROM incidents").fetchone()["c"]
            alert_count = conn.execute("SELECT COUNT(*) AS c FROM sachet_alerts_cache").fetchone()["c"]
        return {
            "db": "ok",
            "verified_resources": res_count,
            "incidents": inc_count,
            "sachet_alerts_cached": alert_count,
        }
