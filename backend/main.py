"""LIFEBridge AI FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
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


def _parse_exif_json(exif_json: Optional[str]) -> ExifMetadata:
    if not exif_json:
        return ExifMetadata()
    try:
        return ExifMetadata.model_validate_json(exif_json)
    except Exception:
        return ExifMetadata(exif_present=False)


class AppContainer:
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


def create_app(
    db_path: Optional[str] = None,
    gateway: Optional[PerceptionGateway] = None,
    enable_background_sachet: bool = True,
) -> FastAPI:
    container = AppContainer(db_path=db_path, gateway=gateway)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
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

    @app.get("/health")
    def health() -> dict:
        return container.store.health_check()

    @app.post("/api/v1/triage", response_model=TriageResponse)
    async def triage(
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
        if not text and image_webp is None and audio is None:
            raise HTTPException(
                status_code=400,
                detail="Provide at least one modality: text, image_webp, or audio.",
            )

        exif = _parse_exif_json(exif_json)

        image_bytes = (
            await _read_bounded_upload(image_webp, MAX_IMAGE_BYTES, "image_webp")
            if image_webp is not None
            else None
        )
        image_mime = (image_webp.content_type or "image/webp") if image_webp else "image/webp"
        audio_bytes = (
            await _read_bounded_upload(audio, MAX_AUDIO_BYTES, "audio")
            if audio is not None
            else None
        )
        audio_mime = (audio.content_type or "audio/webm") if audio else "audio/webm"

        return await run_triage_pipeline(
            store=container.store,
            gateway=container.gateway,
            resource_repo=container.resource_repo,
            text=text,
            image_bytes=image_bytes,
            image_mime=image_mime,
            audio_bytes=audio_bytes,
            audio_mime=audio_mime,
            exif=exif,
            lat=lat,
            lng=lng,
            accuracy_m=accuracy_m,
            plus_code=plus_code,
            landmark=landmark,
            device_hash=device_hash,
        )

    @app.patch("/api/v1/incidents/{incident_id}/refine", response_model=TriageResponse)
    async def refine_incident(incident_id: str, slots: RefineRequest) -> TriageResponse:
        res = await refine_incident_pipeline(
            incident_id=incident_id,
            slots=slots,
            store=container.store,
            gateway=container.gateway,
            resource_repo=container.resource_repo,
        )
        if res is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        return res

    @app.get("/api/v1/incidents")
    def list_incidents(
        severity: Optional[str] = Query(default=None),
        verification_tier: Optional[str] = Query(default=None),
        category: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict:
        rows = container.store.list_incidents(
            severity=severity,
            verification_tier=verification_tier,
            category=category,
            limit=limit,
            offset=offset,
        )
        items = [
            row_to_responder_view(r, container.store, container.resource_repo).model_dump(mode="json")
            for r in rows
        ]
        return {"count": len(items), "incidents": items}

    @app.get("/api/v1/incidents/{incident_id}/export")
    def export_incident(
        incident_id: str,
        mode: str = Query(default="public", pattern="^(public|authority)$"),
        x_authority_key: Optional[str] = Header(default=None, alias="X-Authority-Key"),
    ) -> dict:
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
        packet = build_export_packet(
            incident_id=incident_id,
            mode=mode,
            store=container.store,
            resource_repo=container.resource_repo,
        )
        if packet is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        return packet

    @app.get("/api/v1/alerts/sachet")
    def get_sachet_alerts(district: Optional[str] = Query(default=None)) -> dict:
        alerts = container.store.list_sachet_alerts(district=district)
        return {
            "count": len(alerts),
            "etag": container.store.get_cached_etag(),
            "alerts": [a.model_dump(mode="json") for a in alerts],
        }

    return app


app = create_app()
