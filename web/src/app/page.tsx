// Studio shell. Each panel is a placeholder owned by a task in docs/tasks.md.
import { Panel } from "@/components/Panel";
import { fixtures } from "@/lib/fixtures";

export default function Home() {
  const { trace, edgecaseRun, explanation } = fixtures;
  return (
    <main className="grid h-screen grid-cols-[1.2fr_1fr] grid-rows-[auto_1fr_1fr] gap-3 bg-zinc-950 p-3">
      <header className="col-span-2 flex items-center gap-3">
        <h1 className="text-lg font-bold text-zinc-100">COBOL Studio</h1>
        <span className="text-xs text-zinc-500">scaffold: panels render contract fixtures</span>
      </header>
      <Panel title="Editor" owner="W-02">
        Monaco editor goes here (@monaco-editor/react installed).
      </Panel>
      <Panel title="Simulator" owner="W-03">
        {trace.events?.length ?? 0} trace events · outcome: {trace.outcome.status}
      </Panel>
      <Panel title="Visualiser" owner="W-04">
        Control-flow graph goes here (@xyflow/react installed).
      </Panel>
      <Panel title="EDGECASE" owner="W-05 / W-06">
        {edgecaseRun.summary.mismatched}/{edgecaseRun.summary.total} mismatched · AI: {explanation.summary}
      </Panel>
    </main>
  );
}
