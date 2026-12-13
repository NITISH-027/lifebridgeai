"use client";

import { useEffect, useRef, useState } from "react";
import { AnalysingScreen } from "../components/AnalysingScreen";
import { ExportScreen } from "../components/ExportScreen";
import { IncidentsHistoryScreen } from "../components/IncidentsHistoryScreen";
import { IntakeForm } from "../components/IntakeForm";
import { ResponderDispatchDrawer } from "../components/ResponderDispatchDrawer";
import { SeverityShell } from "../components/SeverityShell";
import { VictimSurvivalCard } from "../components/VictimSurvivalCard";
import {
  compressImageToWebP,
  encodePlusCode,
  extractExif,
  flushPendingReports,
  getOrCreateDeviceHash,
  getPendingReportCount,
  submitReportWithFallback,
} from "../lib/edgeProcessor";
import type {
  ExifMetadata,
  ResponderView,
  Severity,
  TriageResponse,
  VictimView,
} from "../lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const GEOLOCATION_TIMEOUT_MS = 6000;

type ActiveScreen = "intake" | "analysing" | "survival" | "dispatch" | "export" | "history";

function buildTriageFromResponder(inc: ResponderView): TriageResponse {
  return {
    incident_id: inc.incident_id,
    model_used: "cached-incident",
    fallback_used: false,
    victim_view: {
      incident_id: inc.incident_id,
      primary_category: inc.primary_category,
      final_severity: inc.final_severity,
      summary_en: inc.verification_reason,
      summary_hi: inc.verification_reason,
      immediate_steps: [],
      do_not_do: inc.do_not_do,
      missing_critical_slots: [],
      verified_helplines: inc.verified_helplines,
      sms_fallback_uri: "sms:112",
      bystander_rights_notice: inc.bystander_rights_notice,
      safeguarding_notice: inc.safeguarding_notice,
    },
    responder_view: inc,
  };
}

