// W-04 graph and data-flow facts derived from the IR (deterministic; no AI involved).
import dagre from "@dagrejs/dagre";
import type { BasicBlock, Program, Trace } from "@/types/contracts";

export interface CfgBlock {
  id: string;
  para: string;
  ops: string[];
  /** Human-readable instruction summaries for display inside graph nodes. */
  lines: string[];
  /** Column (paragraph) and row (block within it) for layout. */
  col: number;
  row: number;
  line: number | null;
  isStop?: boolean;
}

export interface CfgEdge {
  id: string;
  source: string;
  target: string;
  kind: "jump" | "true" | "false" | "fallthrough" | "perform";
}

function fmtExpr(node: unknown, fieldName: Map<string, string>, depth = 0): string {
  if (!node || typeof node !== "object" || depth > 3) return "…";
  const o = node as Record<string, unknown>;
  if (o.kind === "ref" && typeof o.field === "string") return fieldName.get(o.field) ?? o.field;
  if (o.kind === "lit" && o.value && typeof o.value === "object") {
    const v = o.value as Record<string, unknown>;
    const prefix = v.all ? "ALL " : "";
    if (v.kind === "num" && typeof v.value === "string") return v.value;
    if (v.kind === "str" && typeof v.value === "string") return `${prefix}"${v.value}"`;
    if (v.kind === "fig" && typeof v.value === "string") return `${prefix}${v.value}`;
  }
  if (o.kind === "neg") return `-${fmtExpr(o.operand, fieldName, depth + 1)}`;
  if (o.kind === "bin" && typeof o.op === "string") {
    return `${fmtExpr(o.left, fieldName, depth + 1)} ${o.op} ${fmtExpr(o.right, fieldName, depth + 1)}`;
  }
  return "…";
}

function fmtCond(node: unknown, fieldName: Map<string, string>, condName: Map<string, string>): string {
  if (!node || typeof node !== "object") return "cond";
  const o = node as Record<string, unknown>;
  if (o.kind === "cond88" && typeof o.condition === "string") return condName.get(o.condition) ?? o.condition;
  if (o.kind === "cmp" && typeof o.op === "string") {
    return `${fmtExpr(o.left, fieldName)} ${o.op} ${fmtExpr(o.right, fieldName)}`;
  }
  if (o.kind === "class" && typeof o.test === "string") {
    return `${fmtExpr(o.operand, fieldName)} IS ${o.test}`;
  }
  if (o.kind === "not") return `NOT ${fmtGrouped(o.operand, ["and", "or"], fieldName, condName)}`;
  if (o.kind === "size_error") return "SIZE ERROR";
  if ((o.kind === "and" || o.kind === "or") && Array.isArray(o.operands)) {
    const op = o.kind.toUpperCase();
    const group = o.kind === "and" ? ["or"] : []; // AND binds tighter, so only an OR inside it needs parentheses
    return o.operands.map((c) => fmtGrouped(c, group, fieldName, condName)).join(` ${op} `);
  }
  return "condition";
}

/** A nested condition, in parentheses when its kind is one of `group`. */
function fmtGrouped(node: unknown, group: string[], fieldName: Map<string, string>, condName: Map<string, string>): string {
  const text = fmtCond(node, fieldName, condName);
  return group.includes(String((node as { kind?: unknown } | null)?.kind)) ? `(${text})` : text;
}

function summarizeBlock(b: BasicBlock, fieldName: Map<string, string>, condName: Map<string, string>): string[] {
  const out: string[] = [];
  for (const ins of b.instrs ?? []) {
    if (ins.op === "MOVE") {
      const target = ins.targets.map((t) => fieldName.get(t.field) ?? t.field).join(", ");
      out.push(`MOVE → ${target}`);
    } else if (ins.op === "COMPUTE") {
      const target = ins.targets.map((t) => fieldName.get(t.ref.field) ?? t.ref.field).join(", ");
      const verb = ins.verb && ins.verb !== "COMPUTE" ? `${ins.verb} ` : "";
      out.push(`${verb}${target}`);
    } else if (ins.op === "PERFORM_CALL") {
      out.push(ins.thru ? `PERFORM ${ins.para} THRU ${ins.thru}` : `PERFORM ${ins.para}`);
    } else if (ins.op === "DISPLAY") {
      out.push("DISPLAY");
    } else if (ins.op === "ACCEPT") {
      out.push(`ACCEPT ${fieldName.get(ins.target.field) ?? ins.target.field}`);
    } else if (ins.op === "SET_TRUE") {
      out.push(`SET ${condName.get(ins.condition) ?? ins.condition}`);
    } else if (ins.op === "INITIALIZE") {
      out.push("INITIALIZE");
    } else if (ins.op === "STRING") {
      out.push(`STRING → ${fieldName.get(ins.into.field) ?? ins.into.field}`);
    } else if (ins.op === "INSPECT") {
      out.push(`INSPECT ${fieldName.get(ins.target.field) ?? ins.target.field}`);
    } else if (ins.op === "UNSTRING") {
      const target = ins.targets.map((t) => fieldName.get(t.field) ?? t.field).join(", ");
      out.push(`UNSTRING → ${target}`);
    }
  }
  if (b.terminator.op === "BRANCH") {
    out.push(`IF ${fmtCond(b.terminator.cond, fieldName, condName)}`);
  } else if (b.terminator.op === "STOP") {
    out.push(b.terminator.kind ?? "STOP RUN");
  }
  if (out.length === 0) out.push(String(b.terminator.op));
  return out;
}

