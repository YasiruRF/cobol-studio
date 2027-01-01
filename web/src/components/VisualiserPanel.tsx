"use client";
// Visualiser (W-04). "Flow" and "Data" are deterministic facts from the IR (basic-block CFG with the
// trace's executed path and current block; which paragraphs read and write each field). "Rules" is
// Gemini's interpretation, kept on its own tab in the AI colour for a person to review.
import "@xyflow/react/style.css";
import { Background, Controls, MarkerType, MiniMap, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo, useState } from "react";
import { OriginBadge, Panel } from "@/components/Panel";
import { RuleCatalogue } from "@/components/RuleCatalogue";
import { useStudio } from "@/components/StudioProvider";
import { buildCfg, dataFlow, executedPath, fieldLine, paragraphCfg, type CfgBlock, type CfgEdge } from "@/lib/cfg";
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
  groupBg: "rgba(37, 37, 38, 0.55)",
};

const EDGE_LABEL: Partial<Record<CfgEdge["kind"], string>> = { true: "true", false: "false", perform: "PERFORM" };

const BLOCK_W = 210;
const BLOCK_H_BASE = 34;
const BLOCK_LINE_H = 16;
const GROUP_PAD_X = 18;
const GROUP_PAD_TOP = 32;
const GROUP_PAD_BOTTOM = 16;
const BLOCK_GAP_Y = 22;
const COL_GAP = 64;

function blockHeight(b: CfgBlock): number {
  return BLOCK_H_BASE + Math.max(b.lines.length, 1) * BLOCK_LINE_H;
}

