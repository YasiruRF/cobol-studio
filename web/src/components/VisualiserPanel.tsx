"use client";
// Visualiser (W-04). "Flow" and "Data" are deterministic facts from the IR (basic-block CFG with the
// trace's executed path and current block; which paragraphs read and write each field). "Rules" is
// Gemini's interpretation, kept on its own tab in the AI colour for a person to review.
import "@xyflow/react/style.css";
import { Background, MarkerType, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo, useState } from "react";
import { OriginBadge, Panel } from "@/components/Panel";
import { RuleCatalogue } from "@/components/RuleCatalogue";
import { useStudio } from "@/components/StudioProvider";
import { buildCfg, dataFlow, executedPath, paragraphCfg, type CfgEdge } from "@/lib/cfg";
import type { Program } from "@/types/contracts";

const TABS = ["Flow", "Data", "Rules"] as const;
type Tab = (typeof TABS)[number];

// React Flow draws nodes and edges with inline styles, which can't use Tailwind classes, and Tailwind only
// emits the theme variables that some class uses. So the graph keeps its own copy of the globals.css colours.
const C = {
  fg: "#d4d4d4",
  muted: "#8a8a8a",
  line: "#3c3c3c",
  surface: "#252526",
  raised: "#2d2d30",
  accent: "#3b82f6",
  warn: "#f59e0b",
  current: "#3a3222",
};

const EDGE_LABEL: Partial<Record<CfgEdge["kind"], string>> = { true: "true", false: "false", perform: "PERFORM" };

function FlowGraph({ program }: { program: Program }) {
  const { trace, step, setFocus } = useStudio();
  const [level, setLevel] = useState<"block" | "paragraph">("block");
  const blockCfg = useMemo(() => buildCfg(program), [program]);
  const blockPath = useMemo(() => executedPath(trace), [trace]);
  // Paragraph view: the same graph and trace path, with every block id replaced by its paragraph.
  const paras = useMemo(() => paragraphCfg(blockCfg), [blockCfg]);
  const up = (id: string) => (level === "paragraph" ? (paras.paraOf.get(id) ?? id) : id);
  const cfg = level === "paragraph" ? paras : blockCfg;
  const path = {
    blocks: new Set([...blockPath.blocks].map(up)),
    moves: new Set([...blockPath.moves].map((m) => m.split("->").map(up).join("->"))),
  };
  const currentBlock = trace.events?.[step]?.block;
  const current = currentBlock ? up(currentBlock) : undefined;

  const nodes: Node[] = cfg.blocks.map((b) => {
    const ran = path.blocks.has(b.id);
    const now = b.id === current;
    return {
      id: b.id,
      // Odd rows shift right so an edge that skips a block (b0 → b2) doesn't run through it.
      position: { x: b.col * 340 + (b.row % 2) * 110, y: b.row * 100 },
      data: {
        label: (
          <div className="text-left font-mono">
            <div className="text-2xs text-fg-muted">{b.id}</div>
            <div className="text-xs">{b.ops.join(" · ")}</div>
          </div>
        ),
        line: b.line,
      },
      style: {
        width: 190,
        padding: "6px 8px",
        borderRadius: 6,
        color: C.fg,
        background: now ? C.current : C.raised,
        border: `1px solid ${now ? C.warn : ran ? C.accent : C.line}`,
        opacity: ran || now ? 1 : 0.6,
      },
    };
  });

  const edges: Edge[] = cfg.edges.map((e) => {
    const ran = path.moves.has(`${e.source}->${e.target}`);
    const stroke = ran ? C.accent : C.muted;
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      label: EDGE_LABEL[e.kind],
      animated: ran,
      markerEnd: { type: MarkerType.ArrowClosed, color: stroke },
      style: { stroke, strokeDasharray: e.kind === "perform" || e.kind === "fallthrough" ? "4 3" : undefined },
      labelStyle: { fill: C.muted, fontSize: 10 },
      labelBgStyle: { fill: C.surface },
    };
  });

  return (
    <div className="relative h-full min-h-56 rounded border border-line">
      <div role="group" aria-label="Graph level" className="absolute left-2 top-2 z-10 flex gap-1 text-2xs">
        {(["paragraph", "block"] as const).map((l) => (
          <button
            key={l}
            type="button"
            aria-pressed={level === l}
            onClick={() => setLevel(l)}
            className={`rounded px-1.5 py-0.5 ${level === l ? "bg-surface-raised text-fg-strong" : "text-fg-muted hover:text-fg"}`}
          >
            {l === "paragraph" ? "Paragraphs" : "Basic blocks"}
          </button>
        ))}
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        key={level}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        onNodeClick={(_, n) => {
          const line = n.data.line as number | null;
          if (line) setFocus({ file: program.source_files[0] ?? "", line, col: 1 });
        }}
        style={{ background: "transparent" }}
      >
        <Background color={C.line} gap={16} />
      </ReactFlow>
    </div>
  );
}

function DataFlow({ program }: { program: Program }) {
  const flow = useMemo(() => dataFlow(program), [program]);
  if (flow.length === 0) return <p className="text-xs text-fg-muted">No field is read or written by a paragraph.</p>;
  return (
    <table className="w-full text-xs">
      <thead className="text-left text-2xs text-fg-muted">
        <tr>
          <th className="pb-1 font-normal">Field</th>
          <th className="pb-1 font-normal">Written in</th>
          <th className="pb-1 font-normal">Read in</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {flow.map((f) => (
          <tr key={f.id} className="border-t border-line">
            <td className="py-1">{f.name}</td>
            <td className="py-1 text-warn">{f.writes.join(", ") || "—"}</td>
            <td className="py-1 text-fg-muted">{f.reads.join(", ") || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function VisualiserPanel() {
  const { compileResult, origin, sample } = useStudio();
  const [tab, setTab] = useState<Tab>("Flow");
  const program = compileResult.program;

  return (
    <Panel title="Visualiser" hint="Map of the program's paths" badge={<OriginBadge live={origin.compile === "live"} />}>
      <div className="flex h-full flex-col">
        <div role="tablist" aria-label="Visualiser views" className="mb-2 flex gap-1 text-xs">
          {TABS.map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`rounded px-2 py-0.5 ${tab === t ? (t === "Rules" ? "bg-ai/15 text-ai" : "bg-surface-raised text-fg-strong") : "text-fg-muted hover:text-fg"}`}
            >
              {t}
            </button>
          ))}
        </div>
        <div role="tabpanel" className="min-h-0 flex-1">
          {tab === "Rules" ? (
            <RuleCatalogue key={sample?.id} />
          ) : !program ? (
            <p className="text-xs text-fg-muted">Compile a program to see its control flow and data flow.</p>
          ) : tab === "Flow" ? (
            <FlowGraph program={program} />
          ) : (
            <DataFlow program={program} />
          )}
        </div>
      </div>
    </Panel>
  );
}
