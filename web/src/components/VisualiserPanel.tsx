"use client";
// Placeholder paragraph list. W-04 replaces it with the React Flow CFG and rule catalogue.
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";

export function VisualiserPanel() {
  const { compileResult, origin, setFocus } = useStudio();
  const paragraphs = compileResult.program?.paragraphs ?? [];

  return (
    <Panel title="Visualiser" badge={<OriginBadge live={origin.compile === "live"} />}>
      {paragraphs.length === 0 ? (
        <p className="text-fg-muted">Compile a program to see its paragraphs.</p>
      ) : (
        <ul className="space-y-1 font-mono text-xs">
          {paragraphs.map((p) => (
            <li key={p.name}>
              <button
                type="button"
                onClick={() => setFocus(p.src)}
                className="w-full rounded px-2 py-1 text-left hover:bg-surface-raised"
              >
                {p.name}
                <span className="ml-2 text-fg-muted">
                  {p.blocks.length} {p.blocks.length === 1 ? "block" : "blocks"} · line {p.src.line}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
