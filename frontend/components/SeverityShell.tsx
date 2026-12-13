"use client";

import type { ReactNode } from "react";
import type { Severity } from "../lib/types";

interface SeverityShellProps {
  severity?: Severity;
  children: ReactNode;
}

const SEVERITY_GRADIENTS: Record<Severity, string> = {
  LOW: "var(--sev-low-gradient)",
  MEDIUM: "var(--sev-moderate-gradient)",
  HIGH: "var(--sev-high-gradient)",
  CRITICAL: "var(--sev-critical-gradient)",
};

export function SeverityShell({ severity = "LOW", children }: SeverityShellProps) {
  return (
    <div
      style={{ background: SEVERITY_GRADIENTS[severity], color: "var(--color-ink)" }}
      className="min-h-screen w-full transition-colors duration-300"
    >
      <div className="mx-auto max-w-6xl px-4 py-6 lg:px-8 lg:py-10">{children}</div>
    </div>
  );
}
