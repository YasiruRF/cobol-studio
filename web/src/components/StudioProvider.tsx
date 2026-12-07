"use client";
// Shared studio state. Panels (W-02..W-06) read and update it through useStudio().
// Starts on contract fixtures; actions replace data with live API results when the endpoint exists.
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { api, ApiCallError } from "@/lib/api";
import { fixtures } from "@/lib/fixtures";
import type { Sample } from "@/lib/samples";
import type { CompileResult, Discrepancy, EdgecaseRun, Explanation, SrcLoc, Trace } from "@/types/contracts";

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

function describeFailure(what: string, err: unknown): [string, ToastTone] {
  if (!(err instanceof ApiCallError)) return [`${what} failed: the API can't be reached.`, "error"];
  // 404/501 mean the route isn't built yet. Other statuses carry a contract ApiError message, unless the
  // request never got an answer (the dev proxy timed out or the API is down).
  if (err.status === 404 || err.status === 501) {
    return [`${what} isn't available from the API yet. Showing example data.`, "warn"];
  }
  return [`${what} failed: ${err.body?.message ?? `the API didn't answer (HTTP ${err.status}).`}`, "error"];
}

function useStudioState(samples: Sample[]) {
  const [sampleId, setSampleId] = useState(samples[0]?.id ?? null);
  const [compileResult, setCompileResult] = useState(EXAMPLE_COMPILE);
  const [trace, setTrace] = useState<Trace>(fixtures.trace);
  const [edgecaseRun, setEdgecaseRun] = useState<EdgecaseRun>(fixtures.edgecaseRun);
  const [explanation, setExplanation] = useState<Explanation | null>(fixtures.explanation);
  /** Discrepancy id being explained by Gemini. */
  const [explaining, setExplaining] = useState<string | null>(null);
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
    if (!sample) return notify("Pick a sample first.", "warn");
    if (action === "edgecase" && !sample.edgecase) {
      return notify(`${sample.id} has no EDGECASE mapping. Showing the example run.`, "warn");
    }
    setBusy(action);
    try {
      if (action === "compile") {
        setCompileResult(await api.compile({ source: sample.source }));
      } else if (action === "run") {
        setTrace((await api.run({ source: sample.source })).trace);
        setRawStep(0);
      } else if (sample.edgecase) {
        const run = await api.edgecaseRun(sample.edgecase);
        setEdgecaseRun(run);
        setExplanation(null); // the example explanation belongs to the example run
        const { matched, total } = run.summary;
        notify(`EDGECASE: ${matched} of ${total} cases match.`, matched === total ? "info" : "warn");
      }
      setOrigin((o) => ({ ...o, [action]: "live" }));
    } catch (err) {
      notify(...describeFailure(ACTION_LABEL[action], err));
    } finally {
      setBusy(null);
    }
  }

  /** Ask Gemini to explain one discrepancy of the live run. The verdict itself never comes from AI. */
  async function explain(d: Discrepancy) {
    if (!sample || explaining) return;
    if (origin.edgecase !== "live") return notify("Run EDGECASE first to explain a live discrepancy.", "warn");
    setExplaining(d.id);
    try {
      // The explainer grounds itself in the compiled program, so make sure the backend has seen it.
      let compiled = compileResult;
      if (origin.compile !== "live") {
        compiled = await api.compile({ source: sample.source });
        setCompileResult(compiled);
        setOrigin((o) => ({ ...o, compile: "live" }));
      }
      const programId = compiled.program?.program_id ?? sample.source.main.replace(/\.[^.]+$/, "").toUpperCase();
      setExplanation(
        await api.explain({ target_kind: "discrepancy", target_id: d.id, program_id: programId, run_id: edgecaseRun.run_id }),
      );
    } catch (err) {
      notify(...describeFailure("Gemini explanation", err));
    } finally {
      setExplaining(null);
    }
  }

  function selectSample(id: string) {
    // Results belong to the previous program: drop back to example data until the new one is compiled/run.
    setSampleId(id);
    setCompileResult(EXAMPLE_COMPILE);
    setTrace(fixtures.trace);
    setEdgecaseRun(fixtures.edgecaseRun);
    setExplanation(fixtures.explanation);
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
    edgecaseRun,
    explanation,
    explain,
    explaining,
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
