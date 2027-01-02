"use client";
// Trace stepper (W-03): run, rewind, step, step over and a scrubber over Trace.events; the PERFORM call
// stack; every field's value and bytes at the current step; and the byte inspector for one field.
import { useEffect, useState } from "react";
import { ByteInspector } from "@/components/ByteInspector";
import { Icon, type IconName } from "@/components/Icon";
import { ariaKeys, SHORTCUTS } from "@/components/KeyboardShortcuts";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import { btn } from "@/components/styles";
import { fixtures } from "@/lib/fixtures";
import { callStack, stepOverTarget, storageAt } from "@/lib/trace";

interface Control {
  label: string;
  icon: IconName;
  keys?: string;
  onClick: () => void;
  disabled: boolean;
}

const SPEEDS = [
  { label: "1×", ms: 650 },
  { label: "2×", ms: 300 },
  { label: "4×", ms: 120 },
] as const;

export function SimulatorPanel() {
  const { trace, traceProgram, step, setStep, stepBy, origin, runAction, busy, setFocus, customStdin, setCustomStdin } = useStudio();
  const [pinned, setPinned] = useState<string | null>(null);
  const [playingTrace, setPlayingTrace] = useState<typeof trace | null>(null);
  const playing = playingTrace === trace;
  const setPlaying = (on: boolean) => setPlayingTrace(on ? trace : null);
  const [speedIdx, setSpeedIdx] = useState(0);
  const events = trace.events ?? [];
  const event = events[step];
  const last = Math.max(events.length - 1, 0);

  // Auto-step replay timer; stops automatically at the end of the trace or when `trace` changes.
  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => {
      if (step >= last) {
        setPlayingTrace(null);
      } else {
        stepBy(1);
      }
    }, SPEEDS[speedIdx].ms);
    return () => window.clearTimeout(timer);
  }, [playing, step, last, speedIdx, stepBy]);

  // The example trace belongs to the example program; a live trace to the program compiled for it.
  const fields = (origin.run === "live" ? traceProgram?.fields : fixtures.program.fields) ?? [];
  const storage = storageAt(trace, fields, step);
  const stack = callStack(events, step);
  const changes = event?.changes ?? [];
  // A pinned field from another program or trace no longer exists: fall back to this step's change.
  const pinnedHere = storage.some((st) => st.field.id === pinned) ? pinned : null;
  const selectedId = pinnedHere ?? changes[0]?.field ?? storage[0]?.field.id ?? null;
  const selected = storage.find((s) => s.field.id === selectedId);
  const selectedChange = changes.find((c) => c.field === selectedId);

  const controls: Control[] = [
    { label: "Run", icon: "play", keys: SHORTCUTS.run, onClick: () => (setPlaying(false), void runAction("run")), disabled: busy !== null },
    { label: "Rewind", icon: "rewind", onClick: () => (setPlaying(false), setStep(0)), disabled: step === 0 },
    { label: "Back", icon: "stepBack", keys: SHORTCUTS.stepBack, onClick: () => (setPlaying(false), stepBy(-1)), disabled: step === 0 },
    {
      label: playing ? "Pause" : "Auto",
      icon: playing ? "pause" : "play",
      onClick: () => {
        if (!playing && step >= last && last > 0) setStep(0);
        setPlaying(!playing);
      },
      disabled: events.length < 2,
    },
    { label: "Step", icon: "stepForward", keys: SHORTCUTS.stepForward, onClick: () => (setPlaying(false), stepBy(1)), disabled: step >= last },
    { label: "Step over", icon: "stepOver", onClick: () => (setPlaying(false), setStep(stepOverTarget(events, step))), disabled: step >= last },
  ];

  return (
    <Panel title="Simulator" hint="Run it one step at a time" badge={<OriginBadge live={origin.run === "live"} />}>
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        {controls.map((c) => (
          <button
            key={c.label}
            type="button"
            onClick={c.onClick}
            disabled={c.disabled}
            aria-keyshortcuts={c.keys ? ariaKeys(c.keys) : undefined}
            title={c.keys ? `${c.label} (${c.keys})` : c.label}
            className={btn.small}
          >
            <Icon name={c.icon} className="size-3" />
            {c.label}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setSpeedIdx((i) => (i + 1) % SPEEDS.length)}
          title="Cycle auto-step speed"
          className={`${btn.small} font-mono tabular-nums`}
        >
          {SPEEDS[speedIdx].label}
        </button>
      </div>

      <label className="mt-2 block text-2xs text-fg-muted">
        Input record (stdin, one line per ACCEPT)
        <input
          type="text"
          value={customStdin}
          onChange={(e) => setCustomStdin(e.target.value)}
          placeholder="No stdin (leave blank if program has no ACCEPT)"
          className="mt-0.5 w-full rounded border border-line bg-canvas px-2 py-1 font-mono text-xs text-fg outline-none focus:border-accent"
        />
      </label>

      <div className="mt-2 flex items-center gap-2 text-xs">
        <input
          type="range"
          min={0}
          max={last}
          value={step}
          onChange={(e) => setStep(Number(e.target.value))}
          disabled={events.length < 2}
          aria-label="Trace step"
          className="flex-1 accent-accent"
        />
        <span className="shrink-0 text-fg-muted tabular-nums">
          Step {events.length ? step + 1 : 0} of {events.length} · {trace.outcome.status}
        </span>
      </div>

      {event && (
        <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,10rem)]">
          <dl className="grid grid-cols-[5.5rem_1fr] gap-y-1 font-mono text-xs">
            <dt className="text-fg-muted">Paragraph</dt>
            <dd>{event.para}</dd>
            <dt className="text-fg-muted">Op</dt>
            <dd>
              {event.op}
              {event.branch_taken != null && <span className="text-fg-muted"> · {event.branch_taken ? "true" : "false"} branch</span>}
              {event.size_error && <span className="text-danger"> · SIZE ERROR</span>}
            </dd>
            <dt className="text-fg-muted">Source</dt>
            <dd>
              {event.src ? (
                <button type="button" onClick={() => event.src && setFocus(event.src)} className="text-accent hover:underline">
                  {event.src.file}:{event.src.line}
                </button>
              ) : (
                <span className="text-fg-muted">—</span>
              )}
            </dd>
            {event.stdout && (
              <>
                <dt className="text-fg-muted">Output</dt>
                <dd className="whitespace-pre-wrap">{event.stdout}</dd>
              </>
            )}
          </dl>
          <section aria-label="Call stack">
            <h3 className="text-2xs text-fg-muted">Call stack</h3>
            <ol className="mt-1 space-y-0.5 font-mono text-xs">
              {[...stack].reverse().map((para, i) => (
                <li key={`${para}-${i}`} className={i === 0 ? "text-fg-strong" : "text-fg-muted"}>
                  {para}
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}

      {storage.length > 0 && (
        <table className="mt-3 w-full text-xs">
          <caption className="text-left text-2xs text-fg-muted">Variables after this step</caption>
          <tbody className="font-mono tabular-nums">
            {storage.map((s) => {
              const changedNow = changes.some((c) => c.field === s.field.id);
              return (
                <tr
                  key={s.field.id}
                  onClick={() => setPinned(s.field.id)}
                  aria-selected={s.field.id === selectedId}
                  className={`cursor-pointer border-t border-line ${s.field.id === selectedId ? "bg-surface-raised" : "hover:bg-surface-raised/60"}`}
                >
                  <td className="py-1 pl-1">
                    {changedNow && <span className="mr-1 inline-block size-1.5 rounded-full bg-accent" aria-label="changed" />}
                    {s.field.name}
                  </td>
                  <td className="py-1 text-fg-muted">{s.field.usage ?? "DISPLAY"}</td>
                  <td className="py-1 text-right">{s.value ?? "—"}</td>
                  <td className="py-1 pr-1 text-right text-fg-muted">{s.hex?.toUpperCase() ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      {selected && (
        <div className="mt-3">
          <ByteInspector
            field={selected.field}
            before={selectedChange?.before_hex ?? null}
            after={selectedChange?.after_hex ?? selected.hex}
            value={selected.value}
          />
        </div>
      )}
    </Panel>
  );
}
