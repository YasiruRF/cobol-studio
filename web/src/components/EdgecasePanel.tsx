"use client";
// Placeholder run summary. W-05 adds class chips, the result bar, discrepancy rows and regression actions.
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";

export function EdgecasePanel() {
  const { edgecaseRun, origin } = useStudio();
  const { summary } = edgecaseRun;
  const stats = [
    { label: "Cases", value: summary.total, tone: "text-fg-strong" },
    { label: "Matched", value: summary.matched, tone: "text-ok" },
    { label: "Mismatched", value: summary.mismatched, tone: "text-danger" },
    { label: "Errors", value: summary.errored, tone: "text-warn" },
  ];

  return (
    <Panel title="EDGECASE" badge={<OriginBadge live={origin.edgecase === "live"} />}>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(5.5rem,1fr))] gap-2">
        {stats.map((s) => (
          <div key={s.label} className="rounded bg-surface-raised px-2 py-1.5">
            <div className="text-2xs text-fg-muted">{s.label}</div>
            <div className={`font-mono text-base tabular-nums ${s.tone}`}>{s.value}</div>
          </div>
        ))}
      </div>
      <ul className="mt-3 space-y-1 font-mono text-xs">
        {Object.entries(summary.by_class ?? {}).map(([cls, n]) => (
          <li key={cls} className="flex justify-between">
            <span className="text-danger">{cls}</span>
            <span className="tabular-nums">{n}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
