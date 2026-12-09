// W-04 graph and data-flow facts derived from the IR (deterministic; no AI involved).
import type { Program, Trace } from "@/types/contracts";

export interface CfgBlock {
  id: string;
  para: string;
  ops: string[];
  /** Column (paragraph) and row (block within it) for layout. */
  col: number;
  row: number;
  line: number | null;
}

export interface CfgEdge {
  id: string;
  source: string;
  target: string;
  kind: "jump" | "true" | "false" | "fallthrough" | "perform";
}

export function buildCfg(program: Program): { blocks: CfgBlock[]; edges: CfgEdge[] } {
  const entry = new Map(program.paragraphs.map((p) => [p.name, p.entry_block]));
  const blocks: CfgBlock[] = [];
  const edges: CfgEdge[] = [];
  const edge = (source: string, target: string | undefined, kind: CfgEdge["kind"]) => {
    if (target) edges.push({ id: `${source}->${target}:${kind}`, source, target, kind });
  };
  program.paragraphs.forEach((p, col) => {
    p.blocks.forEach((b, row) => {
      const t = b.terminator;
      const instrs = b.instrs ?? [];
      const line = instrs[0]?.src.line ?? ("src" in t ? (t.src?.line ?? null) : null) ?? (row === 0 ? p.src.line : null);
      blocks.push({ id: b.id, para: p.name, ops: [...instrs.map((i) => String(i.op)), String(t.op)], col, row, line });
      for (const i of instrs) if (i.op === "PERFORM_CALL") edge(b.id, entry.get(i.para), "perform");
      if (t.op === "JUMP") edge(b.id, t.target, "jump");
      if (t.op === "BRANCH") {
        edge(b.id, t.if_true, "true");
        edge(b.id, t.if_false, "false");
      }
      if (t.op === "PARA_END" && t.next_para) edge(b.id, entry.get(t.next_para), "fallthrough");
    });
  });
  return { blocks, edges };
}

/** Blocks the trace entered, and block-to-block moves it made (as "a->b"). */
export function executedPath(trace: Trace) {
  const blocks = new Set<string>();
  const moves = new Set<string>();
  let prev: string | null = null;
  for (const e of trace.events ?? []) {
    if (!e.block) continue;
    blocks.add(e.block);
    if (prev && prev !== e.block) moves.add(`${prev}->${e.block}`);
    prev = e.block;
  }
  return { blocks, moves };
}

export interface FieldFlow {
  id: string;
  name: string;
  reads: string[];
  writes: string[];
}

const WRITE_KEYS = new Set(["targets", "target", "remainder"]);

/** Which paragraphs read and write each field. Refs under targets/target/remainder count as writes. */
export function dataFlow(program: Program): FieldFlow[] {
  const condField = new Map((program.conditions ?? []).map((c) => [c.id, c.field]));
  const flow = new Map(program.fields.map((f) => [f.id, { reads: new Set<string>(), writes: new Set<string>() }]));
  const walk = (node: unknown, para: string, writing: boolean) => {
    if (Array.isArray(node)) return node.forEach((n) => walk(n, para, writing));
    if (!node || typeof node !== "object") return;
    const o = node as Record<string, unknown>;
    if (o.kind === "ref" && typeof o.field === "string") flow.get(o.field)?.[writing ? "writes" : "reads"].add(para);
    if (o.kind === "cond88" && typeof o.condition === "string") flow.get(condField.get(o.condition) ?? "")?.reads.add(para);
    if (o.op === "SET_TRUE" && typeof o.condition === "string") flow.get(condField.get(o.condition) ?? "")?.writes.add(para);
    for (const [k, v] of Object.entries(o)) if (k !== "src") walk(v, para, writing || WRITE_KEYS.has(k));
  };
  for (const p of program.paragraphs) for (const b of p.blocks) walk([b.instrs, b.terminator], p.name, false);
  return program.fields
    .map((f) => ({ id: f.id, name: f.name, reads: [...(flow.get(f.id)?.reads ?? [])], writes: [...(flow.get(f.id)?.writes ?? [])] }))
    .filter((f) => f.reads.length || f.writes.length);
}

/** The same graph one level up: one node per paragraph, edges between paragraphs only. */
export function paragraphCfg(cfg: { blocks: CfgBlock[]; edges: CfgEdge[] }) {
  const paraOf = new Map(cfg.blocks.map((b) => [b.id, b.para]));
  const blocks: CfgBlock[] = [];
  for (const b of cfg.blocks) {
    if (b.row !== 0) continue; // a paragraph's entry block is listed first
    const count = cfg.blocks.filter((x) => x.para === b.para).length;
    blocks.push({ id: b.para, para: b.para, ops: [`${count} ${count === 1 ? "block" : "blocks"}`], col: b.col, row: 0, line: b.line });
  }
  const edges = new Map<string, CfgEdge>();
  for (const e of cfg.edges) {
    const source = paraOf.get(e.source) ?? e.source;
    const target = paraOf.get(e.target) ?? e.target;
    if (source !== target) edges.set(`${source}->${target}:${e.kind}`, { ...e, id: `${source}->${target}:${e.kind}`, source, target });
  }
  return { blocks, edges: [...edges.values()], paraOf };
}
