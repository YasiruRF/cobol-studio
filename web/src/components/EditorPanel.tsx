"use client";
// Monaco COBOL editor (W-02): syntax highlighting, squiggles from CompileResult.diagnostics, the line the
// Simulator is at, and jumps to diagnostic / citation lines. Edits feed the next Compile and Run.
// Monaco loads from its CDN; until it has loaded (or if it can't), the plain read-only view shows instead.
import Editor, { type Monaco, type OnMount } from "@monaco-editor/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ExplanationCard } from "@/components/ExplanationCard";
import { Icon } from "@/components/Icon";
import { OriginBadge, Panel } from "@/components/Panel";
import { useStudio } from "@/components/StudioProvider";
import { COBOL_THEME, registerCobol } from "@/lib/cobol-language";
import type { Diagnostic } from "@/types/contracts";

type CodeEditor = Parameters<OnMount>[0];

const NO_DIAGNOSTICS: Diagnostic[] = [];
const MARK: Record<Diagnostic["severity"], string> = { error: "bg-danger", warning: "bg-warn", info: "bg-accent" };

/** Read-only fallback while Monaco loads. */
function PlainSource({ text, runLine }: { text: string; runLine: number | null }) {
  return (
    <pre className="h-full overflow-auto font-mono text-xs leading-5">
      {text.split("\n").map((line, i) => (
        <div key={i} className={`flex ${runLine === i + 1 ? "bg-warn/10" : ""}`}>
          <span className="w-10 shrink-0 select-none pr-3 text-right text-fg-muted tabular-nums">{i + 1}</span>
          <span className="whitespace-pre">{line}</span>
        </div>
      ))}
    </pre>
  );
}

