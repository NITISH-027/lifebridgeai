# LIFEBridge AI

> "LIFEBridge AI is a hybrid neuro-symbolic crisis response system."

## Chosen Vertical

LIFEBridge AI is built for the **Crisis Response and Emergency Triage** vertical. It serves two personas: citizens or bystanders reporting active emergencies on the ground in India, and emergency responders or NGO coordinators who need verified, deduplicated dispatch packets. In this vertical, an unverified AI guess or a hallucinated phone number can cost lives, while network connections often drop to 2G during floods, fires, or highway accidents.

## Approach and Logic

LIFEBridge AI separates perception from safety decisions using a neuro-symbolic architecture. Gemini (`gemini-flash-lite-latest`) is restricted to multimodal perception and structured extraction: it reads text, images, and audio, extracts `text_claims`, `visual_hazards`, and `audio_cues` into separate schema fields, detects modality contradictions, and drafts bilingual English and Hindi steps. It is never permitted to generate phone numbers, hospital addresses, NGO contacts, or final severity overrides.

The deterministic Python kernel (`backend/kernel/`) owns every safety-critical decision. It computes final severity from the maximum across modalities, forces `CRITICAL` when any hazard matches `HARD_RED_FLAGS` or when children, elderly, or pregnant people are in an active flood or fire, classifies provenance into one of five verification tiers, resolves helplines strictly from `backend/data/india_verified_resources.json`, injects hazard-specific Do NOT Do rules and Road Accident Rah-Veer notices, and scrubs PII for public exports. This split is the core safety boundary: even if the language model under-rates a hazard or is unreachable, deterministic rules still escalate and route safely.

## How It Works

1. **Client Intake and Edge Processing:** In the Next.js PWA, a user submits text (English, Hindi, or Hinglish), a photo, raw `.webm` or `.ogg` audio, and GPS coordinates. Before upload, `frontend/lib/edgeProcessor.ts` extracts EXIF metadata (`exifr`), downscales the photo on an HTML5 Canvas to a maximum of 1024 px on the longest edge (targeting 90 KB WebP or smaller), and encodes GPS coordinates into a 10-character Open Location Code (Plus Code).
2. **Multimodal Perception:** FastAPI (`POST /api/v1/triage`) validates upload sizes (8 MB max for `image_webp`, 2 MB max for `audio`) and calls `gemini-flash-lite-latest` via `run_in_threadpool` with a 45-second timeout. If Gemini is unconfigured, errors, or times out, the gateway falls back to `_deterministic_fallback_perception`.
3. **Deterministic Escalation and Guardrails:** The kernel evaluates `triage_engine.py`, `provenance.py`, `resource_router.py`, and `guardrails.py`. Calm text never suppresses a critical visual hazard, and corroborating reports never downgrade an existing higher-severity incident's severity, rubric, or citations.
4. **Clustering and SACHET Cross-Check:** `deduplicator.py` and `db.py` run a `BEGIN IMMEDIATE` SQLite transaction (WAL mode, 5000 ms busy timeout) to cluster active incidents of the same category within 300 meters and 30 minutes, and flag repeated `FOOD_WATER_SHORTAGE` requests from the same device or within 50 meters over 12 hours. `sachet_sync.py` polls the NDMA SACHET CAP feed every 300 seconds using `If-None-Match` ETag caching (3s connect, 8s read timeout) and matches cached alerts by GPS distance (50 km), district, or landmark fallback.
5. **Dual-Surface Output:** One API response projects both `victim_view` (60-second bilingual survival card, Do NOT Do block, up to 3 one-tap slot refinement chips via `PATCH /api/v1/incidents/{id}/refine`, verified `tel:` links, and `sms:112` URI) and `responder_view` (urgency rubric, 3-layer location, provenance tier, per-claim citations, ambulance tier, and public/authority exports).
6. **Offline Fallback:** If `navigator.onLine` is false or `/api/v1/triage` exceeds the 90000 ms client timeout (`TRIAGE_TIMEOUT_MS = 90000`, raised from the initial 8000 ms / 20000 ms values for multimodal latency), the PWA queues the report in IndexedDB (`pending_reports`), renders a local keyword-based survival card, generates a compact `sms:112` URI (155-character body limit), and flushes queued reports when connectivity returns.

