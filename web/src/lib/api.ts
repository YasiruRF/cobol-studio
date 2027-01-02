// Typed API client. Request/response types come ONLY from the generated contracts.
// Owner: Member 3. Endpoints are listed in backend/cobolstudio/contracts/api.py.
import type {
  ApiError,
  CompileRequest,
  CompileResult,
  EdgecaseRun,
  EdgecaseRunRequest,
  ExplainRequest,
  Explanation,
  Health,
  LayoutRequest,
  LayoutResponse,
  Mapping,
  RuleCatalogue,
  RulesRequest,
  RunRequest,
  RunResponse,
  SourceBundle,
} from "@/types/contracts";

export interface CaseTraceRequest {
  source: SourceBundle;
  mapping: Mapping;
  inputs: Record<string, string | null>;
  step_limit?: number;
}

export interface CustomEdgecaseRequest extends EdgecaseRunRequest {
  inputs: Record<string, string | null>;
}

export class ApiCallError extends Error {
  constructor(
    public status: number,
    public body: ApiError | null,
  ) {
    super(body?.message ?? `API error ${status}`);
  }
}

/** One id per page load: the backend keeps each visitor's compiled programs, traces and runs apart by it. */
const SESSION = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json", "X-Studio-Session": SESSION },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    throw new ApiCallError(res.status, (await res.json().catch(() => null)) as ApiError | null);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => call<Health>("/health"),
  compile: (req: CompileRequest) => call<CompileResult>("/compile", req),
  run: (req: RunRequest) => call<RunResponse>("/run", req),
  layout: (req: LayoutRequest) => call<LayoutResponse>("/layout", req),
  edgecaseRun: (req: EdgecaseRunRequest) => call<EdgecaseRun>("/edgecase/run", req),
  edgecaseCaseTrace: (req: CaseTraceRequest) => call<RunResponse>("/edgecase/case-trace", req),
  edgecaseCustom: (req: CustomEdgecaseRequest) => call<EdgecaseRun>("/edgecase/custom", req),
  explain: (req: ExplainRequest) => call<Explanation>("/ai/explain", req),
  rules: (req: RulesRequest) => call<RuleCatalogue>("/ai/rules", req),
};
