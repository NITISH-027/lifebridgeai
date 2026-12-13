"use client";

import type { ChangeEvent, FormEvent } from "react";

interface IntakeFormProps {
  text: string;
  onTextChange: (value: string) => void;
  landmark: string;
  onLandmarkChange: (value: string) => void;
  plusCode: string | null;
  photoPreviewUrl: string | null;
  imageStats: string | null;
  recording: boolean;
  audioSizeBytes: number | null;
  onCaptureGps: () => void;
  onPhotoChange: (e: ChangeEvent<HTMLInputElement>) => void;
  onToggleVoice: () => void;
  onSubmit: (e: FormEvent) => void;
  onOpenHistory: () => void;
}

export function IntakeForm({
  text,
  onTextChange,
  landmark,
  onLandmarkChange,
  plusCode,
  photoPreviewUrl,
  imageStats,
  recording,
  audioSizeBytes,
  onCaptureGps,
  onPhotoChange,
  onToggleVoice,
  onSubmit,
  onOpenHistory,
}: IntakeFormProps) {
  return (
    <section
      aria-labelledby="intake-heading"
      className="grid grid-cols-1 gap-8 lg:grid-cols-2 lg:items-start"
    >
      <form
        onSubmit={onSubmit}
        aria-label="Crisis emergency intake"
        className="space-y-4"
      >
        <h1
          id="intake-heading"
          tabIndex={-1}
          style={{ fontSize: "var(--text-display)", color: "var(--color-ink)" }}
          className="font-extrabold tracking-tight"
        >
          Report what you see
        </h1>

        <div className="lb-card p-5">
          <label
            htmlFor="emergency-description"
            style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
            className="block font-bold uppercase tracking-wider"
          >
            Describe emergency (English / Hindi / Hinglish)
          </label>
          <textarea
            id="emergency-description"
            value={text}
            onChange={(e) => onTextChange(e.target.value)}
            rows={3}
            placeholder="Water on the road outside my shop"
            style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
            className="mt-2 w-full bg-transparent"
          />
        </div>

        <div className="lb-card flex flex-wrap items-center justify-between gap-4 p-4">
          <div className="flex items-center gap-4">
            {photoPreviewUrl && (
              <img
                src={photoPreviewUrl}
                alt="Compressed crisis evidence preview"
                className="h-20 w-24 shrink-0 object-cover"
                style={{ borderRadius: "var(--radius-card)" }}
              />
            )}
            <label
              htmlFor="evidence-photo"
              className="flex min-h-[44px] cursor-pointer flex-col justify-center focus-within:ring-2"
            >
              <span
                style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
                className="flex items-center gap-2 font-bold"
              >
                <span
                  aria-hidden="true"
                  style={{ backgroundColor: "var(--color-info-dot)" }}
                  className="inline-block h-2.5 w-2.5 rounded-[var(--radius-pill)]"
                />
                Add photo
              </span>
              <span
                id="photo-upload-status"
                style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
              >
                {imageStats || "Auto WebP + EXIF"}
              </span>
              <input
                id="evidence-photo"
                type="file"
                accept="image/*"
                aria-describedby="photo-upload-status"
                onChange={onPhotoChange}
                className="sr-only"
              />
            </label>
          </div>

          <button
            type="button"
            aria-pressed={recording}
            onClick={onToggleVoice}
            className="lb-pill-chip px-4 py-2 text-xs font-bold"
          >
            {recording
              ? "Stop voice"
              : audioSizeBytes !== null
              ? `Voice (${(audioSizeBytes / 1024).toFixed(1)} KB)`
              : "Record voice"}
          </button>
        </div>

        <div className="lb-card space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span
              style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
              className="flex items-center gap-2 font-bold"
            >
              <span
                aria-hidden="true"
                style={{ backgroundColor: "var(--color-info-dot)" }}
                className="inline-block h-2.5 w-2.5 rounded-[var(--radius-pill)]"
              />
              Location
            </span>
            <button
              type="button"
              onClick={onCaptureGps}
              className="lb-pill-chip px-4 py-2 text-xs font-bold"
            >
              {plusCode ? `GPS: ${plusCode}` : "Auto-capture GPS"}
            </button>
          </div>

          <div>
            <label
              htmlFor="landmark-input"
              style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
              className="block font-semibold"
            >
              Landmark or District
            </label>
            <input
              id="landmark-input"
              type="text"
              value={landmark}
              onChange={(e) => onLandmarkChange(e.target.value)}
              placeholder="e.g., T Nagar, Chennai"
              style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
              className="mt-1 w-full bg-transparent"
            />
          </div>
        </div>

        <button
          type="submit"
          className="lb-pill-primary w-full px-6 py-4 text-base font-bold"
        >
          Analyse report
        </button>

        <p
          style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
          className="text-center"
        >
          Works offline, Queues and sends when signal returns.
        </p>
      </form>

      <aside aria-label="Area report summary" className="lb-card hidden p-6 lg:block">
        <div className="flex min-h-[340px] flex-col justify-between">
          <div className="space-y-2">
            <h2
              style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
              className="font-bold"
            >
              300 m Cluster Grid
            </h2>
            <p style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}>
              Reports within 300 m and 30 minutes automatically corroborate into one responder incident.
            </p>
          </div>
          <div className="flex items-center justify-between pt-6">
            <span style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}>
              {plusCode ? `Locked ${plusCode}` : "GPS ready on tap"}
            </span>
            <button
              type="button"
              onClick={onOpenHistory}
              className="lb-pill-secondary px-4 py-2 text-xs font-bold"
            >
              View active incidents
            </button>
          </div>
        </div>
      </aside>
    </section>
  );
}
