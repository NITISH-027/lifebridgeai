"""Thin persistence facade delegating to backend.storage modules."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from .kernel.contracts import (
    Category,
    CrisisPerceptionOutput,
    SachetAlert,
    Severity,
    VerifiedResource,
)
from .storage.incidents import (
    ClusterOutcome,
    IncidentDraft,
    IncidentRepository,
    build_incident_draft,
)
from .storage.resources import ResourceAndAlertRepository
from .storage.schema import init_schema


class SQLiteStore:
    """Facade combining incident, resource, and SACHET alert repositories."""

    def __init__(self, db_path: str = "lifebridge.db") -> None:
        self.db_path = db_path
        init_schema(db_path)
        self._incidents = IncidentRepository(db_path)
        self._resources = ResourceAndAlertRepository(db_path)

    def seed_verified_resources(self, resources: List[VerifiedResource]) -> None:
        """Upsert the deterministic India emergency helpline and NGO registry."""
        self._resources.seed_verified_resources(resources)

    def list_verified_resources(self) -> List[VerifiedResource]:
        """Return all seeded verified emergency resources."""
        return self._resources.list_verified_resources()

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
        return self._incidents.find_matching_incident(
            category, lat, lng, radius_m=radius_m, window_minutes=window_minutes, now=now
        )

    def cluster_and_persist_atomic(
        self,
        draft: IncidentDraft,
        radius_m: float = 300.0,
        window_minutes: int = 30,
        now: Optional[datetime] = None,
    ) -> ClusterOutcome:
        """Atomically cluster within 300m/30min and persist inside BEGIN IMMEDIATE."""
        return self._incidents.cluster_and_persist_atomic(
            draft, radius_m=radius_m, window_minutes=window_minutes, now=now
        )

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single incident row by ID, or None if not found."""
        return self._incidents.get_incident(incident_id)

    def get_latest_raw_report(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Fetch the most recent raw_report row for an incident."""
        return self._incidents.get_latest_raw_report(incident_id)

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
        self._incidents.update_incident_after_refine(
            incident_id=incident_id,
            final_severity=final_severity,
            perception=perception,
            urgency_rubric=urgency_rubric,
            landmark=landmark,
            now=now,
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
        return self._incidents.list_incidents(
            severity=severity,
            verification_tier=verification_tier,
            category=category,
            limit=limit,
            offset=offset,
        )

    def upsert_sachet_alerts(self, alerts: List[SachetAlert], etag: Optional[str]) -> None:
        """Store or refresh parsed NDMA SACHET alerts with their ETag."""
        self._resources.upsert_sachet_alerts(alerts, etag)

    def get_cached_etag(self) -> Optional[str]:
        """Return the most recently stored SACHET ETag, if any."""
        return self._resources.get_cached_etag()

    def list_sachet_alerts(self, district: Optional[str] = None) -> List[SachetAlert]:
        """Return up to 50 cached SACHET alerts, optionally filtered by district."""
        return self._resources.list_sachet_alerts(district)

    def health_check(self) -> Dict[str, Any]:
        """Return row counts across resources, incidents, and cached SACHET alerts."""
        return self._resources.health_check()


__all__ = ["ClusterOutcome", "IncidentDraft", "SQLiteStore", "build_incident_draft"]
