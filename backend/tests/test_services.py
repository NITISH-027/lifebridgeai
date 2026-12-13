"""Tests for 300m/30min deduplication, 12h supply cap, SACHET ETag sync, and API tracer bullet."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.db import SQLiteStore, build_incident_draft
from backend.kernel.contracts import (
    BilingualStep,
    CrisisPerceptionOutput,
    ExifMetadata,
    ModalityFinding,
    RefineRequest,
)
from backend.main import create_app
from backend.services.gemini_perception import (
    PerceptionGateway,
    PerceptionResult,
    _apply_slot_refinement_locally,
    _deterministic_fallback_perception,
)
from backend.services.sachet_sync import sync_sachet_feed


class StubPerceptionGateway:
    async def perceive(self, *, text, image_bytes, image_mime, audio_bytes, audio_mime):
        return PerceptionResult(
            output=CrisisPerceptionOutput(
                detected_language="hinglish",
                is_likely_forwarded_message=False,
                primary_category="FLOOD_WATERLOGGING",
                secondary_hazards=["submerged_transformer"],
                text_claims=[
                    ModalityFinding(
                        claim="Flood water near street",
                        evidence='text: "paani bhar gaya"',
                        inferred_severity="MEDIUM",
                    )
                ],
                visual_hazards=[
                    ModalityFinding(
                        claim="Submerged transformer in standing water",
                        evidence="image: bottom-right",
                        inferred_severity="CRITICAL",
                    )
                ],
                audio_cues=[],
                vulnerable_groups=["children"],
                spoken_landmark="T Nagar Chennai",
                missing_critical_slots=["water_rising", "victim_count"],
                immediate_steps=[
                    BilingualStep(
                        step_en="Stay away from electric poles.",
                        step_hi="बिजली के खंभों से दूर रहें।",
                    )
                ],
                summary_en="Flooding with submerged transformer and children nearby.",
                summary_hi="जलभराव और डूबा हुआ ट्रांसफार्मर, पास में बच्चे हैं।",
            ),
            model_used="stub-test-model",
            fallback_used=False,
        )

    async def refine(self, *, current, slots):
        return PerceptionResult(
            output=_apply_slot_refinement_locally(current, slots),
            model_used="stub-test-model",
            fallback_used=False,
        )


def test_deduplication_300m_and_supply_cap(tmp_path: Path):
    import asyncio

    store = SQLiteStore(str(tmp_path / "test.db"))
    p = asyncio.run(
        StubPerceptionGateway().perceive(
            text="flood", image_bytes=None, image_mime="image/webp", audio_bytes=None, audio_mime="audio/webm"
        )
    ).output
    now = datetime.now(timezone.utc)

    r1 = store.cluster_and_persist_atomic(
        build_incident_draft(
            perception=p,
            evaluated_severity="CRITICAL",
            verification_tier="DIRECT_UNVERIFIED_MEDIA",
            urgency_rubric=["+3 Hard Red Flag"],
            is_safeguarded=False,
            sachet_alert_id=None,
            lat=13.0827,
            lng=80.2707,
            plus_code="7M5233MC+3R",
            landmark="T Nagar",
            device_hash="dev-1",
            raw_text="flood 1",
            exif=ExifMetadata(),
            now=now,
        ),
        now=now,
    )
    # 100m away within 5 minutes -> should merge
    r2 = store.cluster_and_persist_atomic(
        build_incident_draft(
            perception=p,
            evaluated_severity="HIGH",
            verification_tier="CORROBORATED_MULTI_REPORT",
            urgency_rubric=["+2 Corroborated"],
            is_safeguarded=False,
            sachet_alert_id=None,
            lat=13.0834,
            lng=80.2712,
            plus_code="7M5233MC+3R",
            landmark="T Nagar",
            device_hash="dev-2",
            raw_text="flood 2",
            exif=ExifMetadata(),
            now=now + timedelta(minutes=5),
        ),
        now=now + timedelta(minutes=5),
    )
    assert r1.created is True
    assert r2.created is False
    assert r2.incident_id == r1.incident_id
    assert r2.corroboration_count == 2
    assert r2.final_severity == "CRITICAL"

    # Food shortage 12-hour duplicate cap
    food_p = p.model_copy(update={"primary_category": "FOOD_WATER_SHORTAGE", "secondary_hazards": []})
    f1 = store.cluster_and_persist_atomic(
        build_incident_draft(
            perception=food_p,
            evaluated_severity="MEDIUM",
            verification_tier="DIRECT_UNVERIFIED_MEDIA",
            urgency_rubric=[],
            is_safeguarded=False,
            sachet_alert_id=None,
            lat=12.9716,
            lng=77.5946,
            plus_code="7J4V",
            landmark="BLR",
            device_hash="dev-food",
            raw_text="need food",
            exif=ExifMetadata(),
            now=now,
        ),
        now=now,
    )
    f2 = store.cluster_and_persist_atomic(
        build_incident_draft(
            perception=food_p,
            evaluated_severity="MEDIUM",
            verification_tier="DIRECT_UNVERIFIED_MEDIA",
            urgency_rubric=[],
            is_safeguarded=False,
            sachet_alert_id=None,
            lat=12.9716,
            lng=77.5946,
            plus_code="7J4V",
            landmark="BLR",
            device_hash="dev-food",
            raw_text="need food again",
            exif=ExifMetadata(),
            now=now + timedelta(hours=2),
        ),
        now=now + timedelta(hours=2),
    )
    assert f1.supply_cap_flagged is False
    assert f2.supply_cap_flagged is True


async def _run_sachet_etag_test(tmp_path: Path):
    store = SQLiteStore(str(tmp_path / "sachet.db"))
    xml_body = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <guid>NDMA-001</guid>
        <title>Red Alert - Heavy Rain / Flood</title>
        <description>Chennai and Tiruvallur districts</description>
      </item>
    </channel></rss>"""

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.headers.get("If-None-Match") == '"etag-1"':
            return httpx.Response(304)
        return httpx.Response(200, text=xml_body, headers={"ETag": '"etag-1"'})

    transport = httpx.MockTransport(handler)
    status1 = await sync_sachet_feed(store, transport=transport)
    status2 = await sync_sachet_feed(store, transport=transport)
    assert status1 == "updated:1"
    assert status2 == "not_modified"
    assert len(store.list_sachet_alerts("Chennai")) == 1


