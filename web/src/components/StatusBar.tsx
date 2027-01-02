"use client";
// VS Code-style bottom bar: what's loaded, where the Simulator is, and which services are reachable.
import { StatusDot, useHealth } from "@/components/HealthIndicator";
import { useStudio } from "@/components/StudioProvider";

export function StatusBar() {
  const { sample, trace, step, origin } = useStudio();
  const health = useHealth();
  const up = health.kind === "up" ? health.health : null;
  const known = health.kind === "up" ? true : undefined;
  const events = trace.events?.length ?? 0;

  return (
    <footer
      role="status"
      className="flex h-6 shrink-0 items-center gap-4 border-t border-line bg-surface px-3 text-2xs text-fg-muted tabular-nums"
    >
      <span className="font-mono text-fg">{sample?.source.main ?? "No program"}</span>
      <span className="max-md:hidden">
        {trace.program_id} · {trace.executor} · {trace.outcome.status}
        {origin.run === "example" && " (example)"}
      </span>
      <span className="max-md:hidden">
        Step {events ? step + 1 : 0} / {events}
      </span>

      <span className="flex-1" />

      <StatusDot
        label={health.kind === "checking" ? "Checking API…" : up ? `API v${up.version}` : "API offline"}
        on={health.kind === "checking" ? undefined : health.kind === "up"}
        title={health.kind === "down" ? "Start it with make dev-api" : undefined}
      />
      <StatusDot label="GnuCOBOL" on={known && up?.gnucobol} />
      <StatusDot label="Gemini" on={known && up?.gemini} />
    </footer>
  );
}
