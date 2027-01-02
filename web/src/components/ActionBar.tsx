"use client";
// Top bar: sample picker and the Compile / Run / EDGECASE actions.
import { Icon, type IconName } from "@/components/Icon";
import { ariaKeys, SHORTCUTS } from "@/components/KeyboardShortcuts";
import { Select } from "@/components/Select";
import { ACTION_LABEL, useStudio, type Action } from "@/components/StudioProvider";
import { btn } from "@/components/styles";

const ACTIONS: { action: Action; icon: IconName; keys?: string; does: string }[] = [
  { action: "compile", icon: "hammer", keys: SHORTCUTS.compile, does: "check the COBOL and build its map" },
  { action: "run", icon: "play", keys: SHORTCUTS.run, does: "execute the program and record every step" },
  { action: "edgecase", icon: "flask", does: "test the Python rewrite against the COBOL original" },
];

export function ActionBar() {
  const { samples, sample, selectSample, busy, runAction, setGuide } = useStudio();

  return (
    <header className="flex min-h-11 shrink-0 items-center gap-3 border-b border-line bg-surface px-3 max-md:flex-wrap max-md:gap-y-2 max-md:py-2">
      <h1 className="shrink-0 whitespace-nowrap text-sm font-semibold text-fg-strong">COBOL Studio</h1>
      <div data-tour="actions" className="flex items-center gap-3 max-md:order-last max-md:w-full max-md:flex-wrap max-md:gap-y-2">
        <Select
          label="Sample program"
          value={sample?.id ?? ""}
          options={samples.map((s) => s.id)}
          onChange={selectSample}
          placeholder="No samples found"
        />
        <div className="flex items-center gap-2">
          {ACTIONS.map(({ action, icon, keys, does }) => {
            const label = ACTION_LABEL[action];
            return (
              <button
                key={action}
                type="button"
                onClick={() => runAction(action)}
                aria-busy={busy === action}
                aria-keyshortcuts={keys && ariaKeys(keys)}
                title={`${label}: ${does}${keys ? ` (${keys})` : ""}`}
                className={`${action === "compile" ? btn.primary : btn.secondary} ${busy && busy !== action ? "opacity-60" : ""}`}
              >
                <Icon name={icon} className={`size-3.5 ${busy === action ? "animate-pulse" : ""}`} />
                {busy === action ? `${label}…` : label}
              </button>
            );
          })}
        </div>
      </div>
      <p className="hidden min-w-0 flex-1 truncate text-xs text-fg-muted xl:block">
        Understand legacy COBOL, then prove where a modern rewrite behaves differently.
      </p>
      <span className="flex-1 xl:hidden" />
      <button type="button" onClick={() => setGuide("welcome")} className={`${btn.icon} shrink-0 gap-1.5 px-2 text-xs`}>
        <Icon name="help" className="size-3.5" />
        How it works
      </button>
    </header>
  );
}
