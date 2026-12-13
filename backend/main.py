"""LIFEBridge AI FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .db import SQLiteStore
from .kernel.contracts import ExifMetadata, RefineRequest, TriageResponse
from .kernel.resource_router import JsonResourceRepository
from .services.gemini_perception import GeminiPerceptionGateway, PerceptionGateway
from .services.pipeline import (
    build_export_packet,
    refine_incident_pipeline,
    row_to_responder_view,
    run_triage_pipeline,
)
from .services.sachet_sync import sync_sachet_feed

DATA_DIR = Path(__file__).parent / "data"
RESOURCES_PATH = DATA_DIR / "india_verified_resources.json"
SACHET_POLL_INTERVAL_SECONDS = 300
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_AUDIO_BYTES = 2 * 1024 * 1024

router = APIRouter()


def _parse_exif_json(exif_json: Optional[str]) -> ExifMetadata:
    if not exif_json:
        return ExifMetadata()
    try:
        return ExifMetadata.model_validate_json(exif_json)
    except Exception:
        return ExifMetadata(exif_present=False)


async def _read_bounded_upload(upload: UploadFile, max_bytes: int, field_name: str) -> bytes:
    if upload.size is not None and upload.size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"{field_name} exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
        )
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"{field_name} exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
        )
    return data


@dataclass(frozen=True)
class TriageInput:
    """Validated multipart form payload for /api/v1/triage."""

    text: Optional[str]
    image_bytes: Optional[bytes]
    image_mime: str
    audio_bytes: Optional[bytes]
    audio_mime: str
    exif: ExifMetadata
    lat: Optional[float]
    lng: Optional[float]
    accuracy_m: Optional[float]
    plus_code: Optional[str]
    landmark: Optional[str]
    device_hash: str

    @classmethod
    async def from_form(
        cls,
        *,
        text: Optional[str],
        image_webp: Optional[UploadFile],
        audio: Optional[UploadFile],
        exif_json: Optional[str],
        lat: Optional[float],
        lng: Optional[float],
        accuracy_m: Optional[float],
        plus_code: Optional[str],
        landmark: Optional[str],
        device_hash: str,
    ) -> "TriageInput":
        """Parse and bound multipart uploads and EXIF metadata before pipeline execution."""
        if not text and image_webp is None and audio is None:
            raise HTTPException(
                status_code=400,
                detail="Provide at least one modality: text, image_webp, or audio.",
            )
        image_bytes = (
            await _read_bounded_upload(image_webp, MAX_IMAGE_BYTES, "image_webp")
            if image_webp is not None
            else None
        )
        audio_bytes = (
            await _read_bounded_upload(audio, MAX_AUDIO_BYTES, "audio")
            if audio is not None
            else None
        )
        return cls(
            text=text,
            image_bytes=image_bytes,
            image_mime=(image_webp.content_type or "image/webp") if image_webp else "image/webp",
            audio_bytes=audio_bytes,
            audio_mime=(audio.content_type or "audio/webm") if audio else "audio/webm",
            exif=_parse_exif_json(exif_json),
            lat=lat,
            lng=lng,
            accuracy_m=accuracy_m,
            plus_code=plus_code,
            landmark=landmark,
            device_hash=device_hash,
        )


def _get_container(request: Request) -> "AppContainer":
    return request.app.state.container


class AppContainer:
    """Dependency container holding store, verified resource repository, and perception gateway."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        gateway: Optional[PerceptionGateway] = None,
    ) -> None:
        resolved_db = db_path or os.getenv("LIFEBRIDGE_DB_PATH", "lifebridge.db")
        self.store = SQLiteStore(resolved_db)
        self.resource_repo = JsonResourceRepository(RESOURCES_PATH)
        self.store.seed_verified_resources(self.resource_repo.list_all())
        self.gateway: PerceptionGateway = gateway or GeminiPerceptionGateway()


@router.get("/health")
def health(request: Request) -> dict:
    """Return database and cache readiness metrics."""
    return _get_container(request).store.health_check()


