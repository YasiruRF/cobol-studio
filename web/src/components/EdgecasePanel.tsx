"use client";
// Run summary, discrepancy-class chips and discrepancy rows. W-05 adds lint findings, filtering and regression actions.
import { ExplanationCard } from "@/components/ExplanationCard";
import { Icon } from "@/components/Icon";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import type { Discrepancy } from "@/types/contracts";

type DiscrepancyClass = Discrepancy["class"];

/** One fixed colour per class, so a class reads the same everywhere (chips, rows, later the filter). */
export const CLASS_STYLE: Record<DiscrepancyClass, string> = {
  ROUNDING: "bg-amber-400/15 text-amber-300",
  TRUNCATION: "bg-orange-400/15 text-orange-300",
  OVERFLOW: "bg-red-400/15 text-red-300",
  SIGN: "bg-pink-400/15 text-pink-300",
  PRECISION: "bg-sky-400/15 text-sky-300",
  FORMAT: "bg-zinc-400/15 text-zinc-300",
  CRASH: "bg-red-500/25 text-red-200",
};

export function ClassChip({ cls, count }: { cls: DiscrepancyClass; count?: number }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 font-mono text-2xs ${CLASS_STYLE[cls]}`}>
      {cls}
      {count !== undefined && <span className="tabular-nums opacity-80">{count}</span>}
    </span>
  );
}

function ResultBar({ matched, mismatched, errored, total, running }: Record<"matched" | "mismatched" | "errored" | "total", number> & { running: boolean }) {
  if (running) {
    return (
      <div role="progressbar" aria-label="EDGECASE run in progress" className="h-1.5 overflow-hidden rounded-full bg-surface-raised">
        <div className="h-full w-1/3 animate-pulse rounded-full bg-accent" />
      </div>
    );
  }
  const pct = (n: number) => `${total ? (n / total) * 100 : 0}%`;
  return (
    <div
      className="flex h-1.5 overflow-hidden rounded-full bg-surface-raised"
      aria-label={`${matched} matched, ${mismatched} mismatched, ${errored} errors out of ${total}`}
    >
      <div className="bg-ok" style={{ width: pct(matched) }} />
      <div className="bg-danger" style={{ width: pct(mismatched) }} />
      <div className="bg-warn" style={{ width: pct(errored) }} />
    </div>
  );
}

export function EdgecasePanel() {
  const { edgecaseRun, explanation, explain, explaining, origin, busy } = useStudio();
  const { summary } = edgecaseRun;
  const discrepancies = edgecaseRun.results.flatMap((r) => r.discrepancies ?? []);
  const explained = explanation && discrepancies.some((d) => d.id === explanation.target_id) ? explanation : null;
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

      <div className="mt-3">
        <ResultBar {...summary} running={busy === "edgecase"} />
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {Object.entries(summary.by_class ?? {}).map(([cls, n]) => (
          <ClassChip key={cls} cls={cls as DiscrepancyClass} count={n} />
        ))}
      </div>

      {discrepancies.length > 0 && (
        <table className="mt-3 w-full text-xs">
          <thead className="text-left text-2xs text-fg-muted">
            <tr>
              <th className="pb-1 font-normal">Class</th>
              <th className="pb-1 font-normal">Field</th>
              <th className="pb-1 text-right font-normal" title="Reference">{edgecaseRun.reference.name}</th>
              <th className="pb-1 text-right font-normal" title="Candidate">{edgecaseRun.candidate.name}</th>
              <th className="pb-1">
                <span className="sr-only">Explain</span>
              </th>
            </tr>
          </thead>
          <tbody className="font-mono tabular-nums">
            {discrepancies.map((d) => (
              <tr key={d.id} className="border-t border-line" title={d.detail}>
                <td className="py-1">
                  <ClassChip cls={d.class} />
                </td>
                <td className="py-1">{d.field}</td>
                <td className="py-1 text-right text-ok">{d.expected ?? "—"}</td>
                <td className="py-1 text-right text-danger">{d.actual ?? "—"}</td>
                <td className="py-1 pl-2 text-right">
                  <button
                    type="button"
                    onClick={() => explain(d)}
                    disabled={explaining !== null}
                    aria-busy={explaining === d.id}
                    title="Ask Gemini why this case differs"
                    className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-sans text-2xs text-ai hover:bg-ai-surface disabled:opacity-50"
                  >
                    <Icon name="sparkle" className={`size-3 ${explaining === d.id ? "animate-pulse" : ""}`} />
                    {explaining === d.id ? "Explaining…" : "Explain"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {explained && (
        <div className="mt-3">
          <ExplanationCard explanation={explained} />
        </div>
      )}
    </Panel>
  );
}
