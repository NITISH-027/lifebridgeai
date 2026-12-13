"""End-to-end Stages 2-5 orchestration and Dual-Surface (Victim + Responder) projection."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import quote

from ..db import SQLiteStore
from ..kernel.contracts import (
    CrisisPerceptionOutput,
    ExifMetadata,
    LocationLayers,
    RefineRequest,
    ResponderView,
    SachetAlert,
    Severity,
    TriageResponse,
    VictimView,
)
from ..kernel.guardrails import (
    build_guardrails,
    coarsen_location_for_public,
    redact_pii_text,
)
from ..kernel.provenance import (
    build_evidence_citations,
    classify_provenance,
)
from ..kernel.resource_router import ResourceRepository, resolve_resources
from ..kernel.triage_engine import SEVERITY_ORDER, evaluate_severity
from .deduplicator import resolve_cluster_and_persist
from .gemini_perception import PerceptionGateway
from .sachet_sync import match_sachet_alert


MAX_SMS_BODY_LEN = 155
ALS_RED_FLAGS = frozenset(
    {
        "submerged_transformer",
        "downed_power_line",
        "unconscious",
        "severe_bleeding",
        "chest_pain",
        "fire_smoke",
        "structural_collapse",
    }
)


def _resolve_ambulance_tier(
    perception: CrisisPerceptionOutput, final_severity: str
) -> Optional[str]:
    """Escalate ambulance tier when deterministic kernel marks an incident CRITICAL."""
    if perception.ambulance_tier_needed not in (None, "NONE"):
        return perception.ambulance_tier_needed
    if final_severity != "CRITICAL":
        return perception.ambulance_tier_needed
    hazards = {h.strip().lower() for h in perception.secondary_hazards}
    if hazards & ALS_RED_FLAGS:
        return "ALS_CARDIAC_TRAUMA"
    return "BLS"


def _load_exif_for_incident(store: SQLiteStore, incident_id: str) -> ExifMetadata:
    raw_row = store.get_latest_raw_report(incident_id)
    if not raw_row:
        return ExifMetadata()
    return ExifMetadata.model_validate_json(raw_row["exif_json"])


def build_sms_fallback_uri(
    category: str,
    lat: Optional[float],
    lng: Optional[float],
    plus_code: Optional[str],
    vulnerable_groups: List[str],
) -> str:
    """Build a compact <=160-character sms:112 URI for 2G / offline fallback."""
    short_cat = category.split("_")[0]
    gps_part = f"GPS:{lat:.4f},{lng:.4f}" if lat is not None and lng is not None else "GPS:NONE"
    pl_part = f"PL:{plus_code}" if plus_code else ""
    vuln_part = "KIDS" if "children" in vulnerable_groups else ""
    body = " ".join(p for p in ["SOS LIFEBRIDGE", short_cat, gps_part, pl_part, vuln_part] if p)[
        :MAX_SMS_BODY_LEN
    ]
    return f"sms:112?body={quote(body)}"


def _project_dual_surface(
    *,
    incident_id: str,
    perception: CrisisPerceptionOutput,
    exif: ExifMetadata,
    location: LocationLayers,
    corroboration_count: int,
    supply_cap_flagged: bool,
    sachet_alert: Optional[SachetAlert],
    resource_repo: ResourceRepository,
    model_used: str = "gemini-3.8-flash",
    fallback_used: bool = False,
    final_severity_override: Optional[str] = None,
) -> TriageResponse:
    decision = evaluate_severity(perception, sachet_alert=sachet_alert)
    final_severity = final_severity_override or decision.final_severity

    provenance = classify_provenance(
        perception=perception,
        exif=exif,
        browser_lat=location.lat,
        browser_lng=location.lng,
        corroboration_count=corroboration_count,
    )
    helplines = resolve_resources(perception, resource_repo)
    guardrails = build_guardrails(perception)
    citations = build_evidence_citations(perception, exif)

    sms_uri = build_sms_fallback_uri(
        category=perception.primary_category,
        lat=location.lat,
        lng=location.lng,
        plus_code=location.plus_code,
        vulnerable_groups=list(perception.vulnerable_groups),
    )

    alert_badge = (
        f"{sachet_alert.severity} Alert — {sachet_alert.event_type}"
        if sachet_alert
        else None
    )

    victim_view = VictimView(
        incident_id=incident_id,
        primary_category=perception.primary_category,
        final_severity=final_severity,  # type: ignore[arg-type]
        summary_en=perception.summary_en,
        summary_hi=perception.summary_hi,
        immediate_steps=perception.immediate_steps[:4],
        do_not_do=guardrails.do_not_do,
        missing_critical_slots=perception.missing_critical_slots[:3],
        verified_helplines=helplines,
        sms_fallback_uri=sms_uri,
        bystander_rights_notice=guardrails.bystander_rights_notice,
        safeguarding_notice=guardrails.safeguarding_notice,
        sachet_alert_badge=alert_badge,
    )

    responder_view = ResponderView(
        incident_id=incident_id,
        primary_category=perception.primary_category,
        final_severity=final_severity,  # type: ignore[arg-type]
        urgency_rubric=decision.urgency_rubric,
        verification_tier=provenance.verification_tier,
        verification_badge=provenance.badge,
        verification_reason=provenance.reason,
        corroboration_count=corroboration_count,
        evidence_citations=citations,
        modality_contradiction_detected=perception.modality_contradiction_detected,
        contradiction_reason=perception.contradiction_reason,
        location=location,
        ambulance_tier_needed=_resolve_ambulance_tier(perception, final_severity),
        vulnerable_groups=perception.vulnerable_groups,
        estimated_victim_count=perception.estimated_victim_count,
        verified_helplines=helplines,
        do_not_do=guardrails.do_not_do,
        bystander_rights_notice=guardrails.bystander_rights_notice,
        is_safeguarded=guardrails.is_safeguarded,
        safeguarding_notice=guardrails.safeguarding_notice,
        supply_cap_flagged=supply_cap_flagged,
        sachet_alert=sachet_alert,
    )

    return TriageResponse(
        incident_id=incident_id,
        model_used=model_used,
        fallback_used=fallback_used,
        victim_view=victim_view,
        responder_view=responder_view,
    )


async def run_triage_pipeline(
    *,
    store: SQLiteStore,
    gateway: PerceptionGateway,
    resource_repo: ResourceRepository,
    text: Optional[str],
    image_bytes: Optional[bytes],
    image_mime: str,
    audio_bytes: Optional[bytes],
    audio_mime: str,
    exif: ExifMetadata,
    lat: Optional[float],
    lng: Optional[float],
    accuracy_m: Optional[float],
    plus_code: Optional[str],
    landmark: Optional[str],
    device_hash: str,
) -> TriageResponse:
    """Execute Stages 2-5 and return the unified Victim + Responder response."""
    perception_res = await gateway.perceive(
        text=text,
        image_bytes=image_bytes,
        image_mime=image_mime,
        audio_bytes=audio_bytes,
        audio_mime=audio_mime,
    )
    perception = perception_res.output

    effective_landmark = landmark or perception.spoken_landmark
    sachet_alert = match_sachet_alert(store, effective_landmark, lat=lat, lng=lng)
    decision = evaluate_severity(perception, sachet_alert=sachet_alert)
    guardrails = build_guardrails(perception)

    # Check if an existing cluster already has >=1 report so provenance reflects corroboration
    existing = store.find_matching_incident(
        category=perception.primary_category, lat=lat, lng=lng
    )
    projected_count = (int(existing["corroboration_count"]) + 1) if existing else 1

    provenance = classify_provenance(
        perception=perception,
        exif=exif,
        browser_lat=lat,
        browser_lng=lng,
        corroboration_count=projected_count,
    )

    cluster = resolve_cluster_and_persist(
        store=store,
        perception=perception,
        evaluated_severity=decision.final_severity,
        verification_tier=provenance.verification_tier,
        urgency_rubric=decision.urgency_rubric,
        is_safeguarded=guardrails.is_safeguarded,
        sachet_alert_id=sachet_alert.identifier if sachet_alert else None,
        lat=lat,
        lng=lng,
        plus_code=plus_code,
        landmark=effective_landmark,
        device_hash=device_hash,
        raw_text=text,
        exif=exif,
    )

    projected_perception = perception
    projected_exif = exif
    projected_location = LocationLayers(
        lat=lat,
        lng=lng,
        accuracy_m=accuracy_m,
        plus_code=plus_code,
        landmark=effective_landmark,
    )
    if not cluster.is_new_incident:
        persisted = store.get_incident(cluster.incident_id)
        if persisted is not None:
            projected_perception = CrisisPerceptionOutput.model_validate_json(
                persisted["perception_json"]
            )
            projected_location = LocationLayers(
                lat=persisted["lat"],
                lng=persisted["lng"],
                accuracy_m=accuracy_m,
                plus_code=persisted["plus_code"],
                landmark=persisted["landmark"],
            )

    return _project_dual_surface(
        incident_id=cluster.incident_id,
        perception=projected_perception,
        exif=projected_exif,
        location=projected_location,
        corroboration_count=cluster.corroboration_count,
        supply_cap_flagged=cluster.supply_cap_flagged,
        sachet_alert=sachet_alert,
        resource_repo=resource_repo,
        model_used=perception_res.model_used,
        fallback_used=perception_res.fallback_used,
        final_severity_override=cluster.merged_severity,
    )


async def refine_incident_pipeline(
    *,
    incident_id: str,
    slots: RefineRequest,
    store: SQLiteStore,
    gateway: PerceptionGateway,
    resource_repo: ResourceRepository,
) -> Optional[TriageResponse]:
    """Apply one-tap slot answers, re-run deterministic kernel, and update incident."""
    row = store.get_incident(incident_id)
    if row is None:
        return None

    current_perception = CrisisPerceptionOutput.model_validate_json(row["perception_json"])
    refined_res = await gateway.refine(current=current_perception, slots=slots)
    refined = refined_res.output
    exif = _load_exif_for_incident(store, incident_id)

    effective_landmark = slots.exact_location or row["landmark"]
    sachet_alert = match_sachet_alert(
        store, effective_landmark, lat=row["lat"], lng=row["lng"]
    )
    decision = evaluate_severity(refined, sachet_alert=sachet_alert)
    existing_sev: Severity = row["final_severity"]
    final_severity: Severity = (
        decision.final_severity
        if SEVERITY_ORDER[decision.final_severity] >= SEVERITY_ORDER[existing_sev]
        else existing_sev
    )

    store.update_incident_after_refine(
        incident_id=incident_id,
        final_severity=final_severity,
        perception=refined,
        urgency_rubric=decision.urgency_rubric,
        landmark=effective_landmark,
    )

    location = LocationLayers(
        lat=row["lat"],
        lng=row["lng"],
        plus_code=row["plus_code"],
        landmark=effective_landmark,
    )

    return _project_dual_surface(
        incident_id=incident_id,
        perception=refined,
        exif=exif,
        location=location,
        corroboration_count=int(row["corroboration_count"]),
        supply_cap_flagged=bool(row["supply_cap_flagged"]),
        sachet_alert=sachet_alert,
        resource_repo=resource_repo,
        model_used=refined_res.model_used,
        fallback_used=refined_res.fallback_used,
        final_severity_override=final_severity,
    )


def row_to_responder_view(
    row: Dict[str, Any],
    store: SQLiteStore,
    resource_repo: ResourceRepository,
) -> ResponderView:
    perception = CrisisPerceptionOutput.model_validate_json(row["perception_json"])
    exif = _load_exif_for_incident(store, row["id"])
    location = LocationLayers(
        lat=row["lat"],
        lng=row["lng"],
        plus_code=row["plus_code"],
        landmark=row["landmark"],
    )
    sachet_alert = match_sachet_alert(
        store, row["landmark"], lat=row["lat"], lng=row["lng"]
    )
    projected = _project_dual_surface(
        incident_id=row["id"],
        perception=perception,
        exif=exif,
        location=location,
        corroboration_count=int(row["corroboration_count"]),
        supply_cap_flagged=bool(row["supply_cap_flagged"]),
        sachet_alert=sachet_alert,
        resource_repo=resource_repo,
        final_severity_override=row["final_severity"],
    )
    return projected.responder_view


def build_export_packet(
    *,
    incident_id: str,
    mode: str,
    store: SQLiteStore,
    resource_repo: ResourceRepository,
) -> Optional[Dict[str, Any]]:
    row = store.get_incident(incident_id)
    if row is None:
        return None
    responder = row_to_responder_view(row, store, resource_repo)
    payload = responder.model_dump(mode="json")

    if mode == "authority":
        return {"export_mode": "authority", "incident": payload}

    # Public-safe share export: PII-scrubbed + coarsened coordinates
    coarsened = coarsen_location_for_public(
        responder.location, is_safeguarded=responder.is_safeguarded
    )
    payload["location"] = coarsened.model_dump(mode="json")
    for cit in payload["evidence_citations"]:
        cit["claim"] = redact_pii_text(cit["claim"])
        cit["evidence"] = redact_pii_text(cit["evidence"])

    return {"export_mode": "public", "incident": payload}