## Assumptions

- Reports arrive from untrained citizens on the ground, often on 2G, in English, Hindi, or Hinglish, and the photo is frequently more reliable than the text.
- A victim is never asked to verify a hazard. Where the system cannot confirm a condition, it states the uncertainty as a warning and instructs the user to stay clear, never to go and check.
- Helpline availability varies by state, so 112 is always routed as the universal fallback regardless of what else resolves.
- The SACHET feed may be unreachable at any moment, so the last cached alerts are served rather than failing the request.
- A single-node SQLite deployment is sufficient at this stage; concurrent multi-region load is out of scope.

## How to Run

### Backend (FastAPI + Deterministic Kernel)
```powershell
python -m pip install -r backend/requirements.txt
$env:GEMINI_API_KEY = "<your-google-ai-studio-api-key>"
$env:AUTHORITY_EXPORT_KEY = "<your-authority-export-key>"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

### Frontend (Next.js App Router PWA)
```powershell
Push-Location frontend
npm install
npm run dev
```

### Tests and Build Verification
```powershell
python -m pytest backend/tests -v
Push-Location frontend; npm run typecheck; npm run build; Pop-Location
```

## Scored Parameters

- **Zero-Hallucination Routing:** Gemini never generates phone numbers or contacts; `resource_router.py` resolves all 13 verified entries (`112`, `108`, `102`, `1033`, `1070`, `1078`, `1098`, `181`, `1091`, `1906`, `1800-116-117`, `011-26972351`, `1800-120-7888`) from `backend/data/india_verified_resources.json`.
- **Independent Modality Auditing:** Text, visual, and audio findings occupy isolated schema fields (`text_claims`, `visual_hazards`, `audio_cues`) so calm text cannot suppress a visual hazard.
- **Deterministic Safety and Safeguarding:** `triage_engine.py` and `guardrails.py` enforce `HARD_RED_FLAGS`, inject Do NOT Do rules and Road Accident Rah-Veer notices, and mask PII and coordinates (500 m grid or full redaction) for `MISSING_PERSON` and `PUBLIC_SAFETY_VIOLENCE`.
- **Epistemic Transparency and Provenance:** Every citation carries `Direct/EXIF`, `AI-Visual`, `User-Reported`, or `Unverified Forward` attribution across five tiers (`VERIFIED_LIVE_CAPTURE`, `CORROBORATED_MULTI_REPORT`, `DIRECT_UNVERIFIED_MEDIA`, `POSSIBLE_FORWARD_REVIEW`, `MODALITY_CONTRADICTION`), using a 2-hour fresh EXIF window, 24-hour stale threshold, and 500 m EXIF-to-browser GPS match.
- **Fail-Safe 2G and Offline Degradation:** `edgeProcessor.ts` compresses images to WebP, queues pending reports in IndexedDB, generates a local survival card and `sms:112` URI, and syncs on reconnect.
- **Accessibility and Contrast:** Semantic HTML (`header`, `main`, `nav`, skip link, `aria-live`), explicit labels, keyboard focus rings, 44 px minimum tap targets, reduced-motion support, and 9 passing backend tests (`5` in `test_kernel.py`, `4` in `test_services.py`).

## Limitations

- **State-Dependent Disaster Helplines (`1070` / `1078`):** `1070` (SDMA) and `1078` (NDMA/District Control Room) availability varies by state; `112` (ERSS) is always included as the universal national fallback.
- **Authority Export Key Configuration:** `GET /api/v1/incidents/{id}/export?mode=authority` requires `AUTHORITY_EXPORT_KEY` on the server and a matching `X-Authority-Key` header from the client; if unset, authority exports return `401`.
- **Valid API Key Required for Live Perception:** When `GEMINI_API_KEY` is missing or invalid, `gemini_perception.py` falls back to keyword matching (`fallback_used: true`), which cannot inspect image pixels or audio waveforms.
- **Single-Node SQLite Persistence:** Default storage uses local SQLite with Haversine distance; multi-region deployment requires swapping the repository layer to PostgreSQL.
- **Live SACHET Feed Connectivity:** NDMA SACHET CAP cross-checking relies on `https://sachet.ndma.gov.in/CapFeed` reachability and serves cached alerts when unreachable.
