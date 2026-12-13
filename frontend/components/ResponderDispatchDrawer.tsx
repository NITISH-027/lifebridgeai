"use client";

import type { ResponderView } from "../lib/types";

interface Props {
  view: ResponderView;
  onClose?: () => void;
  onOpenExport: (mode: "public" | "authority") => void;
  headingAs?: "h1" | "h2";
}

export function ResponderDispatchDrawer({
  view,
  onClose,
  onOpenExport,
  headingAs = "h2",
}: Props) {
  const HeadingTag = headingAs;
  const hasAssignedTier =
    Boolean(view.ambulance_tier_needed) && view.ambulance_tier_needed !== "NONE";

  return (
    <aside
      aria-labelledby="dispatch-heading"
      className="lb-panel p-6 shadow-none"
    >
      <div className="flex items-center justify-between gap-4">
        <div>
          <p
            style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
            className="font-mono font-semibold"
          >
            {view.incident_id} • {view.verification_tier}
          </p>
          <HeadingTag
            id="dispatch-heading"
            style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
            className="font-extrabold tracking-tight"
          >
            Dispatch
          </HeadingTag>
        </div>

        {onClose && (
          <button
            type="button"
            aria-label="Close dispatch panel"
            onClick={onClose}
            className="lb-pill-secondary flex h-11 w-11 items-center justify-center text-base font-bold"
          >
            ×
          </button>
        )}
      </div>

      {view.supply_cap_flagged && (
        <div
          role="status"
          style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
          className="lb-card-accent mt-4 p-3 font-semibold"
        >
          Supply Cap Flag: Repeated FOOD_WATER_SHORTAGE request within 12h.
        </div>
      )}

      {view.modality_contradiction_detected && (
        <div
          role="alert"
          style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
          className="lb-card-accent mt-4 p-3 font-semibold"
        >
          Modality Contradiction: {view.contradiction_reason || "Text conflicts with visual/audio evidence."}
        </div>
      )}

      <div className="mt-5 space-y-3">
        <div className="lb-card p-4">
          <p
            style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
            className="flex items-center gap-2 font-semibold"
          >
            <span
              aria-hidden="true"
              style={{ backgroundColor: "var(--color-info-dot)" }}
              className="inline-block h-2 w-2 rounded-[var(--radius-pill)]"
            />
            Ambulance tier
          </p>
          <p
            style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
            className="mt-1 font-bold"
          >
            {hasAssignedTier ? view.ambulance_tier_needed : "Not assigned"}
          </p>
          {!hasAssignedTier && (
            <p style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}>
              Victim-side report — no responder tier assigned
            </p>
          )}
        </div>

        <div className="lb-card p-4">
          <p
            style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
            className="flex items-center gap-2 font-semibold"
          >
            <span
              aria-hidden="true"
              style={{ backgroundColor: "var(--color-info-dot)" }}
              className="inline-block h-2 w-2 rounded-[var(--radius-pill)]"
            />
            Vulnerable groups
          </p>
          <p
            style={{ fontSize: "var(--text-body)", color: "var(--color-ink)" }}
            className="mt-1 font-bold"
          >
            {view.vulnerable_groups.length ? view.vulnerable_groups.join(", ") : "None detected"}
          </p>
        </div>

        <div className="space-y-2">
          {view.verified_helplines.map((h) => (
            <a
              key={h.id}
              href={`tel:${h.phone}`}
              className="lb-card flex min-h-[52px] items-center justify-between gap-4 px-4 py-3"
            >
              <span className="flex items-center gap-3">
                <span
                  aria-hidden="true"
                  style={{ backgroundColor: "var(--color-accent)" }}
                  className="inline-block h-2.5 w-2.5 shrink-0 rounded-[var(--radius-pill)]"
                />
                <span
                  style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
                  className="font-extrabold font-mono"
                >
                  {h.phone}
                </span>
              </span>
              <span
                style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
                className="text-right font-medium"
              >
                {h.name}
              </span>
            </a>
          ))}
        </div>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <button
          type="button"
          onClick={() => onOpenExport("public")}
          className="lb-pill-secondary px-4 py-3 text-xs font-bold"
        >
          Export public-safe
        </button>
        <button
          type="button"
          onClick={() => onOpenExport("authority")}
          className="lb-pill-primary px-4 py-3 text-xs font-bold"
        >
          Export authority packet
        </button>
      </div>
    </aside>
  );
}
