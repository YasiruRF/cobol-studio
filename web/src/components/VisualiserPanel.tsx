"use client";
// Visualiser (W-04). "Flow" and "Data" are deterministic facts from the IR (paragraph call map and
// focused per-paragraph basic-block flowchart laid out top-down with dagre). "Rules" is Gemini's
// interpretation, kept on its own tab in the AI colour for a person to review.
import "@xyflow/react/style.css";
import { Background, Controls, MarkerType, MiniMap, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo, useState } from "react";
import { OriginBadge, Panel } from "@/components/Panel";
import { RuleCatalogue } from "@/components/RuleCatalogue";
import { useStudio } from "@/components/StudioProvider";
import { buildCfg, dataFlow, executedPath, fieldLine, layoutGraph, paragraphCfg, type CfgBlock, type CfgEdge } from "@/lib/cfg";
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
  ok: "#22c55e",
  warn: "#f59e0b",
  current: "#3a3222",
};

const EDGE_LABEL: Partial<Record<CfgEdge["kind"], string>> = {
  true: "true",
  false: "false",
  perform: "PERFORM",
  fallthrough: "next",
};

const PARA_W = 196;
const PARA_H = 56;
const BLOCK_W = 236;
const BLOCK_H_BASE = 32;
const BLOCK_LINE_H = 16;

function blockHeight(b: CfgBlock): number {
  return BLOCK_H_BASE + Math.max(b.lines.length, 1) * BLOCK_LINE_H;
}

function edgeColor(e: CfgEdge, ran: boolean): string {
  if (ran) return C.accent;
  if (e.kind === "true") return C.ok;
  if (e.kind === "false") return C.warn;
  return C.muted;
}

