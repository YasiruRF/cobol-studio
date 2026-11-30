import type { ReactNode } from "react";

export function Panel({ title, owner, children }: { title: string; owner: string; children?: ReactNode }) {
  return (
    <section className="flex min-h-0 flex-col rounded-lg border border-zinc-800 bg-zinc-900">
      <header className="flex items-center justify-between border-b border-zinc-800 px-3 py-2 text-sm">
        <h2 className="font-semibold text-zinc-100">{title}</h2>
        <span className="text-xs text-zinc-500">{owner}</span>
      </header>
      <div className="min-h-0 flex-1 overflow-auto p-3 text-sm text-zinc-300">{children}</div>
    </section>
  );
}
