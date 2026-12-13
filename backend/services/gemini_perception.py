"""Gemini multimodal perception and fast refinement behind a reversible gateway."""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Any, List, Optional, Protocol, Tuple

from starlette.concurrency import run_in_threadpool

from ..kernel.contracts import (
    BilingualStep,
    Category,
    CrisisPerceptionOutput,
    ModalityFinding,
    RefineRequest,
    Severity,
    VulnerableGroup,
)

logger = logging.getLogger(__name__)

GEMINI_MODEL_ID = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")
GEMINI_TIMEOUT_SECONDS = 45.0

CATEGORY_KEYWORD_RULES: Tuple[Tuple[Tuple[str, ...], Category, Severity], ...] = (
    (("flood", "water", "baadh", "paani", "submerged", "jal"), "FLOOD_WATERLOGGING", "HIGH"),
    (("accident", "crash", "collision", "highway", "bike", "car"), "ROAD_ACCIDENT", "HIGH"),
    (("gas", "lpg", "cylinder", "fire", "smoke", "aag"), "FIRE_GAS_LEAK", "HIGH"),
    (("chest pain", "bleeding", "unconscious", "pregnant", "ambulance"), "MEDICAL_EMERGENCY", "HIGH"),
    (("missing", "lost child", "kidnap", "lapata"), "MISSING_PERSON", "HIGH"),
    (("food", "ration", "hunger", "drinking water", "supplies"), "FOOD_WATER_SHORTAGE", "MEDIUM"),
    (("violence", "assault", "abuse", "threat", "attack"), "PUBLIC_SAFETY_VIOLENCE", "HIGH"),
)

VULNERABLE_KEYWORD_RULES: Tuple[Tuple[Tuple[str, ...], VulnerableGroup], ...] = (
    (("child", "kid", "bacche", "baby", "minor"), "children"),
    (("elderly", "old", "bujurg"), "elderly"),
    (("pregnant", "garbhvati", "delivery"), "pregnant"),
)

PERCEPTION_SYSTEM_PROMPT = (
    "You are LIFEBridge AI's multimodal crisis perception extractor for India. "
    "Extract ONLY factual observations into the strict JSON schema. "
    "NEVER generate phone numbers, hospital addresses, or NGO contacts. "
    "Audit text_claims, visual_hazards, and audio_cues independently so calm text "
    "never suppresses a lethal visual hazard. Provide concise bilingual English and Hindi "
    "immediate steps (max 4) and up to 3 missing_critical_slots."
)


@dataclass(frozen=True)
class PerceptionResult:
    output: CrisisPerceptionOutput
    model_used: str
    fallback_used: bool


class PerceptionGateway(Protocol):
    """Port abstracting LLM perception for reversibility and deterministic testing."""

    async def perceive(
        self,
        *,
        text: Optional[str],
        image_bytes: Optional[bytes],
        image_mime: str,
        audio_bytes: Optional[bytes],
        audio_mime: str,
    ) -> PerceptionResult: ...

    async def refine(
        self,
        *,
        current: CrisisPerceptionOutput,
        slots: RefineRequest,
    ) -> PerceptionResult: ...