export function EditorPanel() {
  const { sample, source, setFileText, dirty, focus, setFocus, trace, step, compileResult, origin, explanation, explaining, explainDiagnostic } =
    useStudio();
  const editorRef = useRef<CodeEditor | null>(null);
  const monacoRef = useRef<Monaco | null>(null);
  const decorations = useRef<ReturnType<CodeEditor["createDecorationsCollection"]> | null>(null);
  const [mounted, setMounted] = useState(false);
  const [activeTab, setActiveTab] = useState<{ id: string; focusRef: typeof focus } | null>(null);
  const main = source?.main;
  const cobolFiles = useMemo(() => (source ? Object.keys(source.files) : []), [source]);
  const tabs: { id: string; label: string; language: "cobol" | "python"; readOnly: boolean; text: string }[] = [
    ...cobolFiles.map((f) => ({
      id: f,
      label: f === main && dirty ? `${f} •` : f,
      language: "cobol" as const,
      readOnly: false,
      text: source?.files[f] ?? "",
    })),
    ...(sample?.portName && sample?.portCode
      ? [{ id: sample.portName, label: `${sample.portName} (port)`, language: "python" as const, readOnly: true, text: sample.portCode }]
      : []),
    ...(sample?.fixedPortName && sample?.fixedPortCode
      ? [{ id: sample.fixedPortName, label: `${sample.fixedPortName} (fixed)`, language: "python" as const, readOnly: true, text: sample.fixedPortCode }]
      : []),
  ];
  const preferredId =
    focus && cobolFiles.includes(focus.file) && activeTab?.focusRef !== focus
      ? focus.file
      : activeTab?.id;
  const currentTab = tabs.find((t) => t.id === preferredId) ?? tabs[0] ?? null;
  const isCobolTab = currentTab?.language === "cobol";
  const text = currentTab?.text ?? "";
  const current = trace.events?.[step]?.src;
  const runLine = current && current.file === currentTab?.id ? current.line : null;
  const focusLine = focus && focus.file === currentTab?.id ? focus.line : null;
  const diagnostics = compileResult.diagnostics ?? NO_DIAGNOSTICS;
  const explained = explanation?.target_kind === "diagnostic" ? explanation : null;

  // Squiggles for this file's diagnostics.
  useEffect(() => {
    const model = editorRef.current?.getModel();
    const monaco = monacoRef.current;
    if (!mounted || !model || !monaco) return;
    if (!isCobolTab) {
      monaco.editor.setModelMarkers(model, "cobolstudio", []);
      return;
    }
    const severity = { error: monaco.MarkerSeverity.Error, warning: monaco.MarkerSeverity.Warning, info: monaco.MarkerSeverity.Info };
    monaco.editor.setModelMarkers(
      model,
      "cobolstudio",
      diagnostics
        .filter((d) => d.src && d.src.file === currentTab?.id)
        .map((d) => {
          const line = Math.min(d.src!.line, model.getLineCount());
          return {
            severity: severity[d.severity],
            message: `${d.code}: ${d.message}${d.hint ? `\n${d.hint}` : ""}`,
            startLineNumber: line,
            startColumn: d.src!.col ?? 1,
            endLineNumber: line,
            endColumn: model.getLineMaxColumn(line),
          };
        }),
    );
  }, [mounted, diagnostics, currentTab?.id, isCobolTab, sample?.id]);

  // Simulator line and the last diagnostic / citation the user jumped to.
  useEffect(() => {
    const editor = editorRef.current;
    if (!mounted || !editor) return;
    const whole = (line: number, className: string, linesDecorationsClassName?: string) => ({
      range: { startLineNumber: line, startColumn: 1, endLineNumber: line, endColumn: 1 },
      options: { isWholeLine: true, className, linesDecorationsClassName },
    });
    decorations.current ??= editor.createDecorationsCollection();
    decorations.current.set([
      ...(runLine ? [whole(runLine, "cs-run-line", "cs-run-gutter")] : []),
      ...(focusLine && focusLine !== runLine ? [whole(focusLine, "cs-focus-line")] : []),
    ]);
    const reveal = focusLine ?? runLine;
    if (reveal) editor.revealLineInCenterIfOutsideViewport(reveal);
  }, [mounted, runLine, focusLine, sample?.id]);

  // A diagnostic or citation click also puts the cursor at its column.
  useEffect(() => {
    const editor = editorRef.current;
    if (!mounted || !editor || !focus || focus.file !== currentTab?.id) return;
    editor.setPosition({ lineNumber: focus.line, column: focus.col ?? 1 });
    editor.focus();
  }, [mounted, focus, currentTab?.id]);

  return (
    <Panel
      title={main ? `${main}${dirty ? " •" : ""}` : "Editor"}
      hint="The original COBOL program & Python rewrite"
      badge={<OriginBadge live={origin.compile === "live"} />}
    >
      {sample && currentTab ? (
        <div className="flex h-full flex-col">
          {tabs.length > 1 && (
            <div role="tablist" aria-label="Source files" className="mb-1.5 flex shrink-0 gap-1 overflow-x-auto text-2xs">
              {tabs.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={currentTab.id === t.id}
                  onClick={() => setActiveTab({ id: t.id, focusRef: focus })}
                  className={`shrink-0 rounded px-2 py-0.5 font-mono ${
                    currentTab.id === t.id
                      ? t.readOnly
                        ? "bg-accent/15 text-accent"
                        : "bg-surface-raised text-fg-strong"
                      : "text-fg-muted hover:text-fg"
                  }`}
                >
                  {t.label}
                  {t.readOnly && <span className="ml-1 font-sans opacity-70">read-only</span>}
                </button>
              ))}
            </div>
          )}
          <div className="min-h-40 flex-1 overflow-hidden rounded border border-line">
            <Editor
              path={`${sample.id}:${currentTab.id}`}
              value={text}
              language={currentTab.language}
              theme={COBOL_THEME}
              height="100%"
              loading={<PlainSource text={text} runLine={runLine} />}
              beforeMount={registerCobol}
              onMount={(editor, monaco) => {
                editorRef.current = editor;
                monacoRef.current = monaco;
                decorations.current = null;
                setMounted(true);
              }}
              onChange={(v) => {
                if (!currentTab.readOnly) setFileText(currentTab.id, v ?? "");
              }}
              options={{
                fontFamily: "var(--font-code-mono), ui-monospace, monospace",
                fontSize: 12,
                lineHeight: 20,
                readOnly: currentTab.readOnly,
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                automaticLayout: true,
                renderLineHighlight: "none",
                tabSize: 4,
              }}
            />
          </div>

          <div className="mt-2 max-h-48 shrink-0 overflow-auto border-t border-line pt-2">
            {diagnostics.length === 0 ? (
              <p className="text-xs text-fg-muted">No diagnostics</p>
            ) : (
              <ul className="space-y-0.5 text-xs">
                {diagnostics.map((d, i) => {
                  const id = d.src ? `${d.code}:${d.src.line}` : d.code;
                  return (
                    <li key={`${id}-${i}`} className="flex items-start gap-1">
                      <button
                        type="button"
                        onClick={() => d.src && setFocus(d.src)}
                        className="flex min-w-0 flex-1 items-start gap-2 rounded px-1 py-0.5 text-left hover:bg-surface-raised"
                      >
                        <span className={`mt-1.5 size-1.5 shrink-0 rounded-full ${MARK[d.severity]}`} aria-hidden />
                        <span className="font-mono text-fg-muted">{d.code}</span>
                        <span className="flex-1">{d.message}</span>
                        {d.src && <span className="font-mono text-fg-muted tabular-nums">{d.src.line}</span>}
                      </button>
                      {d.severity === "error" && (
                        <button
                          type="button"
                          onClick={() => void explainDiagnostic(d)}
                          disabled={explaining !== null}
                          aria-busy={explaining === id}
                          title="Ask Gemini what this error means and how to fix it"
                          className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-2xs text-ai hover:bg-ai-surface disabled:opacity-50"
                        >
                          <Icon name="sparkle" className={`size-3 ${explaining === id ? "animate-pulse" : ""}`} />
                          {explaining === id ? "Explaining…" : "Explain error"}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            {explained && (
              <div className="mt-2">
                <ExplanationCard explanation={explained} />
              </div>
            )}
          </div>
        </div>
      ) : (
        <p className="text-fg-muted">Add a program under samples/ to load it here.</p>
      )}
    </Panel>
  );
}
