# LIFEBridge AI — Testing & Verification Strategy

## Test Strategy
1. **Deterministic Kernel Unit Tests (`backend/tests/test_kernel.py`)**
   - Zero network, zero DB, zero LLM calls.
   - Verify all `HARD_RED_FLAGS` force `CRITICAL`, vulnerable groups in flood/fire force `CRITICAL`, and explainable urgency rubric entries are generated.
   - Verify all 4 provenance tiers (`VERIFIED_LIVE_CAPTURE`, `CORROBORATED_MULTI_REPORT`, `DIRECT_UNVERIFIED_MEDIA`, `POSSIBLE_FORWARD_REVIEW`).
   - Verify zero-hallucination resource routing (`ROAD_ACCIDENT` + `national_highway` -> 1033/108/112, `MATERNAL_102` -> 102/108, `gas_leak` -> 1906/112, `FLOOD_WATERLOGGING` -> 1070/1078/112, `children` -> 1098, `PUBLIC_SAFETY_VIOLENCE` -> 181/1091/112, universal `112`).
   - Verify Do NOT Do guardrails, Road Accident ₹1.5L Cashless + Rah-Veer notice, and `MISSING_PERSON` / `DOMESTIC_ABUSE` PII redaction.
2. **Services & Clustering Tests (`backend/tests/test_services.py`)**
   - Verify 300 m Haversine / 30-minute clustering increments `corroboration_count` and upgrades confidence (`LOW` -> `HIGH` / `CORROBORATED_MULTI_REPORT`).
   - Verify `FOOD_WATER_SHORTAGE` 12-hour duplicate device/coordinate flagging.
   - Verify SACHET CAP RSS/XML parsing and `If-None-Match` -> `304 Not Modified` caching.
3. **Tracer-Bullet End-to-End API Test (`backend/tests/test_api_tracer.py`)**
   - Exercises `POST /api/v1/triage` -> `PATCH /api/v1/incidents/{id}/refine` -> `GET /api/v1/incidents` -> `GET /api/v1/incidents/{id}/export?mode=public|authority` -> `GET /api/v1/alerts/sachet` through FastAPI + SQLite + stubbed `PerceptionGateway`.
4. **Frontend Build & Typecheck**
   - `npm run build` / `tsc --noEmit` verifying Next.js App Router, Tailwind CSS, and `edgeProcessor.ts`.
