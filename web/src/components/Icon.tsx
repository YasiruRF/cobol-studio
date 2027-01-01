// Inline stroke icons (24x24 grid, currentColor) so we don't add an icon library.
const PATHS = {
  hammer: "M14 6l4 4M12.5 7.5l-8 8a1.4 1.4 0 0 0 2 2l8-8M11 4l2-1 6 6-1 2-2-2-2 2-3-3 2-2z",
  play: "M8 5.5v13l10-6.5z",
  flask: "M9 3h6M10 3v6l-5 9a1.5 1.5 0 0 0 1.3 2.2h11.4A1.5 1.5 0 0 0 19 18l-5-9V3M7.5 14h9",
  stepForward: "M6 6l7 6-7 6zM16 6v12",
  stepBack: "M18 6l-7 6 7 6zM8 6v12",
  rewind: "M6 6v12M19 6l-9 6 9 6z",
  stepOver: "M4 15a8 8 0 0 1 15-4M19 5v6h-6M11 19h2",
  maximize: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  minimize: "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5",
  close: "M6 6l12 12M18 6L6 18",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.7 1.8 1.8.7-1.8.7L19 21l-.7-1.8-1.8-.7 1.8-.7z",
  arrowRight: "M5 12h12M13 7l5 5-5 5",
  chevronDown: "M6 9l6 6 6-6",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6",
  pause: "M8 5h3v14H8zM13 5h3v14h-3z",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, className = "size-3.5" }: { name: IconName; className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={`shrink-0 ${className}`}>
      <path d={PATHS[name]} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
