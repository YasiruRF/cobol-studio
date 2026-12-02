"use client";
// Short-lived notices from useStudio().notify(), stacked above the status bar.
import { Icon } from "@/components/Icon";
import { useStudio, type ToastTone } from "@/components/StudioProvider";
import { btn } from "@/components/styles";

const TONE: Record<ToastTone, string> = {
  info: "border-l-accent",
  warn: "border-l-warn",
  error: "border-l-danger",
};

export function Toaster() {
  const { toasts, dismiss } = useStudio();

  return (
    <div aria-live="polite" className="pointer-events-none fixed bottom-9 right-3 z-30 flex w-80 flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          role={t.tone === "error" ? "alert" : "status"}
          className={`pointer-events-auto flex items-start gap-2 rounded border border-line border-l-2 bg-surface-raised px-3 py-2 text-xs text-fg shadow-lg shadow-black/40 ${TONE[t.tone]}`}
        >
          <p className="flex-1">{t.text}</p>
          <button
            type="button"
            onClick={() => dismiss(t.id)}
            aria-label="Dismiss"
            className={btn.icon}
          >
            <Icon name="close" className="size-3" />
          </button>
        </div>
      ))}
    </div>
  );
}
