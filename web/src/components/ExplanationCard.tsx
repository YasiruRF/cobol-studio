"use client";
// Gemini output. Styled in the AI colour so it never looks like a deterministic result.
// Every claim shows fact/interpretation and, when its citations didn't check out, an "unverified" badge.
import { Icon } from "@/components/Icon";
import { useStudio } from "@/components/StudioProvider";
import type { Citation, Claim, Explanation } from "@/types/contracts";

const AGENT_LABEL: Record<Explanation["agent"], string> = {
  code_analyst: "Code Analyst",
  failure_analyst: "Failure Analyst",
};

export function CitationLink({ citation }: { citation: Citation }) {
  const { setFocus, setStep } = useStudio();
  const base = "rounded px-1 font-mono text-2xs tabular-nums";

  if (citation.kind === "source" && citation.src) {
    const { src } = citation;
    return (
      <button type="button" onClick={() => setFocus(src)} className={`${base} text-ai underline-offset-2 hover:underline`}>
        {src.file}:{src.line}
      </button>
    );
  }
  if (citation.kind === "trace" && citation.step != null) {
    const step = citation.step;
    return (
      <button type="button" onClick={() => setStep(step)} className={`${base} text-ai underline-offset-2 hover:underline`}>
        step {step + 1}
      </button>
    );
  }
  return <span className={`${base} text-fg-muted`}>{citation.ref ?? citation.kind}</span>;
}

function ClaimRow({ claim }: { claim: Claim }) {
  const isFact = claim.kind === "fact";
  return (
    <li className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-1.5">
        <span
          className={`rounded px-1.5 text-2xs ${isFact ? "bg-fg/10 text-fg-strong" : "border border-dashed border-ai/60 text-ai"}`}
        >
          {isFact ? "Fact" : "Interpretation"}
        </span>
        {!(claim.verified ?? false) && (
          <span className="rounded bg-warn/15 px-1.5 text-2xs text-warn" title="Its citations didn't match the source or trace">
            Unverified
          </span>
        )}
        {(claim.citations ?? []).map((c, i) => (
          <CitationLink key={i} citation={c} />
        ))}
      </div>
      <p className={`text-xs ${isFact ? "text-fg" : "italic text-fg"}`}>{claim.text}</p>
    </li>
  );
}

export function ExplanationCard({ explanation }: { explanation: Explanation }) {
  return (
    <article aria-label="Gemini explanation" className="rounded border border-ai/30 border-l-2 border-l-ai bg-ai-surface/60 p-3">
      <header className="flex items-center gap-2">
        <span className="flex items-center gap-1 rounded bg-ai/15 px-1.5 py-0.5 text-2xs font-medium text-ai">
          <Icon name="sparkle" className="size-3" />
          Gemini
        </span>
        <span className="text-2xs text-fg-muted">{AGENT_LABEL[explanation.agent]}</span>
      </header>

      <p className="mt-2 text-sm text-fg-strong">{explanation.summary}</p>

      <ul className="mt-2 space-y-2">
        {explanation.claims.map((c, i) => (
          <ClaimRow key={i} claim={c} />
        ))}
      </ul>

      {explanation.suggested_fix && (
        <div className="mt-3">
          <div className="text-2xs text-fg-muted">Suggested fix</div>
          <p className="mt-1 rounded bg-canvas/60 px-2 py-1.5 font-mono text-xs">{explanation.suggested_fix}</p>
        </div>
      )}

      <footer className="mt-2 text-2xs text-fg-muted">
        AI-generated · checked against source and trace, never used for pass/fail
      </footer>
    </article>
  );
}
