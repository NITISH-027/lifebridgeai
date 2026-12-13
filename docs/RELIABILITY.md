# LIFEBridge AI — Reliability & Failure-Mode Design

## Integration-Point Audit
| Dependency | Connect / Read Timeout | Retry Policy | Graceful Degradation / Fallback | Status |
|---|---|---|---|---|
| Gemini (`gemini-4-hydrogen` / `3.5-flash-lite`) | 3s connect / 12s read | 1 retry on transient 5xx with 300ms jitter | If unavailable or unconfigured, surface deterministic keyword-based fallback perception flagged as `DIRECT_UNVERIFIED_MEDIA` so safety kernel still runs | Active |
| NDMA SACHET CAP Feed (`sachet.ndma.gov.in/CapFeed`) | 3s connect / 8s read | Exponential backoff on background sync; `If-None-Match` ETag | Serve last-known cached alerts from `sachet_alerts_cache`; never block `/api/v1/triage` on live XML fetch | Active |
| Browser Network (`/api/v1/triage`) | 8s client `AbortController` timeout | Background sync via Service Worker / `online` event | Persist compressed WebP + audio + GPS in IndexedDB (`pending_reports`), show local EN/HI survival card, generate 160-char `sms:112` URI | Active |
| Browser GPS (`navigator.geolocation`) | 6s timeout (`enableHighAccuracy: true`) | Manual retry or landmark fallback | Allow submission with `missing_critical_slots: ["exact_location"]` + spoken/typed landmark | Active |

## Query & Resource Bounds
- `GET /api/v1/incidents`: Paginated (`limit` default 50, max 200; `offset` default 0) to prevent unbounded payloads during mass-casualty events.
- Client image upload: Downscaled on offscreen Canvas to max 1024 px longest edge, WebP ~60–90 KB before hitting the wire.
- `FOOD_WATER_SHORTAGE` / `SUPPLIES`: 12-hour duplicate coordinate/device-hash cap flag prevents resource exhaustion and duplicate dispatch.

## Health Checks & Observability
- `GET /health`: Deep health check verifying SQLite connectivity, `verified_resources` seed count, and SACHET cache freshness.
- Structured JSON logs per triage request (`incident_id`, `category`, `final_severity`, `verification_tier`, `latency_ms`) with PII scrubbed.
