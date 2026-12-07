// W-03 helpers that read a Trace at one step: call stack, step-over target and the storage snapshot.
// Display only: values come from the trace's own FieldChange values when it has them. The small decoder
// below just labels bytes the trace never changed (initial storage); it is never used for a verdict.
import type { DataItem, Trace, TraceEvent } from "@/types/contracts";

export interface FieldState {
  field: DataItem;
  hex: string | null;
  value: string | null;
  /** Step whose change produced the current bytes (null = initial storage). */
  changedAt: number | null;
}

/** Paragraph names from the outermost PERFORM down to the paragraph running at `step`. */
export function callStack(events: TraceEvent[], step: number): string[] {
  const current = events[step];
  if (!current) return [];
  const stack = [current.para];
  let depth = current.call_depth ?? 0;
  for (let i = step - 1; i >= 0 && depth > 0; i--) {
    const d = events[i].call_depth ?? 0;
    if (d < depth) {
      stack.unshift(events[i].para);
      depth = d;
    }
  }
  return stack;
}

/** Next step at the same or a shallower call depth, so a PERFORM runs as one step. */
export function stepOverTarget(events: TraceEvent[], step: number): number {
  const depth = events[step]?.call_depth ?? 0;
  for (let i = step + 1; i < events.length; i++) if ((events[i].call_depth ?? 0) <= depth) return i;
  return Math.max(events.length - 1, 0);
}

const isElementary = (f: DataItem) => f.level !== 88 && (f.children ?? []).length === 0;

/** Every elementary field's bytes and value after the event at `step` has run. */
export function storageAt(trace: Trace, fields: DataItem[], step: number): FieldState[] {
  const byId = new Map(fields.map((f) => [f.id, f]));
  let storage = trace.initial_storage_hex ?? null;
  const last = new Map<string, { hex: string; value: string | null; step: number }>();
  for (const event of (trace.events ?? []).slice(0, step + 1)) {
    for (const c of event.changes ?? []) {
      last.set(c.field, { hex: c.after_hex, value: c.after_value ?? null, step: event.step });
      const f = byId.get(c.field);
      if (storage && f && (f.offset + f.length) * 2 <= storage.length && c.after_hex.length === f.length * 2) {
        storage = storage.slice(0, f.offset * 2) + c.after_hex + storage.slice((f.offset + f.length) * 2);
      }
    }
  }
  return fields.filter(isElementary).map((field) => {
    const changed = last.get(field.id);
    const end = (field.offset + field.length) * 2;
    const hex = changed?.hex ?? (storage && end <= storage.length ? storage.slice(field.offset * 2, end) : null);
    return { field, hex, value: changed?.value ?? (hex ? decode(field, hex) : null), changedAt: changed?.step ?? null };
  });
}

function withScale(digits: string, scale: number, negative: boolean): string {
  const padded = digits.padStart(scale + 1, "0");
  const int = padded.slice(0, padded.length - scale).replace(/^0+(?=\d)/, "");
  const text = scale ? `${int}.${padded.slice(-scale)}` : int;
  return negative ? `-${text}` : text;
}

/** COMP-3 and unsigned DISPLAY numerics, plus plain text. Anything else stays undecoded (null). */
export function decode(field: DataItem, hex: string): string | null {
  const pic = field.pic;
  if (!pic) return null;
  const scale = pic.scale ?? 0;
  if (field.usage === "COMP-3") {
    const sign = hex.at(-1)?.toUpperCase();
    const digits = hex.slice(0, -1);
    if (!/^\d+$/.test(digits) || !sign || !"CDF".includes(sign)) return null;
    return withScale(digits.slice(-pic.digits), scale, sign === "D");
  }
  if ((field.usage ?? "DISPLAY") !== "DISPLAY") return null;
  const text = (hex.match(/../g) ?? []).map((b) => String.fromCharCode(parseInt(b, 16))).join("");
  if (pic.category !== "NUMERIC") return /^[\x20-\x7e]*$/.test(text) ? text : null;
  return !pic.signed && /^\d+$/.test(text) ? withScale(text, scale, false) : null;
}
