"use client";
// Themed dropdown. Native <select> popups are drawn by the OS and ignore our fonts and colours.
// Keyboard: Enter/Space/arrows open; arrows, Home/End move; Enter/Space pick; Escape/Tab close.
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "@/components/Icon";

interface SelectProps {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
  placeholder?: string;
}

export function Select({ label, value, options, onChange, placeholder = "None" }: SelectProps) {
  const [active, setActive] = useState<number | null>(null); // null = closed
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const id = useId();
  const open = active !== null;

  useEffect(() => {
    if (!open) return;
    listRef.current?.focus();
    const onPointerDown = (e: PointerEvent) => !rootRef.current?.contains(e.target as Node) && setActive(null);
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const openList = () => options.length > 0 && setActive(Math.max(options.indexOf(value), 0));
  const close = (refocus: boolean) => {
    setActive(null);
    if (refocus) buttonRef.current?.focus();
  };
  const choose = (i: number) => {
    if (options[i] !== value) onChange(options[i]);
    close(true);
  };

  function onListKey(e: KeyboardEvent) {
    if (active === null) return;
    const last = options.length - 1;
    const move = { ArrowDown: Math.min(active + 1, last), ArrowUp: Math.max(active - 1, 0), Home: 0, End: last }[e.key];
    if (e.key === "Tab") return close(false);
    if (move !== undefined) setActive(move);
    else if (e.key === "Enter" || e.key === " ") choose(active);
    else if (e.key === "Escape") close(true);
    else return;
    e.preventDefault(); // also tells the Workspace not to treat this Escape as "restore panel"
  }

  return (
    <div ref={rootRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        onClick={() => (open ? close(false) : openList())}
        onKeyDown={(e) => {
          if (!["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) return;
          e.preventDefault();
          openList();
        }}
        className="flex h-7 min-w-36 items-center justify-between gap-2 rounded border border-line bg-surface-raised px-2 text-xs text-fg outline-none hover:border-fg-muted/50 focus-visible:border-accent"
      >
        <span className="truncate font-mono">{options.includes(value) ? value : placeholder}</span>
        <Icon name="chevronDown" className={`size-3 text-fg-muted transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <ul
          ref={listRef}
          id={`${id}-list`}
          role="listbox"
          aria-label={label}
          tabIndex={-1}
          aria-activedescendant={`${id}-opt-${active}`}
          onKeyDown={onListKey}
          className="absolute left-0 top-full z-20 mt-1 max-h-64 w-full min-w-max overflow-auto rounded border border-line bg-surface-raised py-1 text-xs shadow-lg shadow-black/40 outline-none"
        >
          {options.map((o, i) => (
            <li
              key={o}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={o === value}
              onPointerEnter={() => setActive(i)}
              onClick={() => choose(i)}
              className={`flex cursor-pointer items-center gap-2 px-2 py-1.5 font-mono ${i === active ? "bg-accent/20 text-fg-strong" : "text-fg"}`}
            >
              <span aria-hidden className={`w-3 text-accent ${o === value ? "" : "invisible"}`}>
                ✓
              </span>
              {o}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
