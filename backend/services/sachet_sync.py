"""NDMA SACHET CAP RSS/XML feed sync with ETag (If-None-Match / 304) caching."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import List, Optional

import httpx

from ..db import SQLiteStore
from ..kernel.contracts import SachetAlert

logger = logging.getLogger(__name__)

SACHET_CAP_FEED_URL = "https://sachet.ndma.gov.in/CapFeed"
SACHET_CONNECT_TIMEOUT_SECONDS = 3.0
SACHET_READ_TIMEOUT_SECONDS = 8.0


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


def match_sachet_alert(
    store: SQLiteStore,
    landmark: Optional[str],
) -> Optional[SachetAlert]:
    """Cross-check incident landmark/district against locally cached SACHET alerts."""
    alerts = store.list_sachet_alerts()
    if not alerts:
        return None
    if landmark:
        tokens = [t.lower() for t in landmark.split() if len(t) >= 3]
        for alert in alerts:
            haystack = f"{alert.area_desc} {alert.polygon_or_district}".lower()
            if any(tok in haystack for tok in tokens):
                return alert
    return None
