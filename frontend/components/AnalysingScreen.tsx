"use client";

interface AnalysingScreenProps {
  modelName?: string;
}

const STEPS = [
  "Reading text",
  "Inspecting photo",
  "Cross-checking evidence",
];

export function AnalysingScreen({
  modelName = "gemini-flash-lite-latest",
}: AnalysingScreenProps) {
  return (
    <section
      aria-labelledby="analysing-heading"
      aria-busy="true"
      className="flex min-h-[75vh] flex-col items-center justify-center px-4 text-center"
    >
      <div
        aria-hidden="true"
        className="lb-ring mb-8 h-32 w-32 lg:h-40 lg:w-40"
      />

      <h1
        id="analysing-heading"
        style={{ fontSize: "var(--text-display)", color: "var(--color-ink)" }}
        className="font-extrabold tracking-tight"
      >
        Analysing
      </h1>

      <ul className="mt-6 flex flex-col items-start gap-3 lg:flex-row lg:items-center lg:gap-8">
        {STEPS.map((label) => (
          <li
            key={label}
            style={{ fontSize: "var(--text-body)", color: "var(--color-muted)" }}
            className="flex items-center gap-2 font-medium"
          >
            <span
              aria-hidden="true"
              style={{ backgroundColor: "var(--color-info-dot)" }}
              className="inline-block h-2.5 w-2.5 shrink-0 rounded-[var(--radius-pill)]"
            />
            <span>{label}</span>
          </li>
        ))}
      </ul>

      <p
        style={{ fontSize: "var(--text-micro)", color: "var(--color-muted)" }}
        className="mt-16 font-medium"
      >
        {modelName}
      </p>
    </section>
  );
}
