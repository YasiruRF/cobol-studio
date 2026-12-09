"use client";
// Business-rule catalogue (W-04). Gemini proposes rules from the compiled program; a human accepts,
// edits or rejects each one, and the reviewed catalogue exports as Markdown. Shown in the AI colour,
// with an "unverified" badge when a rule's citations didn't check out.
import { useState } from "react";
import { CitationLink } from "@/components/ExplanationCard";
import { Icon } from "@/components/Icon";
import { describeFailure, isStale, useStudio } from "@/components/StudioProvider";
import { btn } from "@/components/styles";
import { api } from "@/lib/api";
import type { BusinessRule, RuleCatalogue as Catalogue } from "@/types/contracts";

type Status = NonNullable<BusinessRule["status"]>;
const STATUS_STYLE: Record<Status, string> = {
  proposed: "border border-dashed border-ai/60 text-ai",
  accepted: "bg-ok/15 text-ok",
  edited: "bg-accent/15 text-accent",
  rejected: "bg-danger/15 text-danger line-through",
};

export function toMarkdown(catalogue: Catalogue): string {
  const lines = [`# Business rules: ${catalogue.program_id}`, ""];
  for (const r of catalogue.rules ?? []) {
    const cites = r.citations.map((c) => (c.src ? `${c.src.file}:${c.src.line}` : c.step != null ? `step ${c.step + 1}` : c.ref)).join(", ");
    lines.push(`- **${r.status ?? "proposed"}** · ${r.paragraph}: ${r.statement}${cites ? ` (${cites})` : ""}`);
    if (r.reviewer_note) lines.push(`  - Note: ${r.reviewer_note}`);
    if (!(r.verified ?? false)) lines.push("  - Unverified: its citations didn't match the source.");
  }
  return lines.join("\n") + "\n";
}

function RuleRow({ rule, onChange }: { rule: BusinessRule; onChange: (r: BusinessRule) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const status = rule.status ?? "proposed";
  return (
    <li className="rounded border border-ai/25 bg-ai-surface/40 p-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className={`rounded px-1.5 text-2xs ${STATUS_STYLE[status]}`}>{status}</span>
        <span className="font-mono text-2xs text-fg-muted">{rule.paragraph}</span>
        {!(rule.verified ?? false) && (
          <span className="rounded bg-warn/15 px-1.5 text-2xs text-warn" title="Its citations didn't match the source">
            Unverified
          </span>
        )}
        {rule.citations.map((c, i) => (
          <CitationLink key={i} citation={c} />
        ))}
      </div>
      {draft === null ? (
        <p className="mt-1 text-xs">{rule.statement}</p>
      ) : (
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          aria-label="Edit rule statement"
          rows={2}
          className="mt-1 w-full rounded border border-line bg-canvas px-2 py-1 text-xs outline-none focus:border-accent"
        />
      )}
      <div className="mt-1.5 flex gap-1.5">
        {draft === null ? (
          <>
            <button type="button" className={btn.small} onClick={() => onChange({ ...rule, status: "accepted" })} disabled={status === "accepted"}>
              Accept
            </button>
            <button type="button" className={btn.small} onClick={() => setDraft(rule.statement)}>
              Edit
            </button>
            <button type="button" className={btn.small} onClick={() => onChange({ ...rule, status: "rejected" })} disabled={status === "rejected"}>
              Reject
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              className={btn.small}
              disabled={!draft.trim()}
              onClick={() => {
                onChange({ ...rule, statement: draft.trim(), status: "edited" });
                setDraft(null);
              }}
            >
              Save
            </button>
            <button type="button" className={btn.small} onClick={() => setDraft(null)}>
              Cancel
            </button>
          </>
        )}
      </div>
    </li>
  );
}

export function RuleCatalogue() {
  const { sample, ensureCompiled, notify } = useStudio();
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [loading, setLoading] = useState(false);

  async function propose() {
    if (!sample || loading) return;
    setLoading(true);
    try {
      setCatalogue(await api.rules({ program_id: await ensureCompiled() }));
    } catch (err) {
      if (!isStale(err)) notify(...describeFailure("Rule proposals", err));
    } finally {
      setLoading(false);
    }
  }

  const update = (rule: BusinessRule) =>
    setCatalogue((c) => c && { ...c, rules: (c.rules ?? []).map((r) => (r.id === rule.id ? rule : r)) });

  function exportMarkdown() {
    if (!catalogue) return;
    const url = URL.createObjectURL(new Blob([toMarkdown(catalogue)], { type: "text/markdown" }));
    Object.assign(document.createElement("a"), { href: url, download: `${catalogue.program_id}.rules.md` }).click();
    URL.revokeObjectURL(url);
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={propose} disabled={!sample || loading} className={`${btn.small} text-ai`}>
          <Icon name="sparkle" className={`size-3 ${loading ? "animate-pulse" : ""}`} />
          {loading ? "Proposing…" : catalogue ? "Propose again" : "Propose rules with Gemini"}
        </button>
        {catalogue && (catalogue.rules ?? []).length > 0 && (
          <button type="button" onClick={exportMarkdown} className={btn.small}>
            <Icon name="download" className="size-3" />
            Export Markdown
          </button>
        )}
      </div>
      {catalogue === null ? (
        <p className="mt-3 text-xs text-fg-muted">
          Gemini reads the compiled program and proposes plain-English business rules. You accept, edit or reject each one;
          nothing is trusted until a person has reviewed it.
        </p>
      ) : (catalogue.rules ?? []).length === 0 ? (
        <p className="mt-3 text-xs text-fg-muted">Gemini proposed no rules for {catalogue.program_id}.</p>
      ) : (
        <ul className="mt-3 space-y-2">
          {(catalogue.rules ?? []).map((r) => (
            <RuleRow key={r.id} rule={r} onChange={update} />
          ))}
        </ul>
      )}
    </div>
  );
}
