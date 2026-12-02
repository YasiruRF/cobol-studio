"use client";
// Placeholder trace stepper. W-03 adds rewind, call stack and the COMP-3 byte inspector.
import { Icon } from "@/components/Icon";
import { ariaKeys, SHORTCUTS } from "@/components/KeyboardShortcuts";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import { btn } from "@/components/styles";

export function SimulatorPanel() {
  const { trace, step, stepBy, origin } = useStudio();
  const events = trace.events ?? [];
  const event = events[step];
  const controls = [
    { label: "Back", icon: "stepBack", keys: SHORTCUTS.stepBack, delta: -1, disabled: step === 0 },
    { label: "Step", icon: "stepForward", keys: SHORTCUTS.stepForward, delta: 1, disabled: step >= events.length - 1 },
  ] as const;

  return (
    <Panel title="Simulator" badge={<OriginBadge live={origin.run === "live"} />}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {controls.map((c) => (
          <button
            key={c.label}
            type="button"
            onClick={() => stepBy(c.delta)}
            disabled={c.disabled}
            aria-keyshortcuts={ariaKeys(c.keys)}
            title={`${c.label} (${c.keys})`}
            className={btn.small}
          >
            <Icon name={c.icon} className="size-3" />
            {c.label}
          </button>
        ))}
        <span className="text-fg-muted tabular-nums">
          Step {events.length ? step + 1 : 0} of {events.length} · {trace.outcome.status}
        </span>
      </div>
      {event && (
        <dl className="mt-3 grid grid-cols-[6rem_1fr] gap-y-1 font-mono text-xs">
          <dt className="text-fg-muted">Paragraph</dt>
          <dd>{event.para}</dd>
          <dt className="text-fg-muted">Op</dt>
          <dd>{event.op}</dd>
          <dt className="text-fg-muted">Changes</dt>
          <dd className="tabular-nums">{event.changes?.length ?? 0}</dd>
        </dl>
      )}
    </Panel>
  );
}
