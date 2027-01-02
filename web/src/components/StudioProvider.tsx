"use client";
// Shared studio state. Panels (W-02..W-06) read and update it through useStudio().
// Starts on contract fixtures; actions replace data with live API results when the endpoint exists.
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { api, ApiCallError } from "@/lib/api";
import { fixtures } from "@/lib/fixtures";
import { buildSuite, checkSuite, downloadJson, type SuiteCheck } from "@/lib/regression";
import type { Sample } from "@/lib/samples";
import type {
  CompileResult,
  Diagnostic,
  Discrepancy,
  EdgecaseRun,
  Explanation,
  Program,
  RegressionSuite,
  RuleCatalogue,
  SrcLoc,
  Trace,
} from "@/types/contracts";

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

/** Thrown by `fresh` when a response arrives after the user switched samples; never shown. */
class StaleResponse extends Error {}

/** True when a request was abandoned because the user switched samples: show nothing. */
export const isStale = (err: unknown) => err instanceof StaleResponse;

export function describeFailure(what: string, err: unknown): [string, ToastTone] {
  if (!(err instanceof ApiCallError)) return [`${what} failed: the API can't be reached.`, "error"];
  // 404/501 mean the route isn't built yet. Other statuses carry a contract ApiError message, unless the
  // request never got an answer (the dev proxy timed out or the API is down).
  if (err.status === 404 || err.status === 501) {
    return [`${what} isn't available from the API yet. Showing example data.`, "warn"];
  }
  return [`${what} failed: ${err.body?.message ?? `the API didn't answer (HTTP ${err.status}).`}`, "error"];
}

/** COBOL field name (last part of the mapped cobol_path) for a JSON field, e.g. interest → INTEREST. */
function mappedLeaf(sample: Sample | null, jsonPath: string): string | null {
  const field = sample?.edgecase?.mapping.fields.find((f) => f.json_path === jsonPath);
  return field?.cobol_path.split(".").at(-1) ?? jsonPath.toUpperCase().replaceAll("_", "-");
}

function useStudioState(samples: Sample[]) {
  const [sampleId, setSampleId] = useState(samples[0]?.id ?? null);
  /** Editor changes on top of the sample's files, and whether they changed since the last compile. */
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState(false);
  const [compileResult, setCompileResult] = useState(EXAMPLE_COMPILE);
  const [trace, setTrace] = useState<Trace>(fixtures.trace);
  /** Program IR matching `trace` (may differ from `compileResult.program` after an edited EDGECASE drill-down). */
  const [traceProgram, setTraceProgram] = useState<Program | null>(fixtures.program);
  const [edgecaseRun, setEdgecaseRun] = useState<EdgecaseRun>(fixtures.edgecaseRun);
  const [explanation, setExplanation] = useState<Explanation | null>(fixtures.explanation);
  /** Discrepancy id being explained by Gemini. */
  const [explaining, setExplaining] = useState<string | null>(null);
  /** Regression suite saved from a live run, and how the latest re-run did against it. */
  const [suite, setSuite] = useState<RegressionSuite | null>(null);
  const [suiteCheck, setSuiteCheck] = useState<SuiteCheck | null>(null);
  /** Reviewed business-rule catalogue (lifted so switching Visualiser tabs preserves human edits). */
  const [ruleCatalogue, setRuleCatalogue] = useState<RuleCatalogue | null>(null);
  /** Editable stdin lines sent on Run (defaults to the active sample's stdin.json). */
  const [customStdin, setCustomStdin] = useState<string>(samples[0]?.stdin.join("\n") ?? "");
  /** Discrepancy opened in the drill-down (its case details and, when there is one, its COBOL trace). */
  const [selected, setSelected] = useState<string | null>(null);
  const [origin, setOrigin] = useState(EXAMPLE_ORIGIN);
  /** Index into trace.events shown by the Simulator. */
  const [step, setRawStep] = useState(0);
  /** Source location the editor should reveal (diagnostic or citation click). */
  const [focus, setFocus] = useState<SrcLoc | null>(null);
  const [busy, setBusy] = useState<Action | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  /** First-visit welcome or guided tour (components/Onboarding.tsx); null when neither is open. */
  const [guide, setGuide] = useState<"welcome" | "tour" | null>(null);
  const editRev = useRef(0); // bumped on every edit, so a compile only clears `dirty` for the text it sent
  const nextToastId = useRef(1);
  /** Bumped on every sample switch: a response that comes back for an older sample is dropped (#42). */
  const generation = useRef(0);
  /** Return `value`, or throw StaleResponse if the sample changed since `gen` was taken. */
  function fresh<T>(gen: number, value: T): T {
    if (generation.current !== gen) throw new StaleResponse();
    return value;
  }

  const sample = samples.find((s) => s.id === sampleId) ?? null;
  const source = sample && { ...sample.source, files: { ...sample.source.files, ...edits } };
  /** The editor differs from the sample file. EDGECASE only runs the sample file, never the edits. */
  const edited = !!sample && Object.entries(edits).some(([file, text]) => sample.source.files[file] !== text);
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
    if (!sample || !source) return notify("Pick a sample first.", "warn");
    if (action === "edgecase" && !sample.edgecase) {
      return notify(`${sample.id} has no EDGECASE mapping. Showing the example run.`, "warn");
    }
    const gen = generation.current;
    setBusy(action);
    try {
      if (action === "compile") {
        const rev = editRev.current;
        setCompileResult(fresh(gen, await api.compile({ source })));
        if (editRev.current === rev) setDirty(false);
      } else if (action === "run") {
        const stdinLines = customStdin === "" ? [] : customStdin.split("\n");
        if (origin.compile === "live" && !dirty && !compileResult.ok) {
          notify("Fix the compile errors before running.", "warn");
          return;
        }
        const compiled = origin.compile !== "live" || dirty ? await compileFor(gen) : compileResult;
        if (!compiled.ok || !compiled.program) {
          notify("Fix the compile errors before running.", "warn");
          return;
        }
        setTrace(fresh(gen, await api.run({ source, stdin: stdinLines })).trace);
        setTraceProgram(compiled.program);
        setRawStep(0);
      } else if (sample.edgecase) {
        const { matched, total } = (await fetchEdgecase(gen, sample.edgecase)).summary;
        notify(`EDGECASE: ${matched} of ${total} cases match.${edited ? " Your COBOL edits were not tested." : ""}`, matched === total ? "info" : "warn");
      }
      setOrigin((o) => ({ ...o, [action]: "live" }));
    } catch (err) {
      if (action === "run" && err instanceof ApiCallError && err.body?.code === "COMPILE_FAILED") {
        setCompileResult({ ok: false, program: null, diagnostics: err.body.diagnostics ?? [] });
        setOrigin((o) => ({ ...o, compile: "live" }));
      }
      if (!(err instanceof StaleResponse)) notify(...describeFailure(ACTION_LABEL[action], err));
    } finally {
      if (generation.current === gen) setBusy(null);
    }
  }

  async function fetchEdgecase(gen: number, req: NonNullable<Sample["edgecase"]>) {
    const run = fresh(gen, await api.edgecaseRun(req));
    setEdgecaseRun(run);
    setExplanation(null); // an older explanation belongs to an older run
    setSelected(null);
    return run;
  }

  /** Save every case of the live run, with the reference outputs as expected values, and download it. */
  function saveRegression() {
    if (!sample?.edgecase) return;
    if (origin.edgecase !== "live") return notify("Run EDGECASE first to save its cases as a regression suite.", "warn");
    const name = `${sample.source.main.replace(/\.[^.]+$/, "")}-${edgecaseRun.run_id}`;
    const saved = buildSuite(edgecaseRun, sample.edgecase.mapping, name);
    setSuite(saved);
    setSuiteCheck(null);
    downloadJson(`${name}.regression.json`, saved);
    notify(`Saved ${saved.cases.length} cases as regression suite ${name}.`);
  }

  /** Repeat the run the suite came from (same seed, same case ids) and report the saved cases' verdicts. */
  async function rerunSuite() {
    if (busy || !sample?.edgecase || !suite) return;
    const gen = generation.current;
    setBusy("edgecase");
    try {
      const check = checkSuite(suite, await fetchEdgecase(gen, sample.edgecase));
      setSuiteCheck(check);
      setOrigin((o) => ({ ...o, edgecase: "live" }));
      const missing = check.missing.length ? ` ${check.missing.length} saved cases weren't generated.` : "";
      notify(
        `Regression: ${check.matched} of ${check.total} saved cases match.${missing}`,
        check.failing.length || check.missing.length ? "warn" : "info",
      );
    } catch (err) {
      if (!(err instanceof StaleResponse)) notify(...describeFailure("Regression re-run", err));
    } finally {
      if (generation.current === gen) setBusy(null);
    }
  }

  /** Run one user-entered custom case against reference and candidate. */
  async function runCustomCase(inputs: Record<string, string | null>) {
    if (busy || !sample?.edgecase) return;
    const gen = generation.current;
    setBusy("edgecase");
    try {
      const run = fresh(gen, await api.edgecaseCustom({ ...sample.edgecase, inputs }));
      setEdgecaseRun(run);
      setExplanation(null);
      setSelected(run.results[0]?.discrepancies?.[0]?.id ?? null);
      setOrigin((o) => ({ ...o, edgecase: "live" }));
      const { matched, total } = run.summary;
      notify(
        `Custom case: ${matched} of ${total} match.${edited ? " Your COBOL edits were not tested." : ""}`,
        matched === total ? "info" : "warn",
      );
    } catch (err) {
      if (!(err instanceof StaleResponse)) notify(...describeFailure("Custom test case", err));
    } finally {
      if (generation.current === gen) setBusy(null);
    }
  }

  /** Open a discrepancy: select it and move the Simulator to where its COBOL trace writes that field. */
  async function drillDown(d: Discrepancy) {
    setSelected(d.id);
    const leaf = mappedLeaf(sample, d.field);
    if (origin.edgecase === "live") {
      const testCase = edgecaseRun.cases.find((c) => c.id === d.case_id);
      if (!source || !sample?.edgecase || !testCase) {
        return notify(`Case ${d.case_id} has no input data to trace.`, "warn");
      }
      const gen = generation.current;
      try {
        const traced = edited ? await compileOriginal(gen, sample) : await compileFor(gen);
        // The run tested the sample file, so trace that one: edits would show a different calculation.
        const res = fresh(gen, await api.edgecaseCaseTrace({ source: sample.source, mapping: sample.edgecase.mapping, inputs: testCase.inputs }));
        if (edited) setDirty(true); // the backend now holds the sample file, not the edits
        setTrace(res.trace);
        setTraceProgram(traced.program ?? null);
        setOrigin((o) => ({ ...o, run: "live" }));
        const events = res.trace.events ?? [];
        const last = events.findLastIndex((e) => (e.changes ?? []).some((c) => leaf && (c.name === leaf || c.name.endsWith(`-${leaf}`))));
        setRawStep(Math.max(last, 0));
        notify(`Loaded live COBOL trace for ${d.case_id} at step ${Math.max(last, 0) + 1}.`);
      } catch (err) {
        if (!(err instanceof StaleResponse)) notify(...describeFailure("Case trace", err));
      }
      return;
    }
    setTrace(fixtures.trace);
    setTraceProgram(fixtures.program);
    setOrigin((o) => ({ ...o, run: "example" }));
    const events = fixtures.trace.events ?? [];
    const last = events.findLastIndex((e) => (e.changes ?? []).some((c) => leaf && (c.name === leaf || c.name.endsWith(`-${leaf}`))));
    setRawStep(Math.max(last, 0));
  }

  /** A failed compile is registered under the main file's stem (backend routes_core.compile_source). */
  const programIdOf = (compiled: CompileResult, main: string) =>
    compiled.program?.program_id ?? main.replace(/\.[^.]+$/, "").toUpperCase();

  /** The AI routes ground themselves in the compiled program, so make sure the backend has seen it. */
  async function compileFor(gen: number): Promise<CompileResult> {
    if (!source) throw new Error("no sample selected");
    let compiled = compileResult;
    if (origin.compile !== "live" || dirty) {
      const rev = editRev.current;
      compiled = fresh(gen, await api.compile({ source }));
      setCompileResult(compiled);
      if (editRev.current === rev) setDirty(false);
      setOrigin((o) => ({ ...o, compile: "live" }));
    }
    return compiled;
  }

  /** Make the backend hold the sample file, which is what EDGECASE ran, instead of the edited text. */
  async function compileOriginal(gen: number, original: Sample): Promise<CompileResult> {
    const compiled = fresh(gen, await api.compile({ source: original.source }));
    setDirty(true); // so the next action that needs the edits compiles them again
    return compiled;
  }

  /** Ask Gemini to explain one discrepancy of the live run. The verdict itself never comes from AI. */
  async function explain(d: Discrepancy) {
    if (!sample || !source || explaining) return;
    if (origin.edgecase !== "live") return notify("Run EDGECASE first to explain a live discrepancy.", "warn");
    const gen = generation.current;
    setExplaining(d.id);
    try {
      const compiled = edited ? await compileOriginal(gen, sample) : await compileFor(gen);
      const programId = programIdOf(compiled, edited ? sample.source.main : source.main);
      const request = { target_kind: "discrepancy" as const, target_id: d.id, program_id: programId, run_id: edgecaseRun.run_id };
      setExplanation(fresh(gen, await api.explain(request)));
    } catch (err) {
      if (!(err instanceof StaleResponse)) notify(...describeFailure("Gemini explanation", err));
    } finally {
      if (generation.current === gen) setExplaining(null);
    }
  }

  /** Ask Gemini what a compiler diagnostic means and how to fix it (target id CODE:line). */
  async function explainDiagnostic(d: Diagnostic) {
    if (!sample || !source || explaining) return;
    if (origin.compile !== "live") return notify("Compile first to explain a live diagnostic.", "warn");
    const id = d.src ? `${d.code}:${d.src.line}` : d.code;
    const gen = generation.current;
    setExplaining(id);
    try {
      const programId = programIdOf(await compileFor(gen), source.main);
      setExplanation(fresh(gen, await api.explain({ target_kind: "diagnostic", target_id: id, program_id: programId })));
    } catch (err) {
      if (!(err instanceof StaleResponse)) notify(...describeFailure("Gemini explanation", err));
    } finally {
      if (generation.current === gen) setExplaining(null);
    }
  }

  function setFileText(file: string, text: string) {
    setEdits((e) => ({ ...e, [file]: text }));
    editRev.current += 1;
    setDirty(true);
  }

  function selectSample(id: string) {
    // Results belong to the previous program: drop back to example data until the new one is compiled/run.
    // Requests still in flight for the old sample are dropped when they settle (see `fresh`).
    generation.current += 1;
    setBusy(null);
    setExplaining(null);
    setSampleId(id);
    setEdits({});
    setDirty(false);
    setCompileResult(EXAMPLE_COMPILE);
    setTrace(fixtures.trace);
    setTraceProgram(fixtures.program);
    setEdgecaseRun(fixtures.edgecaseRun);
    setExplanation(fixtures.explanation);
    setSuite(null);
    setSuiteCheck(null);
    setRuleCatalogue(null);
    setCustomStdin(samples.find((s) => s.id === id)?.stdin.join("\n") ?? "");
    setSelected(null);
    setOrigin(EXAMPLE_ORIGIN);
    setRawStep(0);
    setFocus(null);
  }

  return {
    samples,
    sample,
    source,
    setFileText,
    dirty,
    edited,
    selectSample,
    compileResult,
    trace,
    traceProgram,
    edgecaseRun,
    explanation,
    explain,
    explaining,
    explainDiagnostic,
    suite,
    suiteCheck,
    saveRegression,
    rerunSuite,
    runCustomCase,
    ruleCatalogue,
    setRuleCatalogue,
    customStdin,
    setCustomStdin,
    selected,
    drillDown,
    ensureCompiled: async () => {
      if (!source) throw new Error("no sample selected");
      return programIdOf(await compileFor(generation.current), source.main);
    },
    origin,
    step,
    setStep: (s: number) => setRawStep(clampStep(s)),
    stepBy: (delta: number) => setRawStep((s) => clampStep(s + delta)),
    focus,
    setFocus,
    busy,
    runAction,
    toasts,
    guide,
    setGuide,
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
