"use client";
// Top bar: sample picker and the Compile / Run / EDGECASE actions.
import { Icon, type IconName } from "@/components/Icon";
import { ariaKeys, SHORTCUTS } from "@/components/KeyboardShortcuts";
import { Select } from "@/components/Select";
import { ACTION_LABEL, useStudio, type Action } from "@/components/StudioProvider";
import { btn } from "@/components/styles";

const ACTIONS: { action: Action; icon: IconName; keys?: string }[] = [
  { action: "compile", icon: "hammer", keys: SHORTCUTS.compile },
  { action: "run", icon: "play", keys: SHORTCUTS.run },
  { action: "edgecase", icon: "flask" },
];

export function ActionBar() {
  const { samples, sample, selectSample, busy, runAction } = useStudio();

  return (
    <header className="flex h-11 shrink-0 items-center gap-3 border-b border-line bg-surface px-3">
      <h1 className="shrink-0 whitespace-nowrap text-sm font-semibold text-fg-strong">COBOL Studio</h1>
      <Select
        label="Sample program"
        value={sample?.id ?? ""}
        options={samples.map((s) => s.id)}
        onChange={selectSample}
        placeholder="No samples found"
      />
      <div className="flex items-center gap-2">
        {ACTIONS.map(({ action, icon, keys }) => {
          const label = ACTION_LABEL[action];
          return (
            <button
              key={action}
              type="button"
              onClick={() => runAction(action)}
              aria-busy={busy === action}
              aria-keyshortcuts={keys && ariaKeys(keys)}
              title={keys ? `${label} (${keys})` : label}
              className={`${action === "compile" ? btn.primary : btn.secondary} ${busy && busy !== action ? "opacity-60" : ""}`}
            >
              <Icon name={icon} className={`size-3.5 ${busy === action ? "animate-pulse" : ""}`} />
              {busy === action ? `${label}…` : label}
            </button>
          );
        })}
      </div>
    </header>
  );
}
