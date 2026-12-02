"use client";
// Placeholder source view. W-02 swaps in Monaco + diagnostics, keeping the useStudio() wiring.
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";

export function EditorPanel() {
  const { sample, focus, trace, step, compileResult, origin } = useStudio();
  const main = sample?.source.main;
  const source = sample && main ? sample.source.files[main] ?? "" : "";
  const highlight = focus ?? trace.events?.[step]?.src ?? null;
  const diagnostics = compileResult.diagnostics ?? [];

  return (
    <Panel title={main ?? "Editor"} badge={<OriginBadge live={origin.compile === "live"} />}>
      {sample ? (
        <pre className="font-mono text-xs leading-5">
          {source.split("\n").map((text, i) => (
            <div key={i} className={`flex ${highlight?.file === main && highlight?.line === i + 1 ? "bg-accent/20" : ""}`}>
              <span className="w-8 shrink-0 select-none pr-3 text-right text-fg-muted tabular-nums">{i + 1}</span>
              <span className="whitespace-pre">{text}</span>
            </div>
          ))}
        </pre>
      ) : (
        <p className="text-fg-muted">Add a program under samples/ to load it here.</p>
      )}
      <p className="mt-3 text-xs text-fg-muted">
        {diagnostics.length === 0 ? "No diagnostics" : `${diagnostics.length} diagnostics`}
      </p>
    </Panel>
  );
}
