export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface BilingualStep {
  step_en: string;
  step_hi: string;
}

export interface VerifiedResource {
  id: string;
  name: string;
  category_tags: string[];
  state: string;
  district: string;
  phone: string;
  sms_supported: boolean;
  is_24x7: boolean;
  verified_source: string;
}

export interface EvidenceCitation {
  modality: "text" | "visual" | "audio";
  claim: string;
  evidence: string;
  inferred_severity: Severity;
  attribution: "Direct/EXIF" | "AI-Visual" | "User-Reported" | "Unverified Forward";
}

export interface LocationLayers {
  lat?: number | null;
  lng?: number | null;
  accuracy_m?: number | null;
  plus_code?: string | null;
  landmark?: string | null;
}

export interface VictimView {
  incident_id: string;
  primary_category: string;
  final_severity: Severity;
  summary_en: string;
  summary_hi: string;
  immediate_steps: BilingualStep[];
  do_not_do: string[];
  missing_critical_slots: string[];
  verified_helplines: VerifiedResource[];
  sms_fallback_uri: string;
  bystander_rights_notice?: string | null;
  safeguarding_notice?: string | null;
  sachet_alert_badge?: string | null;
}

export interface ResponderView {
  incident_id: string;
  primary_category: string;
  final_severity: Severity;
  urgency_rubric: string[];
  verification_tier: string;
  verification_badge: "GREEN" | "AMBER" | "RED_AMBER";
  verification_reason: string;
  corroboration_count: number;
  evidence_citations: EvidenceCitation[];
  modality_contradiction_detected: boolean;
  contradiction_reason?: string | null;
  location: LocationLayers;
  ambulance_tier_needed?: string | null;
  vulnerable_groups: string[];
  estimated_victim_count?: number | null;
  verified_helplines: VerifiedResource[];
  do_not_do: string[];
  bystander_rights_notice?: string | null;
  is_safeguarded: boolean;
  safeguarding_notice?: string | null;
  supply_cap_flagged: boolean;
  sachet_alert?: {
    identifier: string;
    event_type: string;
    severity: string;
    area_desc: string;
  } | null;
}

export interface TriageResponse {
  incident_id: string;
  model_used: string;
  fallback_used: boolean;
  victim_view: VictimView;
  responder_view: ResponderView;
}

export interface ExifMetadata {
  exif_present: boolean;
  date_time_original?: string | null;
  gps_lat?: number | null;
  gps_lng?: number | null;
  device_make_model?: string | null;
}
