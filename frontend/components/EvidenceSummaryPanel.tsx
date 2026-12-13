"use client";

import type { ResponderView } from "../lib/types";

interface EvidenceSummaryPanelProps {
  responderView: ResponderView;
  onOpenDispatch?: () => void;
}

export function EvidenceSummaryPanel({
  responderView,
  onOpenDispatch,
}: EvidenceSummaryPanelProps) {
  return (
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
              {responderView.location.plus_code ? (
                responderView.location.plus_code
              ) : (
                <>
                  <span aria-hidden="true">—</span>
                  <span className="sr-only">Not provided</span>
                </>
              )}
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
              {responderView.location.landmark ? (
                responderView.location.landmark
              ) : (
                <>
                  <span aria-hidden="true">—</span>
                  <span className="sr-only">Not provided</span>
                </>
              )}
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
  );
}
