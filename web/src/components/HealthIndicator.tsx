"use client";
// Polls GET /api/health. Used by the status bar for API, GnuCOBOL and Gemini availability.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Health } from "@/types/contracts";

const POLL_MS = 15_000;

export type HealthStatus = { kind: "checking" } | { kind: "down" } | { kind: "up"; health: Health };

export function useHealth(): HealthStatus {
  const [status, setStatus] = useState<HealthStatus>({ kind: "checking" });

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      api
        .health()
        .then((health) => !cancelled && setStatus({ kind: "up", health }))
        .catch(() => !cancelled && setStatus({ kind: "down" }));
    check();
    const id = setInterval(check, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  return status;
}

/** Coloured dot + label. `on` undefined means "unknown" (still checking or API down). */
export function StatusDot({ label, on, title }: { label: string; on: boolean | undefined; title?: string }) {
  const color = on === undefined ? "bg-fg-muted" : on ? "bg-ok" : "bg-danger";
  return (
    <span className="flex items-center gap-1.5" title={title}>
      <span aria-hidden className={`size-1.5 rounded-full ${color}`} />
      {label}
    </span>
  );
}
