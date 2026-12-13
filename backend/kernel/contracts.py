"""Core Pydantic v2 data contracts shared across perception, kernel, API, and storage."""

from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]

Category = Literal[
    "FLOOD_WATERLOGGING",
    "ROAD_ACCIDENT",
    "MEDICAL_EMERGENCY",
    "FIRE_GAS_LEAK",
    "MISSING_PERSON",
    "FOOD_WATER_SHORTAGE",
    "PUBLIC_SAFETY_VIOLENCE",
    "ELECTRICAL_STRUCTURAL",
    "OTHER",
]

VerificationTier = Literal[
    "VERIFIED_LIVE_CAPTURE",
    "CORROBORATED_MULTI_REPORT",
    "DIRECT_UNVERIFIED_MEDIA",
    "POSSIBLE_FORWARD_REVIEW",
    "MODALITY_CONTRADICTION",
]

EpistemicAttribution = Literal[
    "Direct/EXIF",
    "AI-Visual",
    "User-Reported",
    "Unverified Forward",
]

MissingSlot = Literal[
    "exact_location",
    "injury_status",
    "victim_count",
    "water_rising",
    "trapped_indoors",
    "conscious_breathing",
]

VulnerableGroup = Literal[
    "children",
    "elderly",
    "pregnant",
    "disabled",
    "chronic_meds",
]


class ModalityFinding(BaseModel):
    claim: str
    evidence: str
    inferred_severity: Severity


class BilingualStep(BaseModel):
    step_en: str
    step_hi: str


class CrisisPerceptionOutput(BaseModel):
    """Strict structured output contract enforced on Gemini perception."""

    detected_language: Literal["en", "hi", "hinglish", "other"]
    is_likely_forwarded_message: bool
    primary_category: Category
    secondary_hazards: List[str] = Field(default_factory=list)

    # Independent modality auditing
    text_claims: List[ModalityFinding] = Field(default_factory=list)
    visual_hazards: List[ModalityFinding] = Field(default_factory=list)
    audio_cues: List[ModalityFinding] = Field(default_factory=list)

    modality_contradiction_detected: bool = False
    contradiction_reason: Optional[str] = None

    # Clinical and dispatch extraction
    estimated_victim_count: Optional[int] = None
    vulnerable_groups: List[VulnerableGroup] = Field(default_factory=list)
    road_type: Optional[
        Literal["national_highway", "urban_road", "rural_lane", "unknown"]
    ] = None
    ambulance_tier_needed: Optional[
        Literal["BLS", "ALS_CARDIAC_TRAUMA", "MATERNAL_102", "NONE"]
    ] = None
    spoken_landmark: Optional[str] = None

    # Maximum three missing critical facts
    missing_critical_slots: List[MissingSlot] = Field(default_factory=list, max_length=3)

    # Maximum four bilingual steps
    immediate_steps: List[BilingualStep] = Field(default_factory=list, max_length=4)

    summary_en: str
    summary_hi: str


class ExifMetadata(BaseModel):
    exif_present: bool = False
    date_time_original: Optional[datetime] = None
    gps_lat: Optional[float] = None
    gps_lng: Optional[float] = None
    device_make_model: Optional[str] = None


class VerifiedResource(BaseModel):
    id: str
    name: str
    category_tags: List[str]
    state: str = "ALL"
    district: str = "ALL"
    phone: str
    sms_supported: bool = False
    is_24x7: bool = True
    verified_source: str


class SachetAlert(BaseModel):
    identifier: str
    event_type: str
    severity: str
    area_desc: str
    polygon_or_district: str
    expires_at: Optional[datetime] = None
    etag: Optional[str] = None
    fetched_at: Optional[datetime] = None


class EvidenceCitation(BaseModel):
    modality: Literal["text", "visual", "audio"]
    claim: str
    evidence: str
    inferred_severity: Severity
    attribution: EpistemicAttribution


class LocationLayers(BaseModel):
    lat: Optional[float] = None
    lng: Optional[float] = None
    accuracy_m: Optional[float] = None
    plus_code: Optional[str] = None
    landmark: Optional[str] = None


class VictimView(BaseModel):
    incident_id: str
    primary_category: Category
    final_severity: Severity
    summary_en: str
    summary_hi: str
    immediate_steps: List[BilingualStep] = Field(max_length=4)
    do_not_do: List[str]
    missing_critical_slots: List[MissingSlot] = Field(max_length=3)
    verified_helplines: List[VerifiedResource]
    sms_fallback_uri: str
    bystander_rights_notice: Optional[str] = None
    safeguarding_notice: Optional[str] = None
    sachet_alert_badge: Optional[str] = None


class ResponderView(BaseModel):
    incident_id: str
    primary_category: Category
    final_severity: Severity
    urgency_rubric: List[str]
    verification_tier: VerificationTier
    verification_badge: Literal["GREEN", "AMBER", "RED_AMBER"]
    verification_reason: str
    corroboration_count: int = 1
    evidence_citations: List[EvidenceCitation]
    modality_contradiction_detected: bool = False
    contradiction_reason: Optional[str] = None
    location: LocationLayers
    ambulance_tier_needed: Optional[str] = None
    vulnerable_groups: List[VulnerableGroup] = Field(default_factory=list)
    estimated_victim_count: Optional[int] = None
    verified_helplines: List[VerifiedResource]
    do_not_do: List[str]
    bystander_rights_notice: Optional[str] = None
    is_safeguarded: bool = False
    safeguarding_notice: Optional[str] = None
    supply_cap_flagged: bool = False
    sachet_alert: Optional[SachetAlert] = None


class TriageResponse(BaseModel):
    incident_id: str
    model_used: str = "gemini-3.8-flash"
    fallback_used: bool = False
    victim_view: VictimView
    responder_view: ResponderView


class RefineRequest(BaseModel):
    water_rising: Optional[bool] = None
    injury_status: Optional[str] = None
    victim_count: Optional[int] = None
    trapped_indoors: Optional[bool] = None
    conscious_breathing: Optional[bool] = None
    exact_location: Optional[str] = None