export default function CrisisIntakePage() {
  const [screen, setScreen] = useState<ActiveScreen>("intake");
  const [text, setText] = useState("");
  const [landmark, setLandmark] = useState("");
  const [lat, setLat] = useState<number | null>(null);
  const [lng, setLng] = useState<number | null>(null);
  const [accuracyM, setAccuracyM] = useState<number | null>(null);
  const [plusCode, setPlusCode] = useState<string | null>(null);
  const [exif, setExif] = useState<ExifMetadata>({ exif_present: false });
  const [imageWebp, setImageWebp] = useState<Blob | null>(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [imageStats, setImageStats] = useState<string | null>(null);
  const [audioBlob, setAudioBlob] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);

  const [isOnline, setIsOnline] = useState(true);
  const [pendingCount, setPendingCount] = useState(0);
  const [statusMessage, setStatusMessage] = useState("");
  const [triage, setTriage] = useState<TriageResponse | null>(null);
  const [offlineCard, setOfflineCard] = useState<VictimView | null>(null);
  const [incidents, setIncidents] = useState<ResponderView[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const mainRef = useRef<HTMLElement | null>(null);
  const isFirstRenderRef = useRef(true);

  useEffect(() => {
    setIsOnline(navigator.onLine);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    getPendingReportCount().then(setPendingCount).catch(() => {});

    const handleOnline = async () => {
      setIsOnline(true);
      const synced = await flushPendingReports(API_BASE);
      if (synced > 0) {
        setStatusMessage(`Connection restored. Synced ${synced} queued report(s).`);
      }
      getPendingReportCount().then(setPendingCount).catch(() => {});
    };
    const handleOffline = () => {
      setIsOnline(false);
      setStatusMessage("Offline mode active. Reports will queue locally.");
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  useEffect(() => {
    if (isFirstRenderRef.current) {
      isFirstRenderRef.current = false;
      return;
    }
    const heading = mainRef.current?.querySelector<HTMLElement>("h1");
    if (heading) {
      heading.setAttribute("tabindex", "-1");
      heading.focus();
    }
  }, [screen]);

  useEffect(() => {
    return () => {
      if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    };
  }, [photoPreviewUrl]);

  async function loadHistory() {
    setHistoryLoading(true);
    setScreen("history");
    try {
      const res = await fetch(`${API_BASE}/api/v1/incidents?limit=25`);
      if (res.ok) {
        const data = await res.json();
        setIncidents(data.incidents || []);
      }
    } finally {
      setHistoryLoading(false);
    }
  }

  function captureGps() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const la = pos.coords.latitude;
        const ln = pos.coords.longitude;
        const code = encodePlusCode(la, ln);
        setLat(la);
        setLng(ln);
        setAccuracyM(pos.coords.accuracy);
        setPlusCode(code);
        setStatusMessage(`GPS locked at Plus Code ${code}.`);
      },
      () => setStatusMessage("Unable to access GPS. Enter landmark manually."),
      { enableHighAccuracy: true, timeout: GEOLOCATION_TIMEOUT_MS }
    );
  }

  async function handlePhotoChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const parsedExif = await extractExif(file);
    setExif(parsedExif);
    const compressed = await compressImageToWebP(file);
    setImageWebp(compressed);
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    setPhotoPreviewUrl(URL.createObjectURL(compressed));
    setImageStats(
      `${(file.size / 1024).toFixed(0)} KB -> ${(compressed.size / 1024).toFixed(1)} KB WebP (EXIF: ${
        parsedExif.exif_present ? "Yes" : "No"
      })`
    );
  }

  async function toggleVoiceRecording() {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "audio/ogg";
    const rec = new MediaRecorder(stream, { mimeType });
    chunksRef.current = [];
    rec.ondataavailable = (ev) => {
      if (ev.data.size > 0) chunksRef.current.push(ev.data);
    };
    rec.onstop = () => {
      setAudioBlob(new Blob(chunksRef.current, { type: mimeType }));
      stream.getTracks().forEach((t) => t.stop());
    };
    recorderRef.current = rec;
    rec.start();
    setRecording(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim() && !imageWebp && !audioBlob) {
      setStatusMessage("Please provide emergency text, photo, or voice evidence.");
      return;
    }
    setScreen("analysing");
    const result = await submitReportWithFallback(
      {
        id: `OFF-${Date.now().toString(36).toUpperCase()}`,
        createdAt: new Date().toISOString(),
        text,
        imageWebp,
        audioBlob,
        exif,
        lat,
        lng,
        accuracyM,
        plusCode,
        landmark,
        deviceHash: getOrCreateDeviceHash(),
      },
      API_BASE
    );
    if (result.mode === "online") {
      setTriage(result.response);
      setOfflineCard(null);
      setStatusMessage(`Incident ${result.response.incident_id} triaged.`);
    } else {
      setOfflineCard(result.offlineCard);
      setTriage(null);
      setStatusMessage("Offline survival card generated and report queued.");
      getPendingReportCount().then(setPendingCount).catch(() => {});
    }
    setScreen("survival");
  }

  async function handleRefineSlot(_slot: string, payload: Record<string, unknown>) {
    if (!triage) return;
    const res = await fetch(`${API_BASE}/api/v1/incidents/${triage.incident_id}/refine`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      setTriage(await res.json());
    }
  }

  const activeSeverity: Severity =
    triage?.victim_view.final_severity ||
    offlineCard?.final_severity ||
    "LOW";

  return (
    <SeverityShell severity={screen === "intake" || screen === "analysing" ? "LOW" : activeSeverity}>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <button
          type="button"
          onClick={() => setScreen("intake")}
          className="flex min-h-[44px] items-center gap-2 text-left text-xs font-extrabold uppercase tracking-wider"
          style={{ color: "var(--color-ink)" }}
        >
          <span
            aria-hidden="true"
            style={{ backgroundColor: "var(--color-info-dot)" }}
            className="inline-block h-2.5 w-2.5 rounded-[var(--radius-pill)]"
          />
          <span>LIFEBRIDGE</span>
        </button>

        <nav aria-label="Primary actions" className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={loadHistory}
            className="lb-pill-chip px-4 py-2 text-xs font-bold"
          >
            Incidents
          </button>
          <span
            style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
            className="lb-pill-chip inline-flex items-center px-4 py-2 font-bold"
          >
            {isOnline ? "ONLINE" : "OFFLINE / 2G FALLBACK"}
          </span>
          {pendingCount > 0 && (
            <span
              style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
              className="lb-pill-chip inline-flex items-center px-4 py-2 font-bold"
            >
              {pendingCount} queued
            </span>
          )}
        </nav>
      </header>

      <div aria-live="polite" className="sr-only">
        {statusMessage}
      </div>

      <main id="main-content" ref={mainRef}>
        {screen === "intake" && (
          <IntakeForm
            text={text}
            onTextChange={setText}
            landmark={landmark}
            onLandmarkChange={setLandmark}
            plusCode={plusCode}
            photoPreviewUrl={photoPreviewUrl}
            imageStats={imageStats}
            recording={recording}
            audioSizeBytes={audioBlob ? audioBlob.size : null}
            onCaptureGps={captureGps}
            onPhotoChange={handlePhotoChange}
            onToggleVoice={toggleVoiceRecording}
            onSubmit={handleSubmit}
            onOpenHistory={loadHistory}
          />
        )}

        {screen === "analysing" && <AnalysingScreen />}

        {screen === "survival" && (offlineCard || triage) && (
          <VictimSurvivalCard
            view={offlineCard || triage!.victim_view}
            responderView={triage?.responder_view}
            modelUsed={triage?.model_used}
            fallbackUsed={triage?.fallback_used}
            isOffline={Boolean(offlineCard)}
            onRefineSlot={triage ? handleRefineSlot : undefined}
            onOpenDispatch={triage ? () => setScreen("dispatch") : undefined}
          />
        )}

        {screen === "dispatch" && triage && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.1fr_0.9fr] lg:items-start">
            <div className="hidden lg:block">
              <VictimSurvivalCard
                view={triage.victim_view}
                responderView={triage.responder_view}
                modelUsed={triage.model_used}
                fallbackUsed={triage.fallback_used}
                headingAs="h2"
                onRefineSlot={handleRefineSlot}
              />
            </div>
            <ResponderDispatchDrawer
              view={triage.responder_view}
              headingAs="h1"
              onClose={() => setScreen("survival")}
              onOpenExport={() => setScreen("export")}
            />
          </div>
        )}

        {screen === "export" && triage && (
          <ExportScreen
            incidentId={triage.incident_id}
            apiBase={API_BASE}
            onBack={() => setScreen("dispatch")}
          />
        )}

        {screen === "history" && (
          <IncidentsHistoryScreen
            incidents={incidents}
            loading={historyLoading}
            onSelectIncident={(inc) => {
              setTriage(buildTriageFromResponder(inc));
              setScreen("dispatch");
            }}
            onBack={() => setScreen("intake")}
          />
        )}
      </main>
    </SeverityShell>
  );
}