class GeminiPerceptionGateway:
    """Google GenAI SDK adapter using GEMINI_MODEL_ID for perception and refinement."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self._client = None
        if self.api_key:
            try:
                from google import genai  # type: ignore

                self._client = genai.Client(api_key=self.api_key)
            except Exception as exc:
                logger.warning("Failed to initialize google-genai client: %s", exc)

    async def perceive(
        self,
        *,
        text: Optional[str],
        image_bytes: Optional[bytes],
        image_mime: str = "image/webp",
        audio_bytes: Optional[bytes],
        audio_mime: str = "audio/webm",
    ) -> PerceptionResult:
        if self._client is None:
            return PerceptionResult(
                output=_deterministic_fallback_perception(text, bool(image_bytes), bool(audio_bytes)),
                model_used="keyword-fallback",
                fallback_used=True,
            )

        try:
            from google.genai import types  # type: ignore

            parts: List[Any] = [
                types.Part.from_text(
                    text=text or "No text provided. Inspect attached image/audio evidence."
                )
            ]
            if image_bytes:
                parts.append(types.Part.from_bytes(data=image_bytes, mime_type=image_mime))
            if audio_bytes:
                parts.append(types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime))

            response = await asyncio.wait_for(
                run_in_threadpool(
                    self._client.models.generate_content,
                    model=GEMINI_MODEL_ID,
                    contents=parts,
                    config=types.GenerateContentConfig(
                        system_instruction=PERCEPTION_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=CrisisPerceptionOutput,
                        temperature=0.1,
                    ),
                ),
                timeout=GEMINI_TIMEOUT_SECONDS,
            )
            return PerceptionResult(
                output=CrisisPerceptionOutput.model_validate_json(response.text),
                model_used=GEMINI_MODEL_ID,
                fallback_used=False,
            )
        except Exception as exc:
            logger.warning("Gemini perception failed, using safe fallback: %s", exc)
            return PerceptionResult(
                output=_deterministic_fallback_perception(text, bool(image_bytes), bool(audio_bytes)),
                model_used="keyword-fallback",
                fallback_used=True,
            )

    async def refine(
        self,
        *,
        current: CrisisPerceptionOutput,
        slots: RefineRequest,
    ) -> PerceptionResult:
        updated = _apply_slot_refinement_locally(current, slots)
        if self._client is None:
            return PerceptionResult(
                output=updated,
                model_used="local-slot-refinement",
                fallback_used=True,
            )

        try:
            from google.genai import types  # type: ignore

            prompt = (
                "Update this CrisisPerceptionOutput JSON with the newly confirmed user slots "
                f"{slots.model_dump(exclude_none=True)} and remove resolved items from "
                f"missing_critical_slots. Current JSON:\n{updated.model_dump_json()}"
            )
            response = await asyncio.wait_for(
                run_in_threadpool(
                    self._client.models.generate_content,
                    model=GEMINI_MODEL_ID,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=CrisisPerceptionOutput,
                        temperature=0.1,
                    ),
                ),
                timeout=GEMINI_TIMEOUT_SECONDS,
            )
            return PerceptionResult(
                output=CrisisPerceptionOutput.model_validate_json(response.text),
                model_used=GEMINI_MODEL_ID,
                fallback_used=False,
            )
        except Exception as exc:
            logger.warning("Gemini fast refinement failed, using local slot update: %s", exc)
            return PerceptionResult(
                output=updated,
                model_used="local-slot-refinement",
                fallback_used=True,
            )


def _append_claim(
    data: CrisisPerceptionOutput, claim: str, evidence: str, severity: Severity
) -> None:
    data.text_claims.append(
        ModalityFinding(claim=claim, evidence=evidence, inferred_severity=severity)
    )


def _apply_slot_refinement_locally(
    current: CrisisPerceptionOutput, slots: RefineRequest
) -> CrisisPerceptionOutput:
    data = current.model_copy(deep=True)
    resolved = set()
    if slots.water_rising is not None:
        resolved.add("water_rising")
        if slots.water_rising and "rising_water" not in data.secondary_hazards:
            data.secondary_hazards.append("rising_water")
            _append_claim(
                data,
                "User confirmed water level is rising",
                "one-tap slot: water_rising=true",
                "CRITICAL",
            )
    if slots.injury_status is not None:
        resolved.add("injury_status")
        sev: Severity = "CRITICAL" if "severe" in slots.injury_status.lower() else "HIGH"
        _append_claim(
            data,
            f"Injury status confirmed: {slots.injury_status}",
            f"one-tap slot: injury_status={slots.injury_status}",
            sev,
        )
    if slots.victim_count is not None:
        resolved.add("victim_count")
        data.estimated_victim_count = slots.victim_count
    if slots.trapped_indoors is not None:
        resolved.add("trapped_indoors")
        if slots.trapped_indoors and "trapped_indoors" not in data.secondary_hazards:
            data.secondary_hazards.append("trapped_indoors")
    if slots.conscious_breathing is not None:
        resolved.add("conscious_breathing")
        if not slots.conscious_breathing and "unconscious" not in data.secondary_hazards:
            data.secondary_hazards.append("unconscious")
    if slots.exact_location is not None:
        resolved.add("exact_location")
        data.spoken_landmark = slots.exact_location

    data.missing_critical_slots = [s for s in data.missing_critical_slots if s not in resolved][:3]
    return data


def _infer_category_hazards_and_groups(
    lower_text: str,
) -> Tuple[Category, Severity, List[str], List[VulnerableGroup]]:
    category: Category = "OTHER"
    severity: Severity = "MEDIUM"
    secondary: List[str] = []

    for keywords, matched_category, matched_severity in CATEGORY_KEYWORD_RULES:
        if any(k in lower_text for k in keywords):
            category = matched_category
            severity = matched_severity
            break

    if category == "FIRE_GAS_LEAK" and ("gas" in lower_text or "lpg" in lower_text):
        secondary.append("gas_leak")
    if any(k in lower_text for k in ("transformer", "wire", "electric", "power line", "bijli")):
        secondary.append("submerged_transformer")
        severity = "CRITICAL"
    if any(k in lower_text for k in ("rising", "badh raha", "chest deep")):
        secondary.append("rising_water")

    vulnerable = [
        group
        for keywords, group in VULNERABLE_KEYWORD_RULES
        if any(k in lower_text for k in keywords)
    ]
    return category, severity, secondary, vulnerable


def _deterministic_fallback_perception(
    text: Optional[str],
    has_image: bool,
    has_audio: bool,
) -> CrisisPerceptionOutput:
    """Safe keyword-based perception when Gemini is offline or unconfigured."""
    raw = (text or "").strip()
    lower = raw.lower()
    category, severity, secondary, vulnerable = _infer_category_hazards_and_groups(lower)

    text_claims = (
        [
            ModalityFinding(
                claim=raw[:160],
                evidence=f'user_text: "{raw[:120]}"',
                inferred_severity=severity,
            )
        ]
        if raw
        else []
    )
    visual_hazards = (
        [
            ModalityFinding(
                claim="Image attached; awaiting live AI/human visual inspection",
                evidence="attached_image_webp",
                inferred_severity="MEDIUM",
            )
        ]
        if has_image
        else []
    )
    audio_cues = (
        [
            ModalityFinding(
                claim="Voice recording attached; awaiting responder playback",
                evidence="attached_audio_webm",
                inferred_severity="MEDIUM",
            )
        ]
        if has_audio
        else []
    )
    ambulance_tier = (
        "MATERNAL_102"
        if "pregnant" in vulnerable
        else ("BLS" if category in {"ROAD_ACCIDENT", "MEDICAL_EMERGENCY"} else "NONE")
    )

    return CrisisPerceptionOutput(
        detected_language="hinglish" if any(k in lower for k in ("paani", "baadh", "bacche", "aag")) else "en",
        is_likely_forwarded_message=("forwarded" in lower or "share this" in lower),
        primary_category=category,
        secondary_hazards=secondary,
        text_claims=text_claims,
        visual_hazards=visual_hazards,
        audio_cues=audio_cues,
        vulnerable_groups=vulnerable,
        ambulance_tier_needed=ambulance_tier,
        missing_critical_slots=["exact_location", "victim_count", "injury_status"],
        immediate_steps=[
            BilingualStep(
                step_en="Move to higher, well-lit safe ground away from electrical poles.",
                step_hi="बिजली के खंभों से दूर ऊँचे और सुरक्षित स्थान पर जाएँ।",
            ),
            BilingualStep(
                step_en="Call 112 immediately and share your Plus Code or nearest landmark.",
                step_hi="तुरंत 112 पर कॉल करें और अपना प्लस कोड या नजदीकी लैंडमार्क बताएं।",
            ),
        ],
        summary_en=raw[:180] if raw else "Emergency report received; safety kernel active.",
        summary_hi="आपातकालीन रिपोर्ट प्राप्त हुई; सुरक्षा प्रोटोकॉल सक्रिय है।",
    )