@router.post("/api/v1/triage", response_model=TriageResponse)
async def triage(
    request: Request,
    text: Optional[str] = Form(default=None),
    image_webp: Optional[UploadFile] = File(default=None),
    audio: Optional[UploadFile] = File(default=None),
    exif_json: Optional[str] = Form(default=None),
    lat: Optional[float] = Form(default=None),
    lng: Optional[float] = Form(default=None),
    accuracy_m: Optional[float] = Form(default=None),
    plus_code: Optional[str] = Form(default=None),
    landmark: Optional[str] = Form(default=None),
    device_hash: str = Form(default="anonymous-device"),
) -> TriageResponse:
    """Ingest multimodal crisis evidence and return Victim and Responder views."""
    payload = await TriageInput.from_form(
        text=text, image_webp=image_webp, audio=audio, exif_json=exif_json,
        lat=lat, lng=lng, accuracy_m=accuracy_m, plus_code=plus_code,
        landmark=landmark, device_hash=device_hash,
    )
    c = _get_container(request)
    return await run_triage_pipeline(
        store=c.store, gateway=c.gateway, resource_repo=c.resource_repo, **payload.__dict__
    )


@router.patch("/api/v1/incidents/{incident_id}/refine", response_model=TriageResponse)
async def refine_incident(
    request: Request, incident_id: str, slots: RefineRequest
) -> TriageResponse:
    """Apply one-tap slot answers and re-run the deterministic safety kernel."""
    c = _get_container(request)
    res = await refine_incident_pipeline(
        incident_id=incident_id,
        slots=slots,
        store=c.store,
        gateway=c.gateway,
        resource_repo=c.resource_repo,
    )
    if res is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return res


@router.get("/api/v1/incidents")
def list_incidents(
    request: Request,
    severity: Optional[str] = Query(default=None),
    verification_tier: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """List active clustered incidents with optional filters and pagination."""
    c = _get_container(request)
    rows = c.store.list_incidents(
        severity=severity,
        verification_tier=verification_tier,
        category=category,
        limit=limit,
        offset=offset,
    )
    items = [
        row_to_responder_view(r, c.store, c.resource_repo).model_dump(mode="json")
        for r in rows
    ]
    return {"count": len(items), "incidents": items}


@router.get("/api/v1/incidents/{incident_id}/export")
def export_incident(
    request: Request,
    incident_id: str,
    mode: str = Query(default="public", pattern="^(public|authority)$"),
    x_authority_key: Optional[str] = Header(default=None, alias="X-Authority-Key"),
) -> dict:
    """Export an incident packet in public-safe or authenticated authority mode."""
    if mode == "authority":
        expected_key = os.getenv("AUTHORITY_EXPORT_KEY", "")
        if (
            not expected_key
            or not x_authority_key
            or not hmac.compare_digest(x_authority_key, expected_key)
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing X-Authority-Key for authority export.",
            )
    c = _get_container(request)
    packet = build_export_packet(
        incident_id=incident_id,
        mode=mode,
        store=c.store,
        resource_repo=c.resource_repo,
    )
    if packet is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return packet


@router.get("/api/v1/alerts/sachet")
def get_sachet_alerts(
    request: Request, district: Optional[str] = Query(default=None)
) -> dict:
    """Serve locally cached NDMA SACHET alerts with optional district filtering."""
    c = _get_container(request)
    alerts = c.store.list_sachet_alerts(district=district)
    return {
        "count": len(alerts),
        "etag": c.store.get_cached_etag(),
        "alerts": [a.model_dump(mode="json") for a in alerts],
    }


def create_app(
    db_path: Optional[str] = None,
    gateway: Optional[PerceptionGateway] = None,
    enable_background_sachet: bool = True,
) -> FastAPI:
    """Build and configure the FastAPI application with lifespan SACHET sync."""
    container = AppContainer(db_path=db_path, gateway=gateway)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        """Manage background SACHET feed polling during app lifespan."""
        task: Optional[asyncio.Task[None]] = None
        if enable_background_sachet:
            async def _poll_loop() -> None:
                while True:
                    await sync_sachet_feed(container.store)
                    await asyncio.sleep(SACHET_POLL_INTERVAL_SECONDS)

            task = asyncio.create_task(_poll_loop())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()

    app = FastAPI(
        title="LIFEBridge AI",
        description="Hybrid neuro-symbolic crisis response API",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.container = container

    extra_origins = [
        o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", *extra_origins],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
