"""Named SQL statement constants for SQLite persistence."""

DDL_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    primary_category TEXT NOT NULL,
    final_severity TEXT NOT NULL,
    lat REAL,
    lng REAL,
    plus_code TEXT,
    landmark TEXT,
    corroboration_count INTEGER NOT NULL DEFAULT 1,
    verification_tier TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    sachet_alert_id TEXT,
    perception_json TEXT NOT NULL,
    urgency_rubric_json TEXT NOT NULL,
    is_safeguarded INTEGER NOT NULL DEFAULT 0,
    supply_cap_flagged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_incidents_cluster
    ON incidents (primary_category, status, created_at);

CREATE TABLE IF NOT EXISTS raw_reports (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    device_hash TEXT NOT NULL,
    raw_text TEXT,
    exif_json TEXT NOT NULL,
    perception_json TEXT NOT NULL,
    is_safeguarded INTEGER NOT NULL DEFAULT 0,
    lat REAL,
    lng REAL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_reports_device
    ON raw_reports (device_hash, created_at);

CREATE TABLE IF NOT EXISTS verified_resources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category_tags_json TEXT NOT NULL,
    state TEXT NOT NULL,
    district TEXT NOT NULL,
    phone TEXT NOT NULL,
    sms_supported INTEGER NOT NULL DEFAULT 0,
    is_24x7 INTEGER NOT NULL DEFAULT 1,
    verified_source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sachet_alerts_cache (
    identifier TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    area_desc TEXT NOT NULL,
    polygon_or_district TEXT NOT NULL,
    expires_at TEXT,
    etag TEXT,
    fetched_at TEXT NOT NULL
);
"""

PRAGMA_BUSY_TIMEOUT = "PRAGMA busy_timeout = 5000;"
PRAGMA_FOREIGN_KEYS = "PRAGMA foreign_keys = ON;"
PRAGMA_WAL_MODE = "PRAGMA journal_mode = WAL;"
BEGIN_IMMEDIATE = "BEGIN IMMEDIATE;"

UPSERT_VERIFIED_RESOURCE = """
INSERT OR REPLACE INTO verified_resources
(id, name, category_tags_json, state, district, phone, sms_supported, is_24x7, verified_source)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_VERIFIED_RESOURCES = "SELECT * FROM verified_resources"

SELECT_ACTIVE_INCIDENTS_IN_WINDOW = """
SELECT * FROM incidents
WHERE primary_category = ?
  AND status = 'ACTIVE'
  AND created_at >= ?
  AND lat IS NOT NULL
  AND lng IS NOT NULL
ORDER BY created_at DESC
"""

SELECT_RECENT_SUPPLY_REPORTS = """
SELECT r.device_hash, r.lat, r.lng
FROM raw_reports r
JOIN incidents i ON i.id = r.incident_id
WHERE i.primary_category = 'FOOD_WATER_SHORTAGE'
  AND r.created_at >= ?
"""

INSERT_INCIDENT = """
INSERT INTO incidents (
    id, primary_category, final_severity, lat, lng, plus_code, landmark,
    corroboration_count, verification_tier, status, sachet_alert_id,
    perception_json, urgency_rubric_json, is_safeguarded, supply_cap_flagged,
    created_at, updated_at
) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_RAW_REPORT = """
INSERT INTO raw_reports (
    id, incident_id, device_hash, raw_text, exif_json,
    perception_json, is_safeguarded, lat, lng, created_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_INCIDENT_WITH_UPGRADE = """
UPDATE incidents
SET corroboration_count = corroboration_count + 1,
    final_severity = ?,
    verification_tier = ?,
    sachet_alert_id = COALESCE(?, sachet_alert_id),
    perception_json = ?,
    urgency_rubric_json = ?,
    is_safeguarded = ?,
    supply_cap_flagged = ?,
    updated_at = ?
WHERE id = ?
"""

UPDATE_INCIDENT_CORROBORATION_ONLY = """
UPDATE incidents
SET corroboration_count = corroboration_count + 1,
    verification_tier = ?,
    sachet_alert_id = COALESCE(?, sachet_alert_id),
    is_safeguarded = ?,
    supply_cap_flagged = ?,
    updated_at = ?
WHERE id = ?
"""

SELECT_CORROBORATION_COUNT = "SELECT corroboration_count FROM incidents WHERE id = ?"
SELECT_INCIDENT_BY_ID = "SELECT * FROM incidents WHERE id = ?"
SELECT_LATEST_RAW_REPORT = (
    "SELECT * FROM raw_reports WHERE incident_id = ? ORDER BY created_at DESC LIMIT 1"
)

UPDATE_INCIDENT_AFTER_REFINE = """
UPDATE incidents
SET final_severity = ?,
    perception_json = ?,
    urgency_rubric_json = ?,
    landmark = COALESCE(?, landmark),
    updated_at = ?
WHERE id = ?
"""

UPSERT_SACHET_ALERT = """
INSERT OR REPLACE INTO sachet_alerts_cache
(identifier, event_type, severity, area_desc, polygon_or_district, expires_at, etag, fetched_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_LATEST_ETAG = (
    "SELECT etag FROM sachet_alerts_cache WHERE etag IS NOT NULL ORDER BY fetched_at DESC LIMIT 1"
)

SELECT_SACHET_BY_DISTRICT = """
SELECT * FROM sachet_alerts_cache
WHERE area_desc LIKE ? OR polygon_or_district LIKE ?
ORDER BY fetched_at DESC
LIMIT 50
"""

SELECT_SACHET_RECENT = "SELECT * FROM sachet_alerts_cache ORDER BY fetched_at DESC LIMIT 50"

COUNT_VERIFIED_RESOURCES = "SELECT COUNT(*) AS c FROM verified_resources"
COUNT_INCIDENTS = "SELECT COUNT(*) AS c FROM incidents"
COUNT_SACHET_ALERTS = "SELECT COUNT(*) AS c FROM sachet_alerts_cache"
