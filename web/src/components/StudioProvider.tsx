"use client";
// Shared studio state. Panels (W-02..W-06) read and update it through useStudio().
// Starts on contract fixtures; actions replace data with live API results when the endpoint exists.
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { api, ApiCallError } from "@/lib/api";
import { fixtures } from "@/lib/fixtures";
import type { Sample } from "@/lib/samples";
import type { CompileResult, SrcLoc, Trace } from "@/types/contracts";

export type Action = "compile" | "run" | "edgecase";
export type ToastTone = "info" | "warn" | "error";
export interface Toast {
  id: number;
  text: string;
  tone: ToastTone;
}

export const ACTION_LABEL: Record<Action, string> = { compile: "Compile", run: "Run", edgecase: "EDGECASE" };
const EXAMPLE_COMPILE: CompileResult = { ok: true, program: fixtures.program, diagnostics: [] };
const EXAMPLE_ORIGIN: Record<Action, "example" | "live"> = { compile: "example", run: "example", edgecase: "example" };
const TOAST_MS = 5_000;

function describeFailure(action: Action, err: unknown): [string, ToastTone] {
  // A contract ApiError carries a message; a 404 or a non-contract body means the route isn't built yet.
  if (err instanceof ApiCallError && err.status !== 404 && err.body?.message) {
    return [`${ACTION_LABEL[action]} failed: ${err.body.message}`, "error"];
  }
  return [`${ACTION_LABEL[action]} isn't available from the API yet. Showing example data.`, "warn"];
}

function useStudioState(samples: Sample[]) {
  const [sampleId, setSampleId] = useState(samples[0]?.id ?? null);
  const [compileResult, setCompileResult] = useState(EXAMPLE_COMPILE);
  const [trace, setTrace] = useState<Trace>(fixtures.trace);
  const [origin, setOrigin] = useState(EXAMPLE_ORIGIN);
  /** Index into trace.events shown by the Simulator. */
  const [step, setRawStep] = useState(0);
  /** Source location the editor should reveal (diagnostic or citation click). */
  const [focus, setFocus] = useState<SrcLoc | null>(null);
  const [busy, setBusy] = useState<Action | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextToastId = useRef(1);

  const sample = samples.find((s) => s.id === sampleId) ?? null;
  const lastStep = Math.max((trace.events?.length ?? 0) - 1, 0);
  const clampStep = (s: number) => Math.min(Math.max(s, 0), lastStep);

  const dismiss = useCallback((id: number) => setToasts((ts) => ts.filter((t) => t.id !== id)), []);
  const notify = useCallback(
    (text: string, tone: ToastTone = "info") => {
      const id = nextToastId.current++;
      // Replace an identical visible toast instead of stacking repeats.
      setToasts((ts) => [...ts.filter((t) => t.text !== text), { id, text, tone }].slice(-3));
      setTimeout(() => dismiss(id), TOAST_MS);
    },
    [dismiss],
  );

  async function runAction(action: Action) {
    if (busy) return;
    // EDGECASE needs an adapter mapping (samples/loancalc/mapping.json, task E-01) before it can call the API.
    if (action === "edgecase") return notify("EDGECASE needs a sample mapping (E-01). Showing the example run.", "warn");
    if (!sample) return notify("Pick a sample first.", "warn");
    setBusy(action);
    try {
      if (action === "compile") {
        setCompileResult(await api.compile({ source: sample.source }));
      } else {
        setTrace((await api.run({ source: sample.source })).trace);
        setRawStep(0);
      }
      setOrigin((o) => ({ ...o, [action]: "live" }));
    } catch (err) {
      notify(...describeFailure(action, err));
    } finally {
      setBusy(null);
    }
  }

  function selectSample(id: string) {
    // Results belong to the previous program: drop back to example data until the new one is compiled/run.
    setSampleId(id);
    setCompileResult(EXAMPLE_COMPILE);
    setTrace(fixtures.trace);
    setOrigin(EXAMPLE_ORIGIN);
    setRawStep(0);
    setFocus(null);
  }

  return {
    samples,
    sample,
    selectSample,
    compileResult,
    trace,
    edgecaseRun: fixtures.edgecaseRun,
    explanation: fixtures.explanation,
    origin,
    step,
    setStep: (s: number) => setRawStep(clampStep(s)),
    stepBy: (delta: number) => setRawStep((s) => clampStep(s + delta)),
    focus,
    setFocus,
    busy,
    runAction,
    toasts,
    notify,
    dismiss,
  };
}

type StudioState = ReturnType<typeof useStudioState>;
const StudioContext = createContext<StudioState | null>(null);

export function useStudio(): StudioState {
  const ctx = useContext(StudioContext);
  if (!ctx) throw new Error("useStudio must be used inside <StudioProvider>");
  return ctx;
}

export function StudioProvider({ samples, children }: { samples: Sample[]; children: ReactNode }) {
  return <StudioContext.Provider value={useStudioState(samples)}>{children}</StudioContext.Provider>;
}