function FlowGraph({ program }: { program: Program }) {
  const { trace, step, setFocus } = useStudio();
  const [level, setLevel] = useState<"block" | "paragraph">("paragraph");
  const blockCfg = useMemo(() => buildCfg(program), [program]);
  const blockPath = useMemo(() => executedPath(trace), [trace]);
  const paras = useMemo(() => paragraphCfg(blockCfg), [blockCfg]);
  const up = (id: string) => (level === "paragraph" ? (paras.paraOf.get(id) ?? id) : id);
  const cfg = level === "paragraph" ? paras : blockCfg;
  const path = {
    blocks: new Set([...blockPath.blocks].map(up)),
    moves: new Set([...blockPath.moves].map((m) => m.split("->").map(up).join("->"))),
  };
  const currentBlock = trace.events?.[step]?.block;
  const current = currentBlock ? up(currentBlock) : undefined;

  const nodes: Node[] = useMemo(() => {
    if (level === "paragraph") {
      return cfg.blocks.map((b, i) => {
        const ran = path.blocks.has(b.id);
        const now = b.id === current;
        return {
          id: b.id,
          position: { x: i * (BLOCK_W + COL_GAP), y: (i % 2) * 28 },
          data: {
            label: (
              <div className="text-left font-mono">
                <div className="truncate text-xs font-semibold text-fg-strong">{b.para}</div>
                <div className="mt-0.5 text-2xs text-fg-muted">{b.lines.join(" · ")}</div>
              </div>
            ),
            line: b.line,
          },
          style: {
            width: BLOCK_W,
            padding: "8px 10px",
            borderRadius: 8,
            color: C.fg,
            background: now ? C.current : C.raised,
            border: `1.5px solid ${now ? C.warn : ran ? C.accent : C.line}`,
            opacity: ran || now ? 1 : 0.68,
            boxShadow: now ? `0 0 0 2px rgba(245,158,11,0.22)` : undefined,
          },
        };
      });
    }

    // Basic block view: group blocks inside clean paragraph container nodes (React Flow subflows).
    const byPara = new Map<string, CfgBlock[]>();
    for (const b of blockCfg.blocks) {
      const list = byPara.get(b.para) ?? [];
      list.push(b);
      byPara.set(b.para, list);
    }

    const result: Node[] = [];
    let cursorX = 0;
    for (const [para, blocks] of byPara.entries()) {
      const groupId = `group:${para}`;
      let y = GROUP_PAD_TOP;
      const children: Node[] = [];
      for (const b of blocks) {
        const h = blockHeight(b);
        const ran = path.blocks.has(b.id);
        const now = b.id === current;
        children.push({
          id: b.id,
          parentId: groupId,
          extent: "parent",
          position: { x: GROUP_PAD_X, y },
          data: {
            label: (
              <div className="text-left font-mono">
                <div className="flex items-center justify-between text-2xs text-fg-muted">
                  <span>{b.id.split(".").at(-1) ?? b.id}</span>
                  {b.line && <span>L{b.line}</span>}
                </div>
                <div className="mt-1 space-y-0.5 text-2xs leading-4 text-fg-strong">
                  {b.lines.map((lineText, idx) => (
                    <div key={idx} className="truncate" title={lineText}>
                      {lineText}
                    </div>
                  ))}
                </div>
              </div>
            ),
            line: b.line,
          },
          style: {
            width: BLOCK_W,
            padding: "6px 8px",
            borderRadius: 6,
            color: C.fg,
            background: now ? C.current : C.raised,
            border: `1.5px solid ${now ? C.warn : ran ? C.accent : C.line}`,
            opacity: ran || now ? 1 : 0.65,
          },
        });
        y += h + BLOCK_GAP_Y;
      }
      const groupW = BLOCK_W + GROUP_PAD_X * 2;
      const groupH = y - BLOCK_GAP_Y + GROUP_PAD_BOTTOM;
      result.push({
        id: groupId,
        type: "group",
        position: { x: cursorX, y: 0 },
        data: { label: para },
        style: {
          width: groupW,
          height: groupH,
          borderRadius: 10,
          border: `1px dashed ${C.line}`,
          background: C.groupBg,
          pointerEvents: "none",
        },
      });
      // Header pill inside the paragraph container
      result.push({
        id: `label:${para}`,
        parentId: groupId,
        position: { x: 10, y: 6 },
        draggable: false,
        selectable: false,
        data: { label: <span className="font-mono text-2xs font-semibold text-fg-muted">{para}</span> },
        style: {
          border: "none",
          background: "transparent",
          padding: 0,
          width: "auto",
          pointerEvents: "none",
        },
      });
      result.push(...children);
      cursorX += groupW + COL_GAP;
    }
    return result;
  }, [blockCfg.blocks, cfg.blocks, current, level, path.blocks]);

  const edges: Edge[] = cfg.edges.map((e) => {
    const ran = path.moves.has(`${e.source}->${e.target}`);
    const stroke = ran ? C.accent : C.muted;
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      type: "smoothstep",
      label: EDGE_LABEL[e.kind],
      animated: ran,
      markerEnd: { type: MarkerType.ArrowClosed, color: stroke },
      style: {
        stroke,
        strokeWidth: ran ? 2 : 1.25,
        strokeDasharray: e.kind === "perform" || e.kind === "fallthrough" ? "5 4" : undefined,
      },
      labelStyle: { fill: ran ? C.fg : C.muted, fontSize: 10, fontFamily: "var(--font-code-mono), monospace" },
      labelBgStyle: { fill: C.surface, fillOpacity: 0.9 },
      labelBgPadding: [4, 2] as [number, number],
      labelBgBorderRadius: 3,
    };
  });

  return (
    <div className="flex h-full min-h-56 flex-col gap-1.5">
      <div className="relative min-h-0 flex-1 rounded border border-line">
        <div role="group" aria-label="Graph level" className="absolute left-2 top-2 z-10 flex gap-1 rounded border border-line bg-surface/95 p-0.5 text-2xs">
          {(["paragraph", "block"] as const).map((l) => (
            <button
              key={l}
              type="button"
              aria-pressed={level === l}
              onClick={() => setLevel(l)}
              className={`rounded px-2 py-0.5 ${level === l ? "bg-surface-raised text-fg-strong" : "text-fg-muted hover:text-fg"}`}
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
          fitViewOptions={{ padding: 0.18 }}
          nodesDraggable={false}
          nodesConnectable={false}
          onNodeClick={(_, n) => {
            const line = n.data?.line as number | null | undefined;
            if (line) setFocus({ file: program.source_files[0] ?? "", line, col: 1 });
          }}
          style={{ background: "transparent" }}
        >
          <Background color={C.line} gap={18} />
          <Controls showInteractive={false} className="!border-line !bg-surface [&>button]:!border-line [&>button]:!bg-surface [&>button]:!text-fg hover:[&>button]:!bg-surface-raised" />
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => (n.id === current ? C.warn : path.blocks.has(n.id) ? C.accent : C.line)}
            maskColor="rgba(30, 30, 30, 0.72)"
            className="!border-line !bg-surface"
          />
        </ReactFlow>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-2xs text-fg-muted">
        <span className="inline-flex items-center gap-1">
          <span className="inline-block size-2 rounded-sm border border-warn bg-warn/20" />
          Current step
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block size-2 rounded-sm border border-accent bg-accent/20" />
          Executed path
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block w-4 border-t border-dashed border-fg-muted" />
          PERFORM / fallthrough
        </span>
        <span className="ml-auto hidden sm:inline">Click any node to jump to its line</span>
      </div>
    </div>
  );
}

function DataFlow({ program }: { program: Program }) {
  const { setFocus } = useStudio();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const flow = useMemo(() => dataFlow(program), [program]);
  if (flow.length === 0) return <p className="text-xs text-fg-muted">No field is read or written by a paragraph.</p>;
  const active = flow.find((f) => f.id === selectedId) ?? null;
  return (
    <div className="flex h-full flex-col gap-2">
      {active && (
        <div className="rounded border border-accent/40 bg-accent/10 px-2.5 py-1.5 text-xs">
          <span className="font-mono font-semibold text-fg-strong">{active.name}</span>
          <span className="text-fg-muted"> · written in </span>
          <span className="font-mono text-warn">{active.writes.join(", ") || "none"}</span>
          <span className="text-fg-muted"> · read in </span>
          <span className="font-mono text-fg">{active.reads.join(", ") || "none"}</span>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full text-xs">
          <thead className="text-left text-2xs text-fg-muted">
            <tr>
              <th className="pb-1 font-normal">Field</th>
              <th className="pb-1 font-normal">Written in</th>
              <th className="pb-1 font-normal">Read in</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {flow.map((f) => {
              const isSelected = f.id === selectedId;
              return (
                <tr
                  key={f.id}
                  onClick={() => {
                    setSelectedId(isSelected ? null : f.id);
                    const line = fieldLine(program, f.id);
                    if (line) setFocus({ file: program.source_files[0] ?? "", line, col: 1 });
                  }}
                  className={`cursor-pointer border-t border-line ${isSelected ? "bg-surface-raised" : "hover:bg-surface-raised/60"}`}
                  title="Click to highlight lineage and jump to field definition"
                >
                  <td className="py-1 pl-1 text-fg-strong">{f.name}</td>
                  <td className="py-1 text-warn">{f.writes.join(", ") || "—"}</td>
                  <td className="py-1 text-fg-muted">{f.reads.join(", ") || "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function VisualiserPanel() {
  const { compileResult, origin } = useStudio();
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
            <RuleCatalogue />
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
