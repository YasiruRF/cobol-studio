// Shared Tailwind class strings so every button in the studio looks and focuses the same way.
const base =
  "flex items-center gap-1.5 rounded outline-none transition-colors focus-visible:ring-2 focus-visible:ring-accent/60 disabled:opacity-40";

export const btn = {
  primary: `${base} h-7 px-2.5 text-xs font-medium bg-accent text-white hover:bg-accent-hover`,
  secondary: `${base} h-7 px-2.5 text-xs font-medium border border-line text-fg hover:bg-surface-raised`,
  small: `${base} h-6 px-2 text-xs border border-line hover:bg-surface-raised`,
  icon: `${base} p-1 text-fg-muted hover:bg-surface-raised hover:text-fg`,
};