export function buildCfg(program: Program): { blocks: CfgBlock[]; edges: CfgEdge[] } {
  const entry = new Map(program.paragraphs.map((p) => [p.name, p.entry_block]));
  const fieldName = new Map(program.fields.map((f) => [f.id, f.name]));
  const condName = new Map((program.conditions ?? []).map((c) => [c.id, c.name]));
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
      blocks.push({
        id: b.id,
        para: p.name,
        ops: [...instrs.map((i) => String(i.op)), String(t.op)],
        lines: summarizeBlock(b, fieldName, condName),
        col,
        row,
        line,
        isStop: t.op === "STOP",
      });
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

const WRITE_KEYS = new Set(["targets", "target", "remainder", "into", "tally_counter", "tallying", "pointer"]);
const READ_WRITE_KEYS = new Set(["pointer", "tally_counter", "tallying"]);

/** Which paragraphs read and write each field. Subscripts/refmod always count as reads. */
export function dataFlow(program: Program): FieldFlow[] {
  const condField = new Map((program.conditions ?? []).map((c) => [c.id, c.field]));
  const flow = new Map(program.fields.map((f) => [f.id, { reads: new Set<string>(), writes: new Set<string>() }]));
  const walk = (node: unknown, para: string, writing: boolean, alsoRead = false) => {
    if (Array.isArray(node)) return node.forEach((n) => walk(n, para, writing, alsoRead));
    if (!node || typeof node !== "object") return;
    const o = node as Record<string, unknown>;
    if (o.kind === "ref" && typeof o.field === "string") {
      const entry = flow.get(o.field);
      if (entry) {
        entry[writing ? "writes" : "reads"].add(para);
        if (alsoRead) entry.reads.add(para);
      }
      if (o.subscripts) walk(o.subscripts, para, false, false);
      if (o.refmod) walk(o.refmod, para, false, false);
      return;
    }
    if (o.kind === "cond88" && typeof o.condition === "string") flow.get(condField.get(o.condition) ?? "")?.reads.add(para);
    if (o.op === "SET_TRUE" && typeof o.condition === "string") flow.get(condField.get(o.condition) ?? "")?.writes.add(para);
    const isInspect = o.op === "INSPECT";
    const isInspectReadOnly = isInspect && !o.replace_mode;
    const isMutatingCompute = o.op === "COMPUTE" && typeof o.verb === "string" && o.verb !== "COMPUTE" && !o.remainder;
    for (const [k, v] of Object.entries(o)) {
      if (k === "src") continue;
      if (k === "target" && isInspect) {
        walk(v, para, !isInspectReadOnly, true);
        continue;
      }
      if (k === "targets" && isMutatingCompute) {
        walk(v, para, true, true);
        continue;
      }
      walk(v, para, writing || WRITE_KEYS.has(k), alsoRead || READ_WRITE_KEYS.has(k));
    }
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
    blocks.push({
      id: b.para,
      para: b.para,
      ops: [`${count} ${count === 1 ? "block" : "blocks"}`],
      lines: [`${count} ${count === 1 ? "block" : "blocks"}`],
      col: b.col,
      row: 0,
      line: b.line,
    });
  }
  const edges = new Map<string, CfgEdge>();
  for (const e of cfg.edges) {
    const source = paraOf.get(e.source) ?? e.source;
    const target = paraOf.get(e.target) ?? e.target;
    if (source !== target) edges.set(`${source}->${target}:${e.kind}`, { ...e, id: `${source}->${target}:${e.kind}`, source, target });
  }
  return { blocks, edges: [...edges.values()], paraOf };
}

export function fieldLine(program: Program, fieldId: string): number | null {
  return program.fields.find((f) => f.id === fieldId)?.src?.line ?? null;
}

export interface LayoutNode {
  id: string;
  width: number;
  height: number;
}

export interface LayoutEdge {
  source: string;
  target: string;
}

/** Top-down Sugiyama layered layout via dagre (returns top-left coordinates for React Flow nodes). */
export function layoutGraph(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  opts: { rankdir?: "TB" | "LR"; nodesep?: number; ranksep?: number } = {},
): Map<string, { x: number; y: number }> {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: opts.rankdir ?? "TB",
    nodesep: opts.nodesep ?? 44,
    ranksep: opts.ranksep ?? 56,
    marginx: 20,
    marginy: 20,
  });
  for (const n of nodes) g.setNode(n.id, { width: n.width, height: n.height });
  for (const e of edges) g.setEdge(e.source, e.target);
  dagre.layout(g);
  const pos = new Map<string, { x: number; y: number }>();
  for (const n of nodes) {
    const p = g.node(n.id);
    if (p) pos.set(n.id, { x: p.x - n.width / 2, y: p.y - n.height / 2 });
  }
  return pos;
}
