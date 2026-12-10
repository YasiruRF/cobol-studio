"use client";
import type { ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { btn } from "@/components/styles";
import { usePanelSlot } from "@/components/Workspace";

/** Frame shared by the four studio panels. `hint` says in plain words what the panel is for; `badge` sits in the header. */
export function Panel({ title, hint, badge, children }: { title: string; hint?: string; badge?: ReactNode; children?: ReactNode }) {
  const slot = usePanelSlot();

  return (
    <section aria-label={title} className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-line bg-surface">
      <header
        onDoubleClick={slot?.toggleMaximize}
        className="flex h-8 shrink-0 select-none items-center gap-2 border-b border-line px-3"
      >
        <h2 className="min-w-0 flex-1 truncate text-xs font-medium tracking-wide text-fg-strong">
          {title}
          {hint && <span className="ml-2 font-normal tracking-normal text-fg-muted">{hint}</span>}
        </h2>
        {badge}
        {slot && (
          <button
            type="button"
            onClick={slot.toggleMaximize}
            aria-label={slot.maximized ? `Restore ${title}` : `Maximize ${title}`}
            aria-pressed={slot.maximized}
            title={slot.maximized ? "Restore (Esc)" : "Maximize"}
            className={`-mr-1 ${btn.icon}`}
          >
            <Icon name={slot.maximized ? "minimize" : "maximize"} className="size-3.5" />
          </button>
        )}
      </header>
      <div className="min-h-0 flex-1 overflow-auto p-3 text-sm">{children}</div>
    </section>
  );
}

/** Small header tag that says whether a panel shows example fixtures or live API output. */
export function OriginBadge({ live }: { live: boolean }) {
  return (
    <span
      title={
        live
          ? "Results from the running backend"
          : "Sample results that ship with the studio. Compile, Run or EDGECASE replaces them with live ones."
      }
      className={`shrink-0 cursor-help rounded px-1.5 py-0.5 text-2xs ${live ? "bg-accent/15 text-accent" : "bg-surface-raised text-fg-muted"}`}
    >
      {live ? "Live" : "Example data"}
    </span>
  );
}
