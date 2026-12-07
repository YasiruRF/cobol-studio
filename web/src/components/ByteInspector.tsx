"use client";
// Raw bytes of one field, before → after the current step. COMP-3 bytes split into their two nibbles,
// with the trailing sign nibble (C = +, D = −, F = unsigned) marked, so packed-decimal bugs are visible.
import type { DataItem } from "@/types/contracts";

const SIGN_LABEL: Record<string, string> = { C: "+", D: "−", F: "unsigned" };
const bytesOf = (hex: string) => hex.match(/../g) ?? [];

function Bytes({ hex, other, packed, label }: { hex: string; other: string | null; packed: boolean; label: string }) {
  const bytes = bytesOf(hex);
  const otherBytes = other ? bytesOf(other) : [];
  return (
    <div>
      <div className="text-2xs text-fg-muted">{label}</div>
      <div className="mt-0.5 flex flex-wrap gap-1 font-mono text-xs">
        {bytes.map((b, i) => {
          const changed = other !== null && otherBytes[i]?.toUpperCase() !== b.toUpperCase();
          const box = `rounded border px-1 py-0.5 tabular-nums ${changed ? "border-accent bg-accent/15 text-fg-strong" : "border-line"}`;
          if (!packed) return <span key={i} className={box}>{b.toUpperCase()}</span>;
          const last = i === bytes.length - 1;
          return (
            <span key={i} className={`${box} flex gap-0.5`}>
              <span>{b[0].toUpperCase()}</span>
              <span
                className={last ? "rounded-sm bg-warn/20 px-px text-warn" : ""}
                title={last ? `Sign nibble: ${SIGN_LABEL[b[1].toUpperCase()] ?? "invalid"}` : undefined}
              >
                {b[1].toUpperCase()}
              </span>
            </span>
          );
        })}
      </div>
    </div>
  );
}

export function ByteInspector({
  field,
  before,
  after,
  value,
}: {
  field: DataItem;
  before: string | null;
  after: string | null;
  value: string | null;
}) {
  const packed = field.usage === "COMP-3";
  return (
    <section aria-label={`Bytes of ${field.name}`} className="rounded border border-line p-2">
      <header className="flex flex-wrap items-baseline gap-x-2 text-xs">
        <span className="font-mono text-fg-strong">{field.name}</span>
        <span className="font-mono text-2xs text-fg-muted">
          {field.pic?.raw ? `PIC ${field.pic.raw} ` : ""}
          {field.usage ?? "DISPLAY"} · offset {field.offset} · {field.length} bytes
        </span>
        <span className="ml-auto font-mono tabular-nums">{value ?? "—"}</span>
      </header>
      <div className="mt-2 space-y-1.5">
        {before && <Bytes label="Before this step" hex={before} other={after} packed={packed} />}
        {after ? (
          <Bytes label={before ? "After" : "Current"} hex={after} other={before} packed={packed} />
        ) : (
          <p className="text-2xs text-fg-muted">The trace has no bytes for this field yet.</p>
        )}
      </div>
      {packed && <p className="mt-2 text-2xs text-fg-muted">Packed decimal: two digits per byte, the last nibble is the sign.</p>}
    </section>
  );
}
