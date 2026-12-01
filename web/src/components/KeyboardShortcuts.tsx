"use client";
// IDE-style global shortcuts. Labels are reused in button tooltips so they never drift.
import { useEffect, useEffectEvent } from "react";
import { useStudio } from "@/components/StudioProvider";

export const SHORTCUTS = { compile: "Ctrl+B", run: "F5", stepForward: "F10", stepBack: "Shift+F10" } as const;

/** aria-keyshortcuts spells modifiers out ("Control+B"). */
export const ariaKeys = (label: string) => label.replace("Ctrl", "Control");

export function KeyboardShortcuts() {
  const { runAction, stepBy } = useStudio();

  // Effect event: the listener is bound once but always sees the current actions.
  const onKey = useEffectEvent((e: KeyboardEvent) => {
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && !e.shiftKey && e.key.toLowerCase() === "b") void runAction("compile");
    else if (e.key === "F5" && !ctrl) void runAction("run"); // preventDefault below stops the page reload
    else if (e.key === "F10") stepBy(e.shiftKey ? -1 : 1);
    else return;
    e.preventDefault();
  });

  useEffect(() => {
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return null;
}
