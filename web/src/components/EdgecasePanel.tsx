"use client";
// Run summary, mapping lint findings, class filter, discrepancy rows and regression suite actions (W-05).
import { useState } from "react";
import { ExplanationCard } from "@/components/ExplanationCard";
import { Icon } from "@/components/Icon";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import { btn } from "@/components/styles";
import type { Discrepancy, LintFinding } from "@/types/contracts";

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

const SEVERITY_STYLE: Record<LintFinding["severity"], string> = {
  high: "bg-danger/15 text-danger",
  medium: "bg-warn/15 text-warn",
  low: "bg-surface-raised text-fg-muted",
};

/** Static checks on the COBOL ↔ JSON mapping, found before any case runs. */
function LintList({ findings }: { findings: LintFinding[] }) {
  return (
    <section aria-label="Mapping lint" className="mt-3">
      <h3 className="text-2xs text-fg-muted">Mapping lint · {findings.length}</h3>
      <ul className="mt-1 space-y-1">
        {findings.map((f, i) => (
          <li key={`${f.rule}-${f.cobol_path}-${i}`} className="flex items-start gap-2 text-xs">
            <span className={`mt-px shrink-0 rounded px-1.5 text-2xs uppercase ${SEVERITY_STYLE[f.severity]}`}>{f.severity}</span>
            <div className="min-w-0">
              <span className="font-mono text-2xs text-fg-muted">
                {f.rule} · {f.cobol_path}
                {f.json_path ? ` → ${f.json_path}` : ""}
              </span>
              <p>{f.message}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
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
  const {
    edgecaseRun,
    explanation,
    explain,
    explaining,
    origin,
    busy,
    sample,
    edited,
    suite,
    suiteCheck,
    saveRegression,
    rerunSuite,
    runCustomCase,
    selected,
    drillDown,
  } = useStudio();
  const { summary } = edgecaseRun;
  const currentSampleId = sample?.id ?? null;
  const [hiddenState, setHiddenState] = useState<{ sampleId: string | null; set: ReadonlySet<DiscrepancyClass> }>({
    sampleId: currentSampleId,
    set: new Set(),
  });
  const [showCustom, setShowCustom] = useState(false);
  const [customState, setCustomState] = useState<{ sampleId: string | null; values: Record<string, string> }>({
    sampleId: currentSampleId,
    values: {},
  });
  const hidden: ReadonlySet<DiscrepancyClass> =
    hiddenState.sampleId === currentSampleId ? hiddenState.set : new Set();
  const customInputs = customState.sampleId === currentSampleId ? customState.values : {};
  const inputFields = sample?.edgecase?.mapping.fields.filter((f) => f.direction === "in") ?? [];
  const allDiscrepancies = edgecaseRun.results.flatMap((r) => r.discrepancies ?? []);
  const discrepancies = allDiscrepancies.filter((d) => !hidden.has(d.class));
  const failingSaved = new Set(suiteCheck?.failing);
  const open = allDiscrepancies.find((d) => d.id === selected);
  const openCase = open && edgecaseRun.cases.find((c) => c.id === open.case_id);
  const toggleClass = (cls: DiscrepancyClass) =>
    setHiddenState((prev) => {
      const next = new Set(prev.sampleId === currentSampleId ? prev.set : undefined);
      if (!next.delete(cls)) next.add(cls);
      return { sampleId: currentSampleId, set: next };
    });
  const explained = explanation && discrepancies.some((d) => d.id === explanation.target_id) ? explanation : null;
  const stats = [
    { label: "Cases", value: summary.total, tone: "text-fg-strong" },
    { label: "Matched", value: summary.matched, tone: "text-ok" },
    { label: "Mismatched", value: summary.mismatched, tone: "text-danger" },
    { label: "Errors", value: summary.errored, tone: "text-warn" },
  ];

  return (
    <Panel title="EDGECASE" hint="Does the Python rewrite match the COBOL?" badge={<OriginBadge live={origin.edgecase === "live"} />}>
      {edited && sample?.edgecase && (
        <p role="note" className="mb-2 rounded border border-warn/40 bg-warn/10 px-2 py-1.5 text-xs text-warn">
          You edited the COBOL. EDGECASE still tests the original {sample.source.main}, so these results don&apos;t cover your
          changes. Use Run to try them.
        </p>
      )}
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

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={saveRegression}
          disabled={!sample?.edgecase || origin.edgecase !== "live" || busy !== null}
          title={origin.edgecase === "live" ? "Save every case of this run with its COBOL outputs" : "Run EDGECASE first"}
          className={btn.small}
        >
          <Icon name="download" className="size-3" />
          Save as Regression
        </button>
        <button
          type="button"
          onClick={rerunSuite}
          disabled={!suite || busy !== null}
          title={suite ? `Re-run the ${suite.cases.length} cases of ${suite.name}` : "Save a regression suite first"}
          className={btn.small}
        >
          <Icon name="refresh" className="size-3" />
          Re-run Suite
        </button>
        {inputFields.length > 0 && (
          <button
            type="button"
            onClick={() => setShowCustom((v) => !v)}
            disabled={busy !== null}
            aria-expanded={showCustom}
            className={btn.small}
          >
            <Icon name="flask" className="size-3" />
            Custom Case
          </button>
        )}
        {suiteCheck && (
          <span
            role="status"
            className={`text-xs tabular-nums ${suiteCheck.failing.length || suiteCheck.missing.length ? "text-warn" : "text-ok"}`}
          >
            {suiteCheck.matched} of {suiteCheck.total} saved cases match
            {suiteCheck.missing.length > 0 && ` · ${suiteCheck.missing.length} not generated`}
          </span>
        )}
      </div>

      {showCustom && inputFields.length > 0 && (
        <form
          className="mt-3 rounded border border-line bg-surface-raised/40 p-2 text-xs"
          onSubmit={(e) => {
            e.preventDefault();
            const payload = Object.fromEntries(inputFields.map((f) => [f.json_path, customInputs[f.json_path] ?? ""]));
            void runCustomCase(payload);
          }}
        >
          <div className="mb-1.5 text-2xs text-fg-muted">Test one manual input against COBOL and the Python rewrite</div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(8rem,1fr))] gap-2">
            {inputFields.map((f) => (
              <label key={f.json_path} className="block text-2xs text-fg-muted">
                <span className="font-mono">{f.json_path}</span>
                <input
                  type="text"
                  value={customInputs[f.json_path] ?? ""}
                  onChange={(e) =>
                    setCustomState((prev) => ({
                      sampleId: currentSampleId,
                      values: { ...(prev.sampleId === currentSampleId ? prev.values : {}), [f.json_path]: e.target.value },
                    }))
                  }
                  placeholder={f.json_type}
                  className="mt-0.5 w-full rounded border border-line bg-canvas px-1.5 py-1 font-mono text-xs text-fg outline-none focus:border-accent"
                />
              </label>
            ))}
          </div>
          <div className="mt-2 flex gap-2">
            <button type="submit" disabled={busy !== null} className={btn.small}>
              <Icon name="play" className="size-3" />
              Run custom case
            </button>
            <button type="button" onClick={() => setShowCustom(false)} className="px-1 text-2xs text-fg-muted hover:text-fg">
              Close
            </button>
          </div>
        </form>
      )}

      {(edgecaseRun.lint ?? []).length > 0 && <LintList findings={edgecaseRun.lint ?? []} />}

      <div role="group" aria-label="Filter discrepancies by class" className="mt-3 flex flex-wrap gap-1.5">
        {Object.entries(summary.by_class ?? {}).map(([cls, n]) => {
          const c = cls as DiscrepancyClass;
          const shown = !hidden.has(c);
          return (
            <button
              key={c}
              type="button"
              onClick={() => toggleClass(c)}
              aria-pressed={shown}
              title={shown ? `Hide ${c} rows` : `Show ${c} rows`}
              className={`rounded outline-none focus-visible:ring-2 focus-visible:ring-accent/60 ${shown ? "" : "opacity-35"}`}
            >
              <ClassChip cls={c} count={n} />
            </button>
          );
        })}
        {hidden.size > 0 && (
          <button
            type="button"
            onClick={() => setHiddenState({ sampleId: currentSampleId, set: new Set() })}
            className="px-1 text-2xs text-accent hover:underline"
          >
            Show all
          </button>
        )}
      </div>

      {allDiscrepancies.length > 0 && discrepancies.length === 0 && (
        <p className="mt-3 text-xs text-fg-muted">Every class is hidden.</p>
      )}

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
              <tr
                key={d.id}
                onClick={() => drillDown(d)}
                aria-selected={d.id === selected}
                className={`cursor-pointer border-t border-line ${d.id === selected ? "bg-surface-raised" : "hover:bg-surface-raised/60"}`}
                title={d.detail}
              >
                <td className="py-1">
                  <ClassChip cls={d.class} />
                  {failingSaved.has(d.case_id) && (
                    <span className="ml-1 font-sans text-2xs text-warn" title="This case is in the saved regression suite">
                      regression
                    </span>
                  )}
                </td>
                <td className="py-1">
                  <button type="button" onClick={(e) => (e.stopPropagation(), drillDown(d))} className="hover:underline">
                    {d.field}
                  </button>
                </td>
                <td className="py-1 text-right text-ok">{d.expected ?? "—"}</td>
                <td className="py-1 text-right text-danger">{d.actual ?? "—"}</td>
                <td className="py-1 pl-2 text-right">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void explain(d);
                    }}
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

      {open && (
        <section aria-label={`Case ${open.case_id}`} className="mt-3 rounded border border-line p-2 text-xs">
          <header className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-fg-strong">{open.case_id}</span>
            {openCase && <span className="font-mono text-2xs text-fg-muted">{openCase.origin} · {openCase.rule}</span>}
            <ClassChip cls={open.class} />
          </header>
          {openCase?.description && <p className="mt-1">{openCase.description}</p>}
          {open.detail && <p className="mt-1 text-fg-muted">{open.detail}</p>}
          {openCase && (
            <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5 font-mono tabular-nums">
              {Object.entries(openCase.inputs).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-fg-muted">{k}</dt>
                  <dd>{v ?? "(omitted)"}</dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      )}

      {explained && (
        <div className="mt-3">
          <ExplanationCard explanation={explained} />
        </div>
      )}
    </Panel>
  );
}
