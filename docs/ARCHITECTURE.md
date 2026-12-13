# LIFEBridge AI — Architecture

## System Context
LIFEBridge AI is a hybrid neuro-symbolic crisis response system for India.
- **Inbound:** Citizens/bystanders submit multimodal crisis reports (text in EN/HI/Hinglish, compressed WebP images, raw `.webm`/`.ogg` audio, EXIF metadata, GPS + Plus Code) via a mobile-first Next.js PWA.
- **AI Perception:** Google GenAI (`gemini-4-hydrogen` for multimodal perception, `gemini-3.5-flash-lite` for fast slot refinement) extracts structured evidence (`CrisisPerceptionOutput`).
- **Deterministic Safety Kernel:** Pure-Python modules own urgency escalation, provenance classification, verified India helpline routing, mandatory Do NOT Do guardrails, Road Accident Cashless/Rah-Veer notices, and PII/Safeguarding redaction.
- **Official Grounding:** NDMA SACHET CAP RSS/XML feed (`https://sachet.ndma.gov.in/CapFeed`) cached locally via HTTP `ETag` / `If-None-Match` (`304 Not Modified`).
- **Persistence:** SQLite + Haversine (swappable to PostgreSQL/Supabase via repository ports).

### Back-of-Envelope Sizing (Year 1 Crisis Load)
- **Baseline:** 10,000 DAU × 2 actions/day ÷ 86,400 ≈ **0.23 QPS avg**; **5–15 QPS** during localized disaster spikes (20–60× surge).
- **Storage:** ~20,000 reports/day × (~80 KB WebP + ~4 KB JSON) ≈ **1.7 GB/day** (~620 GB/year if retaining media, or ~30 GB/year for structured DB records only).
- **Scaling Strategy:** Single modular monolith (FastAPI + SQLite/Postgres) with async I/O, indexed `(primary_category, status, created_at)` queries, and ETag-cached SACHET alerts. Defer read replicas, Redis, and sharding until sustained >200 QPS or multi-region active-active requirements.

## Layer Map & Dependency Rule
Source-code dependencies point strictly inward:
`Frameworks & Adapters (FastAPI, SQLite, Google GenAI, SACHET HTTP)` → `Services (Deduplicator, SACHET Sync, Perception Gateway)` → `Deterministic Kernel (Triage, Provenance, Resource Router, Guardrails, Contracts)`

| Violation Check | Location | Rule | Status |
|---|---|---|---|
| Kernel importing FastAPI/SQLite/GenAI | `backend/kernel/*` | Pure Python + Pydantic v2 contracts only; zero DB, HTTP, or LLM SDK imports | Enforced |
| Gemini generating phone numbers | `backend/services/gemini_perception.py` | Schema excludes phone/contact fields; `resource_router.py` resolves from `verified_resources` | Enforced |
| Vendor lock-in on LLM or DB | `backend/services/*`, `backend/db/*` | `PerceptionGateway` and `IncidentRepository` protocols isolate vendor SDKs | Enforced |

## Deep Module Boundaries
Following *A Philosophy of Software Design*:
1. **`backend/kernel/`** — Deep modules hiding safety-critical Indian crisis rules behind small, pure functions (`escalate_severity`, `classify_provenance`, `resolve_resources`, `build_guardrails_and_redactions`).
2. **`frontend/lib/edgeProcessor.ts`** — Hides EXIF extraction (`exifr`), offscreen Canvas WebP compression, Open Location Code (Plus Code) encoding, IndexedDB (`idb`) offline queueing, local keyword triage, and `sms:112` URI generation behind one cohesive client module.

## Decision Log
| Date | Decision | Why | Alternatives Rejected |
|---|---|---|---|
| 2026-12-13 | Modular monolith (FastAPI + Next.js PWA) | Year-1 QPS (<20 peak) needs zero distributed-systems overhead; keeps deterministic kernel testable in-process | Microservices per stage (adds network latency and failure modes) |
| 2026-12-13 | SQLite + Haversine with `IncidentRepository` port | Zero-ops local/edge deployment, fast 300 m / 30 min queries, reversible to Supabase/Postgres in <1 day | Hard-coding SQLAlchemy/Supabase queries in routes |
| 2026-12-13 | `PerceptionGateway` abstraction over `google-genai` | Preserves reversibility and enables deterministic unit/integration testing without live API keys | Calling `genai.Client` directly inside FastAPI handlers |
| 2026-12-13 | Pure-TS Plus Code encoder in `edgeProcessor.ts` | Zero bundle bloat and works offline without external API calls | Calling Google Geocoding API (fails offline / 2G) |
