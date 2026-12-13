"""Persistence for verified India helplines, SACHET alert cache, and health checks."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..kernel.contracts import SachetAlert, VerifiedResource
from . import sql
from .schema import connect_sqlite


class ResourceAndAlertRepository:
    """Manages verified_resources, sachet_alerts_cache, and database health metrics."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def seed_verified_resources(self, resources: List[VerifiedResource]) -> None:
        """Upsert the deterministic India emergency helpline and NGO registry."""
        with connect_sqlite(self.db_path) as conn:
            for r in resources:
                conn.execute(
                    sql.UPSERT_VERIFIED_RESOURCE,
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
        """Return all seeded verified emergency resources."""
        with connect_sqlite(self.db_path) as conn:
            rows = conn.execute(sql.SELECT_VERIFIED_RESOURCES).fetchall()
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

    def upsert_sachet_alerts(self, alerts: List[SachetAlert], etag: Optional[str]) -> None:
        """Store or refresh parsed NDMA SACHET alerts with their ETag."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with connect_sqlite(self.db_path) as conn:
            for a in alerts:
                conn.execute(
                    sql.UPSERT_SACHET_ALERT,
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
        """Return the most recently stored SACHET ETag, if any."""
        with connect_sqlite(self.db_path) as conn:
            row = conn.execute(sql.SELECT_LATEST_ETAG).fetchone()
        return row["etag"] if row else None

    def list_sachet_alerts(self, district: Optional[str] = None) -> List[SachetAlert]:
        """Return up to 50 cached SACHET alerts, optionally filtered by district."""
        with connect_sqlite(self.db_path) as conn:
            if district:
                like = f"%{district.strip()}%"
                rows = conn.execute(sql.SELECT_SACHET_BY_DISTRICT, (like, like)).fetchall()
            else:
                rows = conn.execute(sql.SELECT_SACHET_RECENT).fetchall()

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
        """Return row counts across resources, incidents, and cached SACHET alerts."""
        with connect_sqlite(self.db_path) as conn:
            res_count = conn.execute(sql.COUNT_VERIFIED_RESOURCES).fetchone()["c"]
            inc_count = conn.execute(sql.COUNT_INCIDENTS).fetchone()["c"]
            alert_count = conn.execute(sql.COUNT_SACHET_ALERTS).fetchone()["c"]
        return {
            "db": "ok",
            "verified_resources": res_count,
            "incidents": inc_count,
            "sachet_alerts_cached": alert_count,
        }
