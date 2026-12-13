"use client";

import { useState } from "react";
import type { ResponderView, VictimView } from "../lib/types";

interface Props {
  view: VictimView;
  responderView?: ResponderView;
  modelUsed?: string;
  fallbackUsed?: boolean;
  isOffline?: boolean;
  onRefineSlot?: (slotKey: string, value: Record<string, unknown>) => Promise<void>;
  onOpenDispatch?: () => void;
  headingAs?: "h1" | "h2";
}

const SLOT_CHIPS: Record<string, { label: string; payload: Record<string, unknown> }> = {
  water_rising: { label: "Water is rising", payload: { water_rising: true } },
  trapped_indoors: { label: "Trapped indoors", payload: { trapped_indoors: true } },
  injury_status: { label: "Severe injuries", payload: { injury_status: "severe" } },
  conscious_breathing: { label: "Unconscious", payload: { conscious_breathing: false } },
  victim_count: { label: "3+ people affected", payload: { victim_count: 3 } },
  exact_location: { label: "Near main road", payload: { exact_location: "Near main road" } },
};

function resolveSlotChip(slot: string) {
  return (
    SLOT_CHIPS[slot] ?? {
      label: slot.replace(/_/g, " "),
      payload: { [slot]: true },
    }
  );
}

export function VictimSurvivalCard({
  view,
  responderView,
  modelUsed,
  fallbackUsed,
  isOffline,
  onRefineSlot,
  onOpenDispatch,
  headingAs = "h1",
}: Props) {
  const [lang, setLang] = useState<"en" | "hi">("en");
  const [busySlot, setBusySlot] = useState<string | null>(null);
  const HeadingTag = headingAs;

  return (
    <section
      aria-labelledby="survival-severity-heading"
      className="grid grid-cols-1 gap-6 lg:grid-cols-[1.15fr_0.85fr] lg:items-start"
    >
      {/* Left column: Primary 60-second survival card */}
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span
              style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}
              className="font-mono font-semibold"
            >
              {view.incident_id}
            </span>
            {modelUsed && (
              <span
                style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                className="lb-pill-chip px-3 py-1 font-mono"
              >
                {modelUsed}
                {fallbackUsed ? " (fallback)" : ""}
              </span>
            )}
            {isOffline && (
              <span
                style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
                className="lb-pill-chip px-3 py-1 font-bold"
              >
                OFFLINE QUEUED
              </span>
            )}
          </div>

          <button
            type="button"
            aria-pressed={lang === "hi"}
            onClick={() => setLang(lang === "en" ? "hi" : "en")}
            className="lb-pill-secondary px-4 py-2 text-xs font-bold"
          >
            {lang === "en" ? "हिंदी में देखें" : "View in English"}
          </button>
        </div>

        <div>
          <HeadingTag
            id="survival-severity-heading"
            style={{ fontSize: "var(--text-display)", color: "var(--color-ink)" }}
            className="font-black leading-none tracking-tight"
          >
            {view.final_severity}
          </HeadingTag>
          <p
            style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
            className="mt-2 max-w-prose font-medium"
          >
            {view.primary_category.replace(/_/g, " ")} —{" "}
            {lang === "en" ? view.summary_en : view.summary_hi}
          </p>
        </div>

        {view.sachet_alert_badge && (
          <div
            role="status"
            style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
            className="lb-card-accent p-4 font-semibold"
          >
            Official NDMA SACHET: {view.sachet_alert_badge}
          </div>
        )}

        {!isOffline && onRefineSlot && view.missing_critical_slots.length > 0 && (
          <div className="lb-card-accent p-5">
            <div className="flex items-center gap-2">
              <span
                aria-hidden="true"
                style={{ backgroundColor: "var(--color-accent)" }}
                className="inline-block h-3 w-3 shrink-0 rounded-[var(--radius-pill)]"
              />
              <h2
                style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
                className="font-bold"
              >
                One thing needs you
              </h2>
            </div>
            <p
              style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}
              className="mt-1"
            >
              Tap to confirm critical details for responders:
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {view.missing_critical_slots.slice(0, 3).map((slot) => {
                const chip = resolveSlotChip(slot);
                return (
                  <button
                    key={slot}
                    type="button"
                    aria-busy={busySlot === slot}
                    disabled={busySlot === slot}
                    onClick={async () => {
                      setBusySlot(slot);
                      try {
                        await onRefineSlot(slot, chip.payload);
                      } finally {
                        setBusySlot(null);
                      }
                    }}
                    className="lb-pill-secondary px-4 py-2 text-xs font-bold disabled:opacity-60"
                  >
                    {busySlot === slot ? "Updating..." : `+ ${chip.label}`}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="lb-card p-5">
          <h2
            style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
            className="font-bold uppercase tracking-wider"
          >
            {lang === "en" ? "Immediate 60-Second Steps" : "तुरंत करें (60 सेकंड)"}
          </h2>
          <ol className="mt-3 space-y-2">
            {view.immediate_steps.slice(0, 4).map((step, i) => (
              <li
                key={i}
                style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
                className="flex gap-3 py-1"
              >
                <span
                  aria-hidden="true"
                  style={{
                    backgroundColor: "var(--color-ink)",
                    color: "var(--color-ink-contrast)",
                  }}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--radius-pill)] text-xs font-bold"
                >
                  {i + 1}
                </span>
                <span>{lang === "en" ? step.step_en : step.step_hi}</span>
              </li>
            ))}
          </ol>
        </div>

        <div className="lb-card p-5">
          <h2
            style={{ fontSize: "var(--text-label)", color: "var(--color-danger-dot)" }}
            className="font-bold uppercase tracking-wider"
          >
            Do NOT Do
          </h2>
          <ul
            style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
            className="mt-2 list-disc space-y-1 pl-5"
          >
            {view.do_not_do.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>

        {view.bystander_rights_notice && (
          <div
            style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
            className="lb-card p-4"
          >
            {view.bystander_rights_notice}
          </div>
        )}

        {view.safeguarding_notice && (
          <div
            style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
            className="lb-card p-4"
          >
            {view.safeguarding_notice}
          </div>
        )}

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {view.verified_helplines.map((h) => (
            <a
              key={h.id}
              href={`tel:${h.phone}`}
              className="lb-pill-secondary flex items-center justify-between px-4 py-3 text-sm font-bold"
            >
              <span className="truncate pr-2">{h.name}</span>
              <span className="shrink-0 font-mono text-base">{h.phone}</span>
            </a>
          ))}
          <a
            href={view.sms_fallback_uri}
            className="lb-pill-primary flex items-center justify-center px-5 py-3 text-sm font-bold sm:col-span-2"
          >
            Send 112 SOS SMS (Works on 2G / No Data)
          </a>
        </div>

        {onOpenDispatch && (
          <div className="lg:hidden">
            <button
              type="button"
              onClick={onOpenDispatch}
              className="lb-pill-primary w-full px-6 py-3 text-sm font-bold"
            >
              Responder actions
            </button>
          </div>
        )}

        <p style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}>
          Emergency numbers resolved from India&apos;s verified ERSS registry (112).
        </p>
      </div>

      {/* Right column: Evidence, Urgency Rubric, Location, Provenance Citations */}
      {responderView && (
        <div className="space-y-4">
          <div className="lb-card p-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2
                  style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
                  className="font-bold"
                >
                  Urgency
                </h2>
                <ul
                  style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}
                  className="mt-2 space-y-1"
                >
                  {responderView.urgency_rubric.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </div>
              <span
                style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
                className="shrink-0 font-extrabold"
              >
                +{responderView.urgency_rubric.length}
              </span>
            </div>
          </div>

          <div className="lb-card p-5">
            <h2
              style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
              className="font-bold"
            >
              Location
            </h2>
            <dl
              style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}
              className="mt-2 space-y-2"
            >
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 font-medium">
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: "var(--color-info-dot)" }}
                    className="inline-block h-2 w-2 rounded-[var(--radius-pill)]"
                  />
                  GPS
                </dt>
                <dd style={{ color: "var(--color-ink)" }} className="font-mono">
                  {responderView.location.lat !== null && responderView.location.lat !== undefined
                    ? `${responderView.location.lat.toFixed(4)}, ${responderView.location.lng?.toFixed(4)}`
                    : "Not captured"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 font-medium">
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: "var(--color-info-dot)" }}
                    className="inline-block h-2 w-2 rounded-[var(--radius-pill)]"
                  />
                  Plus code
                </dt>
                <dd style={{ color: "var(--color-ink)" }} className="font-mono">
                  {responderView.location.plus_code || "—"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-2 font-medium">
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: "var(--color-info-dot)" }}
                    className="inline-block h-2 w-2 rounded-[var(--radius-pill)]"
                  />
                  Landmark
                </dt>
                <dd style={{ color: "var(--color-ink)" }}>
                  {responderView.location.landmark || "—"}
                </dd>
              </div>
            </dl>
          </div>

          <div className="lb-card p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2
                style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
                className="font-bold"
              >
                Citations
              </h2>
              <span
                style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                className="font-mono font-semibold"
              >
                {responderView.verification_tier} (x{responderView.corroboration_count})
              </span>
            </div>
            <p
              style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
              className="mt-1"
            >
              {responderView.verification_reason}
            </p>
            <ul className="mt-3 space-y-2">
              {responderView.evidence_citations.map((cit, i) => (
                <li key={i} className="space-y-0.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
                      className="flex items-center gap-2 font-bold capitalize"
                    >
                      <span
                        aria-hidden="true"
                        style={{
                          backgroundColor:
                            cit.inferred_severity === "CRITICAL"
                              ? "var(--color-accent)"
                              : "var(--color-info-dot)",
                        }}
                        className="inline-block h-2.5 w-2.5 rounded-[var(--radius-pill)]"
                      />
                      {cit.modality}, {cit.inferred_severity.toLowerCase()}
                    </span>
                    <span
                      style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                      className="font-mono"
                    >
                      {cit.attribution}
                    </span>
                  </div>
                  <p style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}>
                    {cit.claim} — {cit.evidence}
                  </p>
                </li>
              ))}
            </ul>
          </div>

          {onOpenDispatch && (
            <button
              type="button"
              onClick={onOpenDispatch}
              className="lb-pill-primary hidden w-full px-6 py-3 text-sm font-bold lg:block"
            >
              Responder actions
            </button>
          )}
        </div>
      )}
    </section>
  );
}
