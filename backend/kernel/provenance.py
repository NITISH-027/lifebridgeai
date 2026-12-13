"""Provenance, verification tier classification, and epistemic attribution."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Literal, Optional, Tuple

from .contracts import (
    CrisisPerceptionOutput,
    EpistemicAttribution,
    EvidenceCitation,
    ExifMetadata,
    ModalityFinding,
    VerificationTier,
)

EARTH_RADIUS_METERS = 6_371_000.0
MAX_VERIFIED_EXIF_AGE_HOURS = 2.0
STALE_EXIF_AGE_HOURS = 24.0
EXIF_GPS_MATCH_RADIUS_METERS = 500.0


@dataclass(frozen=True)
class ProvenanceAssessment:
    verification_tier: VerificationTier
    badge: Literal["GREEN", "AMBER", "RED_AMBER"]
    reason: str


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in meters between two WGS84 coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _compute_exif_age_hours(exif: ExifMetadata, ref_now: datetime) -> Optional[float]:
    if not (exif.exif_present and exif.date_time_original is not None):
        return None
    dto = exif.date_time_original
    if dto.tzinfo is None:
        dto = dto.replace(tzinfo=timezone.utc)
    return (ref_now - dto).total_seconds() / 3600.0


def _collect_forward_review_reasons(
    perception: CrisisPerceptionOutput, exif_age_hours: Optional[float]
) -> List[str]:
    reasons: List[str] = []
    if perception.is_likely_forwarded_message:
        reasons.append("forwarded-message markers")
    if exif_age_hours is not None and exif_age_hours > STALE_EXIF_AGE_HOURS:
        reasons.append(f"EXIF age {exif_age_hours:.1f}h > {int(STALE_EXIF_AGE_HOURS)}h")
    return reasons


def _exif_gps_matches_browser(
    exif: ExifMetadata, browser_lat: Optional[float], browser_lng: Optional[float]
) -> bool:
    if not (
        exif.exif_present
        and exif.gps_lat is not None
        and exif.gps_lng is not None
        and browser_lat is not None
        and browser_lng is not None
    ):
        return False
    return (
        haversine_meters(exif.gps_lat, exif.gps_lng, browser_lat, browser_lng)
        <= EXIF_GPS_MATCH_RADIUS_METERS
    )


def classify_provenance(
    perception: CrisisPerceptionOutput,
    exif: ExifMetadata,
    browser_lat: Optional[float],
    browser_lng: Optional[float],
    corroboration_count: int = 1,
    now: Optional[datetime] = None,
) -> ProvenanceAssessment:
    """Classify report provenance into one of four responder verification tiers."""
    ref_now = now or datetime.now(timezone.utc)
    exif_age_hours = _compute_exif_age_hours(exif, ref_now)

    if perception.modality_contradiction_detected:
        detail = perception.contradiction_reason or "Text conflicts with visual/audio evidence."
        return ProvenanceAssessment(
            verification_tier="MODALITY_CONTRADICTION",
            badge="RED_AMBER",
            reason=f"Modality disagreement: {detail}",
        )

    review_reasons = _collect_forward_review_reasons(perception, exif_age_hours)
    if review_reasons:
        return ProvenanceAssessment(
            verification_tier="POSSIBLE_FORWARD_REVIEW",
            badge="RED_AMBER",
            reason=f"Requires human review ({', '.join(review_reasons)}).",
        )

    if corroboration_count >= 2:
        return ProvenanceAssessment(
            verification_tier="CORROBORATED_MULTI_REPORT",
            badge="GREEN",
            reason=f"Corroborated by {corroboration_count} independent reports within 300m / 30min.",
        )

    is_fresh_exif = (
        exif_age_hours is not None and 0.0 <= exif_age_hours < MAX_VERIFIED_EXIF_AGE_HOURS
    )
    if is_fresh_exif and _exif_gps_matches_browser(exif, browser_lat, browser_lng):
        return ProvenanceAssessment(
            verification_tier="VERIFIED_LIVE_CAPTURE",
            badge="GREEN",
            reason="EXIF timestamp < 2h and EXIF GPS matches browser GPS.",
        )

    return ProvenanceAssessment(
        verification_tier="DIRECT_UNVERIFIED_MEDIA",
        badge="AMBER",
        reason="Direct upload without fresh matching EXIF; request one-tap live GPS pin.",
    )


def build_evidence_citations(
    perception: CrisisPerceptionOutput,
    exif: ExifMetadata,
) -> List[EvidenceCitation]:
    """Attach explicit epistemic attribution to every modality finding."""
    text_attr: EpistemicAttribution = (
        "Unverified Forward" if perception.is_likely_forwarded_message else "User-Reported"
    )
    visual_attr: EpistemicAttribution = (
        "Direct/EXIF" if exif.exif_present else "AI-Visual"
    )

    modality_groups: Tuple[
        Tuple[Literal["text", "visual", "audio"], List[ModalityFinding], EpistemicAttribution],
        ...,
    ] = (
        ("text", perception.text_claims, text_attr),
        ("visual", perception.visual_hazards, visual_attr),
        ("audio", perception.audio_cues, "User-Reported"),
    )

    return [
        EvidenceCitation(
            modality=modality,
            claim=finding.claim,
            evidence=finding.evidence,
            inferred_severity=finding.inferred_severity,
            attribution=attribution,
        )
        for modality, findings, attribution in modality_groups
        for finding in findings
    ]
