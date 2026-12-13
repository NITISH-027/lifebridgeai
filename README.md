# LIFEBridge AI

> "LIFEBridge AI is a hybrid neuro-symbolic crisis response system." — *Gemini handles multimodal perception, evidence extraction, hazard identification, and bilingual synthesis, while a deterministic backend kernel owns every safety-critical decision.*

LIFEBridge AI turns chaotic, multilingual citizen crisis reports (English/Hindi/Hinglish text, compressed WebP photos, and raw `.webm`/`.ogg` voice notes) into a dual-surface response: a high-contrast 60-second bilingual Victim Survival Card and an explainable, evidence-cited Responder Dispatch Drawer. Every life-safety decision—red-flag severity escalation, India helpline routing (`112`, `108`, `102`, `1033`, `1070`, `1078`, `1098`, `181`, `1906`), mandatory Do NOT Do prohibitions, Road Accident Rah-Veer notices, PII redaction, and 300 m / 30-minute incident clustering—is enforced deterministically in pure Python, with full IndexedDB and `sms:112` offline degradation when connectivity drops.

## Survival Card Preview

*(Capture `docs/survival-card.png` after running with a valid Google AI Studio `GEMINI_API_KEY`.)*

## How to Run

### Backend (FastAPI + Deterministic Kernel)
```powershell
python -m pip install -r backend/requirements.txt
$env:GEMINI_API_KEY = "<your-google-ai-studio-api-key>"
python -m uvicorn backend.main:app --reload --port 8000
```

### Frontend (Next.js App Router PWA)
```powershell
Push-Location frontend
npm install
npm run dev
```

### Tests & Build Verification
```powershell
python -m pytest backend/tests -v
Push-Location frontend; npm run typecheck; npm run build; Pop-Location
```

## Scored Parameters
- **Zero-Hallucination Routing:** Gemini (`gemini-3.8-flash`) never generates phone numbers or contacts; `resource_router.py` resolves all helplines deterministically from `backend/data/india_verified_resources.json`.
- **Independent Modality Auditing:** Text, visual, and audio findings occupy isolated schema fields (`text_claims`, `visual_hazards`, `audio_cues`) so calm text can never suppress a lethal visual hazard.
- **Deterministic Safety & Safeguarding:** `triage_engine.py` and `guardrails.py` force `CRITICAL` on `HARD_RED_FLAGS`, inject hazard-specific Do NOT Do rules and Rah-Veer notices, and mask PII/coordinates for `MISSING_PERSON` and `PUBLIC_SAFETY_VIOLENCE`.
- **Epistemic Transparency & Provenance:** Every dispatch claim carries `Direct/EXIF`, `AI-Visual`, `User-Reported`, or `Unverified Forward` attribution and is classified into one of four verification tiers.
- **Fail-Safe 2G / Offline Degradation:** `edgeProcessor.ts` extracts EXIF before WebP compression, queues reports in IndexedDB after an 8-second timeout, renders a local bilingual survival card, and builds a 160-character `sms:112` URI.
- **Accessibility & Contrast (>= 4.5:1):** Semantic HTML (`<header>`, `<main>`, `<footer>`, skip link, `aria-live`), explicit `<label>`/`htmlFor` on every input, keyboard-reachable controls with `:focus-visible` rings, and WCAG AA (>= 4.5:1) color pairs on the survival card.

## Limitations
- **State-Dependent Disaster Helplines (`1070` / `1078`):** `1070` (SDMA/State Relief) and `1078` (District/State Disaster Control Room) are state-level numbers whose availability and routing vary by state; `112` (ERSS) is always included as the universal national fallback.
- **Valid AI Studio Key Required for Live Perception:** When `GEMINI_API_KEY` is missing or rejected (e.g., `401 UNAUTHENTICATED`), `gemini_perception.py` degrades safely to `keyword-fallback` (`fallback_used: true`) instead of crashing, which cannot inspect image pixels or audio waveforms.
- **Single-Node SQLite Persistence:** Default storage uses local SQLite + Haversine; high-concurrency multi-region deployments require swapping the repository port to PostgreSQL/Supabase.
- **Live SACHET Feed Connectivity:** NDMA SACHET CAP cross-checking relies on `https://sachet.ndma.gov.in/CapFeed` reachability and serves the last cached alerts when offline.
