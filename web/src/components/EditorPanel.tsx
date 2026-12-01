"use client";
// Placeholder source view (W-02 swaps the text for Monaco and keeps this behaviour):
// gutter arrow on the line the Simulator is at, wavy underlines + gutter marks on diagnostic lines.
import { Icon } from "@/components/Icon";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import type { Diagnostic } from "@/types/contracts";

const SEVERITY_RANK: Record<Diagnostic["severity"], number> = { error: 3, warning: 2, info: 1 };
const UNDERLINE: Record<Diagnostic["severity"], string> = {
  error: "decoration-danger",
  warning: "decoration-warn",
  info: "decoration-accent",
};
const MARK: Record<Diagnostic["severity"], string> = { error: "bg-danger", warning: "bg-warn", info: "bg-accent" };

export function EditorPanel() {
  const { sample, focus, setFocus, trace, step, compileResult, origin } = useStudio();
  const main = sample?.source.main;
  const source = sample && main ? sample.source.files[main] ?? "" : "";
  const current = trace.events?.[step]?.src;
  const runLine = current && current.file === main ? current.line : null;
  const focusLine = focus && focus.file === main ? focus.line : null;
  const diagnostics = compileResult.diagnostics ?? [];

  // Worst diagnostic per line in this file.
  const byLine = new Map<number, Diagnostic>();
  for (const d of diagnostics) {
    if (!d.src || d.src.file !== main) continue;
    const prev = byLine.get(d.src.line);
    if (!prev || SEVERITY_RANK[d.severity] > SEVERITY_RANK[prev.severity]) byLine.set(d.src.line, d);
  }

  return (
    <Panel title={main ?? "Editor"} badge={<OriginBadge live={origin.compile === "live"} />}>
      {sample ? (
        <pre className="font-mono text-xs leading-5">
          {source.split("\n").map((text, i) => {
            const line = i + 1;
            const diag = byLine.get(line);
            const isRun = runLine === line;
            return (
              <div
                key={i}
                className={`flex ${isRun ? "bg-warn/10" : focusLine === line ? "bg-accent/20" : ""}`}
                title={diag ? `${diag.code}: ${diag.message}` : undefined}
              >
                <span className="flex w-4 shrink-0 items-center justify-center" aria-hidden>
                  {isRun ? (
                    <Icon name="arrowRight" className="size-3 text-warn" />
                  ) : diag ? (
                    <span className={`size-1.5 rounded-full ${MARK[diag.severity]}`} />
                  ) : null}
                </span>
                <span className="w-8 shrink-0 select-none pr-3 text-right text-fg-muted tabular-nums">{line}</span>
                <span
                  className={`whitespace-pre ${diag ? `underline decoration-wavy underline-offset-4 ${UNDERLINE[diag.severity]}` : ""}`}
                >
                  {text}
                </span>
              </div>
            );
          })}
        </pre>
      ) : (
        <p className="text-fg-muted">Add a program under samples/ to load it here.</p>
      )}

      <div className="mt-3 border-t border-line pt-2">
        {diagnostics.length === 0 ? (
          <p className="text-xs text-fg-muted">No diagnostics</p>
        ) : (
          <ul className="space-y-0.5 text-xs">
            {diagnostics.map((d, i) => (
              <li key={`${d.code}-${i}`}>
                <button
                  type="button"
                  onClick={() => d.src && setFocus(d.src)}
                  className="flex w-full items-start gap-2 rounded px-1 py-0.5 text-left hover:bg-surface-raised"
                >
                  <span className={`mt-1.5 size-1.5 shrink-0 rounded-full ${MARK[d.severity]}`} aria-hidden />
                  <span className="font-mono text-fg-muted">{d.code}</span>
                  <span className="flex-1">{d.message}</span>
                  {d.src && <span className="font-mono text-fg-muted tabular-nums">{d.src.line}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}
