// W-05 regression suites, built in the browser. The API has no regression route yet, so "Save as
// Regression" turns a run into a contract RegressionSuite (downloaded as JSON) and "Re-run Suite"
// repeats the same EDGECASE request (same seed, so the same case ids) and reads the API's verdicts
// for the saved cases. Pass/fail always comes from the API's comparator, never from this file.
import type { EdgecaseRun, Mapping, RegressionSuite } from "@/types/contracts";

export interface SuiteCheck {
  /** Saved cases the new run still produced. */
  total: number;
  matched: number;
  /** Saved case ids that no longer match (mismatch or error). */
  failing: string[];
  /** Saved case ids the new run didn't produce (generator changed). */
  missing: string[];
}

/** Every case of the run, with the reference implementation's outputs as the expected values. */
export function buildSuite(run: EdgecaseRun, mapping: Mapping, name: string): RegressionSuite {
  const expected: RegressionSuite["expected"] = {};
  for (const r of run.results) {
    if (r.reference.status === "ok" && r.reference.outputs) expected[r.case_id] = r.reference.outputs;
  }
  return {
    name,
    mapping,
    cases: run.cases.map((c) => ({ ...c, origin: "regression" })),
    expected,
  };
}

export function checkSuite(suite: RegressionSuite, run: EdgecaseRun): SuiteCheck {
  const verdicts = new Map(run.results.map((r) => [r.case_id, r.verdict]));
  const check: SuiteCheck = { total: 0, matched: 0, failing: [], missing: [] };
  for (const c of suite.cases) {
    const verdict = verdicts.get(c.id);
    if (verdict === undefined) {
      check.missing.push(c.id);
      continue;
    }
    check.total++;
    if (verdict === "match") check.matched++;
    else check.failing.push(c.id);
  }
  return check;
}

export function downloadJson(filename: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}
