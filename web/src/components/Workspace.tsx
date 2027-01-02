"use client";
// 2x2 panel grid (one scrolling column on phones) with draggable dividers and one-panel maximize (header button, header double-click, Esc to restore).
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";

export type PanelId = "editor" | "simulator" | "visualiser" | "edgecase";
const ORDER: PanelId[] = ["editor", "simulator", "visualiser", "edgecase"]; // row-major
const DEFAULT = { col: 0.55, row: 0.5 };
const clamp = (v: number) => Math.min(Math.max(v, 0.2), 0.8);

interface PanelSlot {
  maximized: boolean;
  toggleMaximize: () => void;
}
const PanelSlotContext = createContext<PanelSlot | null>(null);

/** Maximize state for the panel rendered in this slot (null outside a Workspace). */
export const usePanelSlot = () => useContext(PanelSlotContext);

export function Workspace({ panels }: { panels: Record<PanelId, ReactNode> }) {
  const [split, setSplit] = useState(DEFAULT);
  const [maximized, setMaximized] = useState<PanelId | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!maximized) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !e.defaultPrevented && setMaximized(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [maximized]);

  const setAxis = (axis: "col" | "row", v: number) => setSplit((s) => ({ ...s, [axis]: clamp(v) }));

  const divider = (axis: "col" | "row") => {
    const vertical = axis === "col";
    return (
      <div
        role="separator"
        tabIndex={0}
        aria-orientation={vertical ? "vertical" : "horizontal"}
        aria-label={vertical ? "Resize columns" : "Resize rows"}
        aria-valuenow={Math.round(split[axis] * 100)}
        aria-valuemin={20}
        aria-valuemax={80}
        title="Drag to resize · double-click to reset"
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => {
          const rect = gridRef.current?.getBoundingClientRect();
          if (e.buttons !== 1 || !rect) return;
          setAxis(axis, vertical ? (e.clientX - rect.left) / rect.width : (e.clientY - rect.top) / rect.height);
        }}
        onDoubleClick={() => setAxis(axis, DEFAULT[axis])}
        onKeyDown={(e) => {
          const dir = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
          if (dir === undefined) return;
          e.preventDefault();
          setAxis(axis, split[axis] + dir * 0.02);
        }}
        className={`group z-10 flex touch-none max-md:hidden items-center justify-center outline-none ${
          vertical ? "col-start-2 row-span-3 row-start-1 cursor-col-resize" : "col-span-3 col-start-1 row-start-2 cursor-row-resize"
        }`}
      >
        <span
          className={`rounded-full transition-colors group-hover:bg-accent/60 group-focus-visible:bg-accent group-active:bg-accent ${
            vertical ? "h-full w-0.5" : "h-0.5 w-full"
          }`}
        />
      </div>
    );
  };

  const track = (f: number) => `minmax(0, ${f}fr) 8px minmax(0, ${1 - f}fr)`;

  return (
    <main
      ref={gridRef}
      className="grid min-h-0 flex-1 p-2 max-md:flex max-md:flex-col max-md:gap-2 max-md:overflow-y-auto"
      style={maximized ? { gridTemplate: "1fr / 1fr" } : { gridTemplateColumns: track(split.col), gridTemplateRows: track(split.row) }}
    >
      {ORDER.map((id, i) => (
        // Hidden panels stay mounted so editor/graph state survives maximize.
        <div
          key={id}
          data-tour={id}
          className={`flex min-h-0 min-w-0 flex-col max-md:shrink-0 ${
            maximized ? (maximized === id ? "max-md:h-full" : "hidden") : "max-md:h-[65dvh]"
          }`}
          style={maximized ? { gridArea: "1 / 1" } : { gridColumn: i % 2 ? 3 : 1, gridRow: i < 2 ? 1 : 3 }}
        >
          <PanelSlotContext.Provider
            value={{ maximized: maximized === id, toggleMaximize: () => setMaximized((m) => (m === id ? null : id)) }}
          >
            {panels[id]}
          </PanelSlotContext.Provider>
        </div>
      ))}
      {!maximized && divider("col")}
      {!maximized && divider("row")}
    </main>
  );
}
