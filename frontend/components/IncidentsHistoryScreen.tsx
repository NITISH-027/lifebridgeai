"use client";

import type { ResponderView } from "../lib/types";

interface IncidentsHistoryScreenProps {
  incidents: ResponderView[];
  loading: boolean;
  onSelectIncident: (inc: ResponderView) => void;
  onBack: () => void;
}

const DOT_COLORS: Record<string, string> = {
  CRITICAL: "var(--color-danger-dot)",
  HIGH: "var(--color-accent)",
  MEDIUM: "var(--color-info-dot)",
  LOW: "var(--color-success-dot)",
};

export function IncidentsHistoryScreen({
  incidents,
  loading,
  onSelectIncident,
  onBack,
}: IncidentsHistoryScreenProps) {
  const criticalCount = incidents.filter((i) => i.final_severity === "CRITICAL").length;
  const highCount = incidents.filter((i) => i.final_severity === "HIGH").length;
  const moderateCount = incidents.filter(
    (i) => i.final_severity === "MEDIUM" || i.final_severity === "LOW"
  ).length;

  return (
    <section aria-labelledby="incidents-heading" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1
            id="incidents-heading"
            style={{ fontSize: "var(--text-display)", color: "var(--color-ink)" }}
            className="font-extrabold tracking-tight"
          >
            Incidents
          </h1>
          <p style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}>
            {incidents.length} active, {criticalCount} needs you
          </p>
        </div>

        <button
          type="button"
          onClick={onBack}
          className="lb-pill-secondary px-5 py-2 text-sm font-semibold"
        >
          New report
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.5fr_1fr]">
        <div className="lb-card divide-y p-2" style={{ borderColor: "var(--border-subtle)" }}>
          {loading && (
            <p
              style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
              className="p-4"
            >
              Loading active incidents...
            </p>
          )}
          {!loading && incidents.length === 0 && (
            <p
              style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
              className="p-4"
            >
              No active incidents logged yet.
            </p>
          )}
          {incidents.map((inc) => (
            <button
              key={inc.incident_id}
              type="button"
              onClick={() => onSelectIncident(inc)}
              className="flex min-h-[52px] w-full items-center justify-between gap-4 px-4 py-3 text-left"
            >
              <span className="flex items-center gap-3">
                <span
                  aria-hidden="true"
                  style={{
                    backgroundColor: DOT_COLORS[inc.final_severity] || "var(--color-info-dot)",
                  }}
                  className="inline-block h-3 w-3 shrink-0 rounded-[var(--radius-pill)]"
                />
                <span
                  style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
                  className="font-bold"
                >
                  {inc.primary_category.replace(/_/g, " ")}
                </span>
              </span>
              <span
                style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                className="shrink-0 font-mono"
              >
                {inc.final_severity}, {inc.incident_id}
              </span>
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-4">
          {[
            { label: "CRITICAL", count: criticalCount, color: "var(--color-danger-dot)" },
            { label: "HIGH", count: highCount, color: "var(--color-accent)" },
            { label: "MODERATE", count: moderateCount, color: "var(--color-info-dot)" },
          ].map((item) => (
            <div key={item.label} className="lb-card flex items-center gap-4 p-5">
              <span
                aria-hidden="true"
                style={{
                  borderColor: item.color,
                  color: item.color,
                }}
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-pill)] border-2 text-base font-bold"
              >
                !
              </span>
              <div>
                <p
                  style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
                  className="font-extrabold leading-none"
                >
                  {item.count}
                </p>
                <p
                  style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                  className="mt-1 font-semibold uppercase tracking-wider"
                >
                  {item.label}
                </p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