def test_sachet_etag_caching(tmp_path: Path):
    import asyncio

    asyncio.run(_run_sachet_etag_test(tmp_path))


def test_api_tracer_bullet_end_to_end(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTHORITY_EXPORT_KEY", "test-authority-secret")
    app = create_app(
        db_path=str(tmp_path / "api.db"),
        gateway=StubPerceptionGateway(),
        enable_background_sachet=False,
    )
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["verified_resources"] >= 11

    triage_res = client.post(
        "/api/v1/triage",
        data={
            "text": "paani bhar gaya near 9876543210",
            "lat": "13.0827",
            "lng": "80.2707",
            "plus_code": "7M5233MC+3R",
            "landmark": "T Nagar Chennai",
            "device_hash": "dev-abc",
        },
    )
    assert triage_res.status_code == 200
    body = triage_res.json()
    inc_id = body["incident_id"]
    assert body["victim_view"]["final_severity"] == "CRITICAL"
    assert any(h["phone"] == "1098" for h in body["victim_view"]["verified_helplines"])
    assert "sms:112?body=" in body["victim_view"]["sms_fallback_uri"]
    assert body["responder_view"]["verification_tier"] == "DIRECT_UNVERIFIED_MEDIA"

    refine_res = client.patch(
        f"/api/v1/incidents/{inc_id}/refine",
        json={"water_rising": True, "victim_count": 4},
    )
    assert refine_res.status_code == 200
    assert "water_rising" not in refine_res.json()["victim_view"]["missing_critical_slots"]

    list_res = client.get("/api/v1/incidents?severity=CRITICAL")
    assert list_res.status_code == 200
    assert list_res.json()["count"] == 1

    pub_export = client.get(f"/api/v1/incidents/{inc_id}/export?mode=public")
    assert pub_export.status_code == 200
    assert pub_export.json()["incident"]["location"]["accuracy_m"] == 500.0

    # Missing or wrong X-Authority-Key returns 401
    unauth_export = client.get(f"/api/v1/incidents/{inc_id}/export?mode=authority")
    assert unauth_export.status_code == 401

    auth_export = client.get(
        f"/api/v1/incidents/{inc_id}/export?mode=authority",
        headers={"X-Authority-Key": "test-authority-secret"},
    )
    assert auth_export.status_code == 200
    assert auth_export.json()["incident"]["location"]["lat"] == 13.0827


def test_api_error_paths_and_pagination(tmp_path: Path):
    app = create_app(
        db_path=str(tmp_path / "errors.db"),
        gateway=StubPerceptionGateway(),
        enable_background_sachet=False,
    )
    client = TestClient(app)

    # Empty modality returns 400
    empty_res = client.post("/api/v1/triage", data={"device_hash": "dev-empty"})
    assert empty_res.status_code == 400

    # Unknown incident id returns 404 on refine and export
    assert (
        client.patch("/api/v1/incidents/INC-MISSING/refine", json={"water_rising": True}).status_code
        == 404
    )
    assert client.get("/api/v1/incidents/INC-MISSING/export?mode=public").status_code == 404

    # Seed 3 distinct incidents (>300m apart) and verify limit + offset
    for idx in range(3):
        r = client.post(
            "/api/v1/triage",
            data={
                "text": f"flood report {idx}",
                "lat": str(13.0 + idx * 0.05),
                "lng": "80.2",
                "device_hash": f"dev-{idx}",
            },
        )
        assert r.status_code == 200

    page1 = client.get("/api/v1/incidents?limit=2&offset=0").json()
    page2 = client.get("/api/v1/incidents?limit=2&offset=2").json()
    assert page1["count"] == 2
    assert page2["count"] == 1
    ids1 = {item["incident_id"] for item in page1["incidents"]}
    ids2 = {item["incident_id"] for item in page2["incidents"]}
    assert ids1.isdisjoint(ids2)


def test_deterministic_fallback_and_slot_refinement():
    flood = _deterministic_fallback_perception(
        "paani bhar gaya near submerged transformer, 2 bacche trapped",
        has_image=True,
        has_audio=False,
    )
    assert flood.primary_category == "FLOOD_WATERLOGGING"
    assert "submerged_transformer" in flood.secondary_hazards
    assert "children" in flood.vulnerable_groups
    assert len(flood.visual_hazards) == 1

    gas = _deterministic_fallback_perception("lpg gas leak in kitchen", False, True)
    assert gas.primary_category == "FIRE_GAS_LEAK"
    assert "gas_leak" in gas.secondary_hazards
    assert len(gas.audio_cues) == 1

    refined = _apply_slot_refinement_locally(
        flood,
        RefineRequest(
            injury_status="severe",
            trapped_indoors=True,
            conscious_breathing=False,
            exact_location="Main Road",
        ),
    )
    assert "trapped_indoors" in refined.secondary_hazards
    assert "unconscious" in refined.secondary_hazards
    assert refined.spoken_landmark == "Main Road"


def test_corroboration_preserves_critical_citations_and_refine_floor(tmp_path: Path):
    class SequenceGateway:
        def __init__(self) -> None:
            self.calls = 0

        async def perceive(self, *, text, image_bytes, image_mime, audio_bytes, audio_mime):
            self.calls += 1
            if self.calls == 1:
                return PerceptionResult(
                    output=CrisisPerceptionOutput(
                        detected_language="en",
                        is_likely_forwarded_message=False,
                        primary_category="FLOOD_WATERLOGGING",
                        secondary_hazards=["submerged_transformer"],
                        text_claims=[],
                        visual_hazards=[
                            ModalityFinding(
                                claim="Submerged transformer",
                                evidence="photo bbox",
                                inferred_severity="CRITICAL",
                            )
                        ],
                        audio_cues=[],
                        missing_critical_slots=["water_rising"],
                        immediate_steps=[BilingualStep(step_en="Stay clear", step_hi="दूर रहें")],
                        summary_en="Submerged transformer in floodwater",
                        summary_hi="पानी में डूबा ट्रांसफार्मर",
                    ),
                    model_used="stub",
                    fallback_used=False,
                )
            return PerceptionResult(
                output=CrisisPerceptionOutput(
                    detected_language="en",
                    is_likely_forwarded_message=False,
                    primary_category="FLOOD_WATERLOGGING",
                    secondary_hazards=[],
                    text_claims=[
                        ModalityFinding(
                            claim="Minor puddle",
                            evidence="calm text",
                            inferred_severity="LOW",
                        )
                    ],
                    visual_hazards=[],
                    audio_cues=[],
                    missing_critical_slots=[],
                    immediate_steps=[BilingualStep(step_en="Wait", step_hi="रुकें")],
                    summary_en="Minor puddle",
                    summary_hi="मामूली पानी",
                ),
                model_used="stub",
                fallback_used=False,
            )

        async def refine(self, *, current, slots):
            return PerceptionResult(
                output=_apply_slot_refinement_locally(current, slots),
                model_used="stub",
                fallback_used=False,
            )

    app = create_app(
        db_path=str(tmp_path / "corrob.db"),
        gateway=SequenceGateway(),
        enable_background_sachet=False,
    )
    client = TestClient(app)

    r1 = client.post(
        "/api/v1/triage",
        data={"text": "flood", "lat": "13.0827", "lng": "80.2707", "device_hash": "d1"},
    ).json()
    r2 = client.post(
        "/api/v1/triage",
        data={"text": "puddle", "lat": "13.0828", "lng": "80.2708", "device_hash": "d2"},
    ).json()
    assert r2["incident_id"] == r1["incident_id"]
    assert r2["responder_view"]["final_severity"] == "CRITICAL"
    assert r2["responder_view"]["corroboration_count"] == 2
    assert any(
        c["claim"] == "Submerged transformer"
        for c in r2["responder_view"]["evidence_citations"]
    )

    refined = client.patch(
        f"/api/v1/incidents/{r1['incident_id']}/refine",
        json={"water_rising": False},
    ).json()
    assert refined["responder_view"]["final_severity"] == "CRITICAL"