function FlowGraph({ program }: { program: Program }) {
  const { trace, step, setFocus } = useStudio();
  const [level, setLevel] = useState<"paragraph" | "block">("paragraph");
  const [selectedPara, setSelectedPara] = useState<string | null>(null);
  const [followStep, setFollowStep] = useState(true);
  const [showFallthrough, setShowFallthrough] = useState(false);

  const blockCfg = useMemo(() => buildCfg(program), [program]);
  const blockPath = useMemo(() => executedPath(trace), [trace]);
  const paras = useMemo(() => paragraphCfg(blockCfg), [blockCfg]);

  const paraNames = useMemo(() => paras.blocks.map((b) => b.para), [paras.blocks]);
  const currentBlock = trace.events?.[step]?.block;
  const currentPara = currentBlock ? paras.paraOf.get(currentBlock) : undefined;
  const activePara =
    (followStep && currentPara && paraNames.includes(currentPara) ? currentPara : null) ??
    (selectedPara && paraNames.includes(selectedPara) ? selectedPara : null) ??
    paraNames[0] ??
    "";

  const { nodes, edges, currentNodeId, executedNodeIds } = useMemo(() => {
    if (level === "paragraph") {
      const executed = new Set([...blockPath.blocks].map((id) => paras.paraOf.get(id) ?? id));
      const executedMoves = new Set(
        [...blockPath.moves].map((m) =>
          m
            .split("->")
            .map((id) => paras.paraOf.get(id) ?? id)
            .join("->"),
        ),
      );
      // Avoid noisy duplicate edges: hide fallthrough unless toggled on, and never draw fallthrough
      // when a PERFORM edge already connects the same pair.
      const performPairs = new Set(paras.edges.filter((e) => e.kind === "perform").map((e) => `${e.source}->${e.target}`));
      const visibleEdges = paras.edges.filter((e) => {
        if (e.kind !== "fallthrough") return true;
        if (performPairs.has(`${e.source}->${e.target}`)) return false;
        return showFallthrough || executedMoves.has(`${e.source}->${e.target}`);
      });

      const positions = layoutGraph(
        paras.blocks.map((b) => ({ id: b.id, width: PARA_W, height: PARA_H })),
        visibleEdges.map((e) => ({ source: e.source, target: e.target })),
        { rankdir: "TB", nodesep: 48, ranksep: 64 },
      );

      const flowNodes: Node[] = paras.blocks.map((b) => {
        const ran = executed.has(b.id);
        const now = b.id === currentPara;
        const pos = positions.get(b.id) ?? { x: 0, y: 0 };
        return {
          id: b.id,
          position: pos,
          sourcePosition: Position.Bottom,
          targetPosition: Position.Top,
          data: {
            label: (
              <div className="text-left font-mono">
                <div className="truncate text-xs font-semibold text-fg-strong">{b.para}</div>
                <div className="mt-0.5 text-2xs text-fg-muted">{b.lines.join(" · ")}</div>
              </div>
            ),
            line: b.line,
            para: b.para,
          },
          style: {
            width: PARA_W,
            height: PARA_H,
            padding: "8px 10px",
            borderRadius: 8,
            color: C.fg,
            background: now ? C.current : C.raised,
            border: `1.5px solid ${now ? C.warn : ran ? C.accent : C.line}`,
            opacity: ran || now ? 1 : 0.72,
            boxShadow: now ? "0 0 0 2px rgba(245,158,11,0.22)" : undefined,
          },
        };
      });

      const flowEdges: Edge[] = visibleEdges.map((e) => {
        const ran = executedMoves.has(`${e.source}->${e.target}`);
        const stroke = edgeColor(e, ran);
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
            strokeWidth: ran ? 2 : 1.3,
            strokeDasharray: e.kind === "fallthrough" ? "4 4" : undefined,
          },
          labelStyle: { fill: ran ? C.fg : C.muted, fontSize: 10, fontFamily: "var(--font-code-mono), monospace" },
          labelBgStyle: { fill: C.surface, fillOpacity: 0.92 },
          labelBgPadding: [4, 2] as [number, number],
          labelBgBorderRadius: 3,
        };
      });

      return { nodes: flowNodes, edges: flowEdges, currentNodeId: currentPara, executedNodeIds: executed };
    }

    // Focused Basic-blocks view: one paragraph at a time as a clean top-down flowchart.
    const paraBlocks = blockCfg.blocks.filter((b) => b.para === activePara);
    const blockIds = new Set(paraBlocks.map((b) => b.id));
    const internalEdges = blockCfg.edges.filter((e) => blockIds.has(e.source) && blockIds.has(e.target));

    const positions = layoutGraph(
      paraBlocks.map((b) => ({ id: b.id, width: BLOCK_W, height: blockHeight(b) })),
      internalEdges.map((e) => ({ source: e.source, target: e.target })),
      { rankdir: "TB", nodesep: 48, ranksep: 52 },
    );

    const flowNodes: Node[] = paraBlocks.map((b) => {
      const h = blockHeight(b);
      const ran = blockPath.blocks.has(b.id);
      const now = b.id === currentBlock;
      const pos = positions.get(b.id) ?? { x: 0, y: 0 };
      return {
        id: b.id,
        position: pos,
        sourcePosition: Position.Bottom,
        targetPosition: Position.Top,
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
          height: h,
          padding: "6px 8px",
          borderRadius: 6,
          color: C.fg,
          background: now ? C.current : C.raised,
          border: `1.5px solid ${now ? C.warn : ran ? C.accent : C.line}`,
          opacity: ran || now ? 1 : 0.72,
          boxShadow: now ? "0 0 0 2px rgba(245,158,11,0.22)" : undefined,
        },
      };
    });

    const flowEdges: Edge[] = internalEdges.map((e) => {
      const ran = blockPath.moves.has(`${e.source}->${e.target}`);
      const stroke = edgeColor(e, ran);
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
          strokeWidth: ran ? 2 : 1.35,
          strokeDasharray: e.kind === "perform" ? "5 4" : undefined,
        },
        labelStyle: { fill: ran ? C.fg : stroke, fontSize: 10, fontFamily: "var(--font-code-mono), monospace" },
        labelBgStyle: { fill: C.surface, fillOpacity: 0.92 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 3,
      };
    });

    return { nodes: flowNodes, edges: flowEdges, currentNodeId: currentBlock, executedNodeIds: blockPath.blocks };
  }, [activePara, blockCfg.blocks, blockCfg.edges, blockPath.blocks, blockPath.moves, currentBlock, currentPara, level, paras.blocks, paras.edges, paras.paraOf, showFallthrough]);

  const flowKey = level === "paragraph" ? `para-${showFallthrough}` : `block-${activePara}`;

  return (
    <div className="flex h-full min-h-56 flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-1.5 text-2xs">
        <div role="group" aria-label="Graph level" className="flex gap-0.5 rounded border border-line bg-surface p-0.5">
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

        {level === "paragraph" ? (
          <button
            type="button"
            aria-pressed={showFallthrough}
            onClick={() => setShowFallthrough((v) => !v)}
            className={`rounded border px-2 py-0.5 ${showFallthrough ? "border-accent/50 bg-accent/15 text-fg-strong" : "border-line text-fg-muted hover:text-fg"}`}
            title="Show implicit COBOL source-order fallthrough edges"
          >
            Fallthrough
          </button>
        ) : (
          <>
            <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
              {paraNames.map((p) => (
                <button
                  key={p}
                  type="button"
                  aria-pressed={activePara === p}
                  onClick={() => {
                    setFollowStep(false);
                    setSelectedPara(p);
                  }}
                  className={`shrink-0 rounded px-2 py-0.5 font-mono ${
                    activePara === p
                      ? "bg-surface-raised text-fg-strong"
                      : p === currentPara
                        ? "text-warn hover:text-fg-strong"
                        : "text-fg-muted hover:text-fg"
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>
            <button
              type="button"
              aria-pressed={followStep}
              onClick={() => setFollowStep((v) => !v)}
              className={`shrink-0 rounded border px-2 py-0.5 ${followStep ? "border-warn/50 bg-warn/15 text-warn" : "border-line text-fg-muted hover:text-fg"}`}
              title="Automatically follow the paragraph executing in the Simulator"
            >
              Follow step
            </button>
          </>
        )}
      </div>

      <div className="relative min-h-0 flex-1 rounded border border-line">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          key={flowKey}
          fitView
          fitViewOptions={{ padding: 0.2 }}
          nodesDraggable={false}
          nodesConnectable={false}
          onNodeClick={(_, n) => {
            const line = n.data?.line as number | null | undefined;
            if (line) setFocus({ file: program.source_files[0] ?? "", line, col: 1 });
          }}
          onNodeDoubleClick={(_, n) => {
            const para = n.data?.para as string | undefined;
            if (level === "paragraph" && para) {
              setFollowStep(false);
              setSelectedPara(para);
              setLevel("block");
            }
          }}
          style={{ background: "transparent" }}
        >
          <Background color={C.line} gap={18} />
          <Controls showInteractive={false} className="!border-line !bg-surface [&>button]:!border-line [&>button]:!bg-surface [&>button]:!text-fg hover:[&>button]:!bg-surface-raised" />
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => (n.id === currentNodeId ? C.warn : executedNodeIds.has(n.id) ? C.accent : C.line)}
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
        {level === "paragraph" ? (
          <span className="ml-auto hidden sm:inline">Double-click a paragraph to inspect its blocks</span>
        ) : (
          <span className="ml-auto hidden sm:inline">
            <span className="text-ok">true</span> / <span className="text-warn">false</span> branch · Click node to jump to line
          </span>
        )}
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
