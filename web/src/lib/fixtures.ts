// Contract examples for building UI before the backend is ready.
// Source: contracts/examples (validated by backend tests, so they always match the contracts).
import type { EdgecaseRun, Explanation, Program, RecordLayout, Trace } from "@/types/contracts";
import explanation from "../../../contracts/examples/ai.explanation.json";
import edgecaseRun from "../../../contracts/examples/edgecase.run.json";
import program from "../../../contracts/examples/ir.program.json";
import layout from "../../../contracts/examples/layout.record.json";
import trace from "../../../contracts/examples/trace.run.json";

export const fixtures = {
  program: program as unknown as Program,
  layout: layout as unknown as RecordLayout,
  trace: trace as unknown as Trace,
  edgecaseRun: edgecaseRun as unknown as EdgecaseRun,
  explanation: explanation as unknown as Explanation,
};
