"use client";

import { useState } from "react";

interface ExportScreenProps {
  incidentId: string;
  apiBase: string;
  onBack: () => void;
}

const PUBLIC_GUARANTEES = [
  "Ready to share with public",
  "Privacy and safety protected",
  "Retains incident, severity and action",
];

export function ExportScreen({ incidentId, apiBase, onBack }: ExportScreenProps) {
  const [selectedMode, setSelectedMode] = useState<"public" | "authority">("public");
  const [exportJson, setExportJson] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleGenerate() {
    setLoading(true);
    setErrorMsg(null);
    try {
      const headers: Record<string, string> = {};
      if (selectedMode === "authority") {
        headers["X-Authority-Key"] = process.env.NEXT_PUBLIC_AUTHORITY_KEY || "";
      }
      const res = await fetch(
        `${apiBase}/api/v1/incidents/${incidentId}/export?mode=${selectedMode}`,
        { headers }
      );
      if (res.ok) {
        const data = await res.json();
        setExportJson(JSON.stringify(data, null, 2));
      } else {
        setExportJson(null);
        setErrorMsg(
          res.status === 401
            ? "Authority export denied (401): invalid or missing X-Authority-Key."
            : `Export failed (HTTP ${res.status}).`
        );
      }
    } catch {
      setErrorMsg("Network error while generating export packet.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section aria-labelledby="export-heading" className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1
          id="export-heading"
          style={{ fontSize: "var(--text-display)", color: "var(--color-ink)" }}
          className="font-extrabold tracking-tight"
        >
          Export
        </h1>
        <button
          type="button"
          onClick={onBack}
          className="lb-pill-secondary px-5 py-2 text-sm font-semibold"
        >
          Back to incident
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 lg:gap-6">
        <button
          type="button"
          aria-pressed={selectedMode === "public"}
          onClick={() => setSelectedMode("public")}
          style={{
            borderColor:
              selectedMode === "public" ? "var(--color-ink)" : "var(--border-subtle)",
            borderWidth: selectedMode === "public" ? "2px" : "1px",
          }}
          className="lb-card p-6 text-left"
        >
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              style={{ backgroundColor: "var(--color-info-dot)" }}
              className="inline-block h-3 w-3 shrink-0 rounded-[var(--radius-pill)]"
            />
            <span
              style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
              className="font-bold"
            >
              Public-safe
            </span>
          </div>
          <p
            style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
            className="mt-2"
          >
            Names, phone numbers and exact GPS removed
          </p>
          <ul className="mt-4 space-y-2">
            {PUBLIC_GUARANTEES.map((line) => (
              <li
                key={line}
                style={{ fontSize: "var(--text-label)", color: "var(--color-ink)" }}
                className="flex items-center gap-2"
              >
                <span
                  aria-hidden="true"
                  style={{
                    backgroundColor: "var(--color-success-dot)",
                    color: "var(--color-ink-contrast)",
                  }}
                  className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-[var(--radius-pill)] text-xs font-bold"
                >
                  ✓
                </span>
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </button>

        <button
          type="button"
          aria-pressed={selectedMode === "authority"}
          onClick={() => setSelectedMode("authority")}
          style={{
            borderColor:
              selectedMode === "authority" ? "var(--color-ink)" : "var(--border-subtle)",
            borderWidth: selectedMode === "authority" ? "2px" : "1px",
          }}
          className="lb-card p-6 text-left"
        >
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              style={{ backgroundColor: "var(--color-accent)" }}
              className="inline-block h-3 w-3 shrink-0 rounded-[var(--radius-pill)]"
            />
            <span
              style={{ fontSize: "var(--text-h1)", color: "var(--color-ink)" }}
              className="font-bold"
            >
              Authority full packet
            </span>
          </div>
          <p
            style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
            className="mt-2"
          >
            Everything, including the evidence chain
          </p>
        </button>
      </div>

      <p
        style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
        className="text-center"
      >
        Emergency numbers resolved from India&apos;s verified ERSS registry (112).
      </p>

      <div className="flex justify-center">
        <button
          type="button"
          disabled={loading}
          onClick={handleGenerate}
          className="lb-pill-primary w-full px-8 py-3 text-base font-bold lg:w-auto lg:min-w-[240px]"
        >
          {loading ? "Generating..." : "Generate"}
        </button>
      </div>

      {errorMsg && (
        <div
          role="alert"
          style={{ fontSize: "var(--text-label)", color: "var(--color-danger-dot)" }}
          className="lb-card p-4 font-semibold"
        >
          {errorMsg}
        </div>
      )}

      {exportJson && (
        <div className="lb-card p-6">
          <h2
            style={{ fontSize: "var(--text-label)", color: "var(--color-muted)" }}
            className="mb-2 font-bold uppercase tracking-wider"
          >
            {selectedMode === "public" ? "Public-safe" : "Authority full packet"} ({incidentId})
          </h2>
          <pre
            style={{ fontSize: "var(--text-micro)", color: "var(--color-ink)" }}
            className="max-h-72 overflow-auto font-mono"
          >
            {exportJson}
          </pre>
        </div>
      )}
    </section>
  );
}
