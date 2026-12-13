"""Unit tests for the pure-Python deterministic safety, provenance, routing, and guardrails kernel."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.kernel.contracts import (
    BilingualStep,
    CrisisPerceptionOutput,
    ExifMetadata,
    LocationLayers,
    ModalityFinding,
    SachetAlert,
)
from backend.kernel.guardrails import (
    build_guardrails,
    coarsen_location_for_public,
    redact_pii_text,
)
from backend.kernel.provenance import build_evidence_citations, classify_provenance
from backend.kernel.resource_router import JsonResourceRepository, resolve_resources
from backend.kernel.triage_engine import evaluate_severity

REPO = JsonResourceRepository(
    Path(__file__).resolve().parents[1] / "data" / "india_verified_resources.json"
)


def _sample_perception(**overrides) -> CrisisPerceptionOutput:
    base = dict(
        detected_language="en",
        is_likely_forwarded_message=False,
        primary_category="FLOOD_WATERLOGGING",
        secondary_hazards=[],
        text_claims=[
            ModalityFinding(
                claim="Water on street",
                evidence="user text",
                inferred_severity="LOW",
            )
        ],
        visual_hazards=[],
        audio_cues=[],
        vulnerable_groups=[],
        missing_critical_slots=["exact_location"],
        immediate_steps=[BilingualStep(step_en="Stay safe", step_hi="सुरक्षित रहें")],
        summary_en="Flood report",
        summary_hi="बाढ़ की रिपोर्ट",
    )
    base.update(overrides)
    return CrisisPerceptionOutput(**base)


def test_calm_text_cannot_suppress_lethal_visual_or_red_flag():
    p = _sample_perception(
        secondary_hazards=["submerged_transformer"],
        visual_hazards=[
            ModalityFinding(
                claim="Submerged electric pole sparking",
                evidence="image_region: bottom-left",
                inferred_severity="CRITICAL",
            )
        ],
        vulnerable_groups=["children"],
    )
    decision = evaluate_severity(
        p,
        sachet_alert=SachetAlert(
            identifier="S1",
            event_type="Heavy Rain",
            severity="Red",
            area_desc="Chennai",
            polygon_or_district="Chennai",
        ),
    )
    assert decision.final_severity == "CRITICAL"
    assert any("Hard Red Flag" in r for r in decision.urgency_rubric)
    assert any("SACHET" in r for r in decision.urgency_rubric)


def test_provenance_all_four_tiers():
    now = datetime.now(timezone.utc)
    p = _sample_perception()

    # 1. VERIFIED_LIVE_CAPTURE
    live = classify_provenance(
        p,
        ExifMetadata(
            exif_present=True,
            date_time_original=now - timedelta(minutes=20),
            gps_lat=13.0827,
            gps_lng=80.2707,
        ),
        browser_lat=13.0828,
        browser_lng=80.2708,
        now=now,
    )
    assert live.verification_tier == "VERIFIED_LIVE_CAPTURE"
    assert live.badge == "GREEN"

    # 2. CORROBORATED_MULTI_REPORT
    corrob = classify_provenance(p, ExifMetadata(), 13.08, 80.27, corroboration_count=2, now=now)
    assert corrob.verification_tier == "CORROBORATED_MULTI_REPORT"

    # 3. DIRECT_UNVERIFIED_MEDIA
    direct = classify_provenance(p, ExifMetadata(exif_present=False), 13.08, 80.27, now=now)
    assert direct.verification_tier == "DIRECT_UNVERIFIED_MEDIA"
    assert direct.badge == "AMBER"

    # 4. POSSIBLE_FORWARD_REVIEW
    fwd = classify_provenance(
        _sample_perception(is_likely_forwarded_message=True),
        ExifMetadata(),
        13.08,
        80.27,
        now=now,
    )
    assert fwd.verification_tier == "POSSIBLE_FORWARD_REVIEW"
    assert fwd.badge == "RED_AMBER"

    # 5. MODALITY_CONTRADICTION
    contradiction = classify_provenance(
        _sample_perception(
            modality_contradiction_detected=True,
            contradiction_reason="Text says minor puddle; photo shows submerged transformer.",
        ),
        ExifMetadata(),
        13.08,
        80.27,
        now=now,
    )
    assert contradiction.verification_tier == "MODALITY_CONTRADICTION"
    assert contradiction.badge == "RED_AMBER"


def test_epistemic_attribution_preserves_independent_modalities():
    p = _sample_perception(
        visual_hazards=[
            ModalityFinding(claim="Power line", evidence="bbox", inferred_severity="CRITICAL")
        ],
        audio_cues=[
            ModalityFinding(claim="Screaming", evidence="00:02", inferred_severity="HIGH")
        ],
    )
    citations = build_evidence_citations(p, ExifMetadata(exif_present=True))
    assert {c.modality for c in citations} == {"text", "visual", "audio"}
    visual = next(c for c in citations if c.modality == "visual")
    assert visual.attribution == "Direct/EXIF"


def test_deterministic_india_resource_router():
    road = _sample_perception(
        primary_category="ROAD_ACCIDENT",
        road_type="national_highway",
        vulnerable_groups=["children"],
    )
    phones = [r.phone for r in resolve_resources(road, REPO)]
    assert phones == ["1033", "108", "112", "1098"]

    maternal = _sample_perception(
        primary_category="MEDICAL_EMERGENCY",
        ambulance_tier_needed="MATERNAL_102",
    )
    assert [r.phone for r in resolve_resources(maternal, REPO)] == ["102", "108", "112"]

    gas = _sample_perception(
        primary_category="FIRE_GAS_LEAK",
        secondary_hazards=["gas_leak"],
    )
    assert [r.phone for r in resolve_resources(gas, REPO)] == ["1906", "112"]


def test_guardrails_rah_veer_and_safeguarding_redaction():
    road_g = build_guardrails(_sample_perception(primary_category="ROAD_ACCIDENT"))
    assert road_g.bystander_rights_notice is not None
    assert "1.5" in road_g.bystander_rights_notice
    assert any("helmet" in d.lower() for d in road_g.do_not_do)

    missing_g = build_guardrails(_sample_perception(primary_category="MISSING_PERSON"))
    assert missing_g.is_safeguarded is True
    assert missing_g.safeguarding_notice is not None

    scrubbed = redact_pii_text("My name is Ramesh Kumar, call 9876543210 at House No 42B")
    assert "9876543210" not in scrubbed
    assert "Ramesh Kumar" not in scrubbed
    assert "[REDACTED]" in scrubbed

    coarsened = coarsen_location_for_public(
        LocationLayers(lat=13.0827, lng=80.2707, plus_code="7M5233MC+3R", landmark="Anna Nagar"),
        is_safeguarded=True,
    )
    assert coarsened.lat is None
    assert coarsened.plus_code == "[REDACTED_SAFEGUARDED]"

    public_grid = coarsen_location_for_public(
        LocationLayers(
            lat=13.0827,
            lng=80.2707,
            plus_code="7M5233MC+3R",
            landmark="My name is Ramesh Kumar at House No 12",
        ),
        is_safeguarded=False,
    )
    assert public_grid.accuracy_m == 500.0
    assert public_grid.plus_code == "7M5233++"
    assert "Ramesh Kumar" not in (public_grid.landmark or "")
