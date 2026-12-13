"""NDMA SACHET CAP RSS/XML feed sync with ETag (If-None-Match / 304) caching."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import httpx

from ..db import SQLiteStore
from ..kernel.contracts import SachetAlert
from ..kernel.provenance import haversine_meters

logger = logging.getLogger(__name__)

SACHET_CAP_FEED_URL = "https://sachet.ndma.gov.in/CapFeed"
SACHET_CONNECT_TIMEOUT_SECONDS = 3.0
SACHET_READ_TIMEOUT_SECONDS = 8.0
SACHET_GPS_RADIUS_METERS = 50_000.0
_COORD_PAIR_RE = re.compile(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)")
_GENERIC_LANDMARK_TOKENS = frozenset({"road", "near", "main", "shop", "street", "lane", "area"})


def _parse_rss_items(items: List[ET.Element], etag: Optional[str]) -> List[SachetAlert]:
    alerts: List[SachetAlert] = []
    for idx, item in enumerate(items):
        guid = (item.findtext("guid") or item.findtext("link") or f"sachet-{idx}").strip()
        title = (item.findtext("title") or "Official Disaster Alert").strip()
        desc = (item.findtext("description") or title).strip()
        is_severe = any(w in title.lower() for w in ("red", "extreme", "severe"))
        alerts.append(
            SachetAlert(
                identifier=guid,
                event_type=title[:120],
                severity="Severe" if is_severe else "Moderate",
                area_desc=desc[:240],
                polygon_or_district=desc[:120],
                etag=etag,
                fetched_at=datetime.now(timezone.utc),
            )
        )
    return alerts


def _parse_cap_alerts(root: ET.Element, etag: Optional[str]) -> List[SachetAlert]:
    alerts: List[SachetAlert] = []
    for idx, alert_el in enumerate(root.findall(".//{*}alert")):
        identifier = (alert_el.findtext("{*}identifier") or f"cap-{idx}").strip()
        info = alert_el.find("{*}info")
        event_type = (info.findtext("{*}event") if info is not None else None) or "Official Alert"
        severity = (info.findtext("{*}severity") if info is not None else None) or "Moderate"
        area_el = info.find("{*}area") if info is not None else None
        area_desc = (area_el.findtext("{*}areaDesc") if area_el is not None else None) or "India"
        alerts.append(
            SachetAlert(
                identifier=identifier,
                event_type=event_type.strip(),
                severity=severity.strip(),
                area_desc=area_desc.strip(),
                polygon_or_district=area_desc.strip(),
                etag=etag,
                fetched_at=datetime.now(timezone.utc),
            )
        )
    return alerts


def parse_sachet_cap_xml(xml_text: str, etag: Optional[str] = None) -> List[SachetAlert]:
    """Parse CAP/RSS XML items from NDMA SACHET feed into SachetAlert contracts."""
    root = ET.fromstring(xml_text)
    items = root.findall(".//item")
    if items:
        return _parse_rss_items(items, etag)
    return _parse_cap_alerts(root, etag)


async def sync_sachet_feed(
    store: SQLiteStore,
    feed_url: str = SACHET_CAP_FEED_URL,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> str:
    """Fetch NDMA SACHET CAP feed with If-None-Match ETag caching. Returns status."""
    cached_etag = store.get_cached_etag()
    headers = {"If-None-Match": cached_etag} if cached_etag else {}

    try:
        timeout = httpx.Timeout(
            connect=SACHET_CONNECT_TIMEOUT_SECONDS,
            read=SACHET_READ_TIMEOUT_SECONDS,
            write=SACHET_CONNECT_TIMEOUT_SECONDS,
            pool=SACHET_CONNECT_TIMEOUT_SECONDS,
        )
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            resp = await client.get(feed_url, headers=headers)
            if resp.status_code == 304:
                return "not_modified"
            resp.raise_for_status()
            new_etag = resp.headers.get("ETag")
            alerts = parse_sachet_cap_xml(resp.text, etag=new_etag)
            if alerts:
                store.upsert_sachet_alerts(alerts, etag=new_etag)
            return f"updated:{len(alerts)}"
    except Exception as exc:
        logger.warning("SACHET sync failed (serving cached alerts): %s", exc)
        return "cached_fallback"


def _extract_alert_coords(text: str) -> List[Tuple[float, float]]:
    return [(float(m.group(1)), float(m.group(2))) for m in _COORD_PAIR_RE.finditer(text)]


def _extract_district_hint(landmark: Optional[str], district: Optional[str]) -> Optional[str]:
    if district and district.strip():
        return district.strip().lower()
    if landmark and "," in landmark:
        tail = landmark.split(",")[-1].strip().lower()
        if len(tail) >= 3:
            return tail
    return None


def match_sachet_alert(
    store: SQLiteStore,
    landmark: Optional[str],
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    district: Optional[str] = None,
) -> Optional[SachetAlert]:
    """Cross-check incident district and GPS distance against cached SACHET alerts; fallback to landmark."""
    alerts = store.list_sachet_alerts()
    if not alerts:
        return None

    district_hint = _extract_district_hint(landmark, district)

    if lat is not None and lng is not None:
        for alert in alerts:
            haystack = f"{alert.area_desc} {alert.polygon_or_district}".lower()
            district_match = bool(district_hint and district_hint in haystack)
            coords = _extract_alert_coords(alert.polygon_or_district)
            distance_match = any(
                haversine_meters(lat, lng, alat, alng) <= SACHET_GPS_RADIUS_METERS
                for alat, alng in coords
            )
            if distance_match or district_match:
                return alert

    if district_hint:
        for alert in alerts:
            haystack = f"{alert.area_desc} {alert.polygon_or_district}".lower()
            if district_hint in haystack:
                return alert

    if landmark:
        tokens = [
            t.lower()
            for t in landmark.replace(",", " ").split()
            if len(t) >= 3 and t.lower() not in _GENERIC_LANDMARK_TOKENS
        ]
        for alert in alerts:
            haystack = f"{alert.area_desc} {alert.polygon_or_district}".lower()
            if any(tok in haystack for tok in tokens):
                return alert
    return None
