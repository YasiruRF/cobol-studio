# COBOL Studio: DevFest AI Kasthiram 2026 submission

Answers for the submission portal (<https://hack.devfest.lk/submit/>), one section per template section, in the portal's order. Copy each answer into its field.
Items marked **TODO (team)** need a link or proof that only the team can add.

---

## Overview *(Presentation and clarity · 10%)*

**Project name:** COBOL Studio

**One-line pitch:** COBOL Studio lets a junior engineer compile, run, watch and understand legacy COBOL, then prove where a modern rewrite gets the numbers wrong. Gemini explains; deterministic engines decide what is true.

**Track:** Track 4: Future of Work

---

## Problem and impact *(Impact and fit to the theme · 25%)*

### The problem and who it affects

COBOL still runs the systems that move the world's money. Reuters (2017) estimates that **$3 trillion of commerce flows through COBOL every day**, that **220 billion lines** are still in use, and that COBOL sits behind **43% of banking systems** and **95% of ATM swipes**. Banks, insurers and governments depend on it, in Sri Lanka and everywhere else.

The people who wrote that code are retiring, and very few new engineers learn COBOL. In April 2020, as the pandemic hit, New Jersey's governor publicly appealed for COBOL programmers just to keep unemployment payments running. Organisations respond by rewriting COBOL in modern languages, and those rewrites **fail silently**. The new system looks right, but it rounds, truncates or signs money differently, and the cents add up across millions of accounts.

The people affected are the **junior and mid-level engineers who inherit legacy systems**, and the banks, insurers and public offices that employ them. These engineers cannot safely understand the old code. Proving a replacement is correct takes days of manual testing by a scarce expert.

### Impact in your track (Future of Work)

COBOL Studio turns work that needs a retiring expert into work a junior engineer can do, with proof. All of this is shown in the demo video:

| Busywork today | With COBOL Studio |
|---|---|
| Ask a senior to decode a compiler error | Gemini explains it in plain English, citing the exact lines, in seconds |
| Trace a program by hand to see what it does to packed-decimal money | Step through it and watch every variable, down to the COMP-3 bytes |
| Business rules live in one person's head | Gemini proposes rules linked to source lines; a human accepts or rejects them into a catalogue |
| Write and run test cases for the rewrite by hand (days) | EDGECASE runs 50 boundary cases against the real COBOL and the rewrite **in about 6 seconds** and classifies every difference |
| Work out why a case failed | Gemini's Failure Analyst explains the root cause and suggests a fix, citing source and trace |
| Make sure the bug never returns | One click saves the cases as a regression suite |

**Measured in the demo** (live deployment, `samples/loancalc`): 50 generated cases, 36 matched and **14 mismatches found automatically across 4 discrepancy classes** (ROUNDING, TRUNCATION, SIGN, PRECISION) in a Python port that looks correct.

---

## Solution and Google AI *(Use of Google AI and technical depth · 25%)*

### What you built

A web studio with four connected tools for legacy COBOL:

1. **Editor + compiler**: our own COBOL front end (preprocessor, lexer, parser, semantic analysis) lowers programs to a typed **COBOL-IR**, with stable diagnostic codes.
2. **Simulator**: our own IR interpreter, using `decimal.Decimal` and byte-exact DISPLAY / COMP / COMP-3 storage. It records a trace you can step through, rewind and inspect down to raw bytes.
3. **Visualiser**: the control-flow graph (paragraphs and basic blocks), the data layout, and a **business-rule catalogue** proposed by Gemini and reviewed by a human.
4. **EDGECASE**: differential testing. It lints the field mapping (e.g. COMP-3 read as a float), generates boundary cases, runs the original COBOL in **GnuCOBOL** and the modern port side by side, classifies every difference, and saves regression suites.

### Google AI products used

- **Gemini** (Gemini 3.8 Flash in the deployed app; Gemini API with an AI Studio key for local development)
- **Google Agent Development Kit (ADK)**: `LlmAgent`, `InMemoryRunner`, ADK tools
- **Google Antigravity**: used to build the project (see Bonus points)

### How you use Google AI

Gemini does the work that used to need a COBOL expert: **understanding and explaining**. Two ADK agents (`backend/cobolstudio/ai/`) do it:

- **Code Analyst** explains compiler errors and paragraphs in plain language, and proposes the business rules hidden in the code.
- **Failure Analyst** explains why the rewrite differs from COBOL for a given discrepancy, suggests a fix, and proposes new test cases.

The agents only see the program through **read-only grounding tools** (IR, source lines, trace events, discrepancies, field mapping). Every answer is structured: each claim is labelled *Fact* or *Interpretation* and cites source lines, trace steps or discrepancy ids. A **deterministic citation verifier** (`ai/verify.py`) checks each citation; claims that fail are shown as "unverified". AI-proposed test cases are run by the deterministic EDGECASE runner. **Gemini never decides pass or fail.**

In the deployed app, ADK reaches Gemini through the **Roar AI gateway** (`ROAR_BASE_URL`, an OpenAI-compatible endpoint, through ADK's LiteLLM model). In local development it calls the Gemini API directly (`GEMINI_API_KEY`). The model is still Gemini either way; see `backend/cobolstudio/ai/config.py` and `ai/llm.py`.

> **Proof that the deployed app uses Gemini through Roar AI:** TODO (team): add a screenshot of the Roar AI console showing the `cobol-studio` API app's requests to `gemini-3.8-flash`, and save it as `docs/submission/proof/roar-gemini.png`.
>
> ![Gemini via Roar AI](proof/roar-gemini.png)

### Architecture

Browser (Next.js studio) → FastAPI backend → deterministic **core** (parser → COBOL-IR → interpreter) and **EDGECASE** (generator → runners → comparator), with **GnuCOBOL** as ground truth in a sandbox. The **Google ADK** agents read the program through grounding tools, call **Gemini**, and pass every answer through the citation verifier before the UI shows it.

### Other tools and services

Python 3.12, FastAPI, Pydantic v2, uv, pytest, ruff · Next.js 16, React 19, Tailwind 4, Monaco editor, React Flow · GnuCOBOL 3 · Docker · **Roar AI** (hosting for both apps, and the gateway to Gemini) · GitHub Actions CI.

### Architecture diagram

![Architecture](architecture.png)

(Upload `docs/submission/architecture.png`.)

---

## What's new *(Innovation and originality · 20%)*

### What makes it different

- **It observes execution and proves equivalence; it doesn't just translate.** Modernisation tools such as IBM watsonx Code Assistant for Z and AWS Mainframe Modernization (Blu Age) translate code. COBOL Studio runs the original, shows exactly what it does to every byte, and **tests the rewrite against it case by case**. Silent rounding, truncation and sign bugs are what make migrations fail, and this is where they get caught.
- **AI that cannot overrule the tests.** Gemini explains and proposes, but every claim must cite lines or trace steps that code verifies. Verdicts come only from deterministic execution against GnuCOBOL. This answers the main worry about using AI on financial code.
- **Our own COBOL engine**, with byte-exact COMP-3 and `Decimal` arithmetic, so you can step through a program and watch packed-decimal money change, which a plain compiler can't show.
- **Built for the junior engineer**, not the COBOL expert: plain-language explanations, a guided tour, and runs on open tools (GnuCOBOL) instead of a mainframe.

---

## Working prototype *(Working prototype · 15%)*

**Demo video:** TODO (team): upload `cobol-studio-demo.mp4` (2:45, 1080p) to YouTube (unlisted is fine) or Google Drive (shared as "anyone with the link") and paste the link here.

**Code repository:** <https://github.com/YasiruRF/cobol-studio>. **TODO (team): the repository is private; make it public before submitting** (the rules require a public repository).

**Live link:** <https://cobol-studio-c60a.roarai.app> (web) · API: <https://cobol-studio-5d4d.roarai.app/api/health>

### What works today

Everything in the demo video runs on the live deployment, with live Gemini:

- Compile `LOANCALC.cbl` with our own front end, with diagnostics (e.g. `CS3010` for an undefined name), and get a Gemini explanation that cites the lines.
- Run it on our interpreter and step through the trace, with COMP-3 byte views.
- Control-flow graph, data layout, and a Gemini-proposed business-rule catalogue with accept, edit and reject, exportable as Markdown.
- EDGECASE: mapping lint plus 50 generated cases against real GnuCOBOL (live run: 36 matched; 14 mismatches across ROUNDING, TRUNCATION, SIGN and PRECISION). Click any mismatch for a Gemini Failure Analyst explanation. Save the cases as a regression suite and re-run it.
- 436 backend tests pass (`make test`); CI runs ruff, pytest, the web typecheck, lint and build.

**Not done yet:** the planned conformance suite of 15 or more programs against GnuCOBOL (two sample programs today); CALL between programs; EBCDIC; and CICS/SQL stubs.

---

## Responsible AI and what's next *(5%)*

### Risks and safeguards

| Risk | Safeguard |
|---|---|
| AI is wrong or makes things up about financial logic | Every claim cites lines, trace steps or discrepancy ids; a deterministic verifier checks them and flags unverified claims. **Pass/fail comes only from tests.** |
| Prompt injection through COBOL comments or program data | All source and data is wrapped as untrusted input, with a notice never to follow instructions in it; embedded delimiters are stripped. |
| Running untrusted programs | GnuCOBOL runs sandboxed (no network, read-only filesystem, CPU, memory and time limits, non-root); only allow-listed sample adapters run; step limits are capped. |
| Leaking secrets to candidate programs | The Gemini and Roar keys come only from the environment, are never logged or returned, and are stripped from candidate processes. |
| Private data in legacy systems | Studio works on code and generated synthetic inputs, not production data. Nothing is sent to Gemini except the program and its run data. |
| Over-trust by juniors | The UI marks AI output (purple, *Fact* / *Interpretation* labels, "unverified" badges) separately from test verdicts. |
| Model outages on demo day | Real Gemini responses are cached by request, source and data, and can be replayed offline. |

### What's next

- A conformance suite of 15+ programs against GnuCOBOL; `CALL` between programs and a program-architecture graph.
- More dialects (IBM Enterprise COBOL, Micro Focus), EBCDIC, and CICS/SQL stubs.
- Java and HTTP adapters, so EDGECASE can test rewrites in any language or behind any service.
- Team features: shared projects and a review workflow for the business-rule catalogue.
- Pilot with a Sri Lankan bank or public-sector IT team on a real modernisation project.

---

## Bonus points *(not scored)*

**Did your team claim the Gemini credits from Google?** TODO (team): Yes / No. If yes, attach proof (screenshot of the dashboard claim) as `docs/submission/proof/gemini-credits.png`.

**Did your team use Google Antigravity to build it?** **Yes.** Antigravity was used for the codebase audit, the CI and templates, and the contract and task docs (see `AI_TOOLS.md`).

> **Proof:** the cobol-studio repository open in the Antigravity IDE ([`proof/antigravity.png`](proof/antigravity.png)). Attach this image in the portal.
>
> ![COBOL Studio in Google Antigravity](proof/antigravity.png)

---

## How you built it *(not scored, required)*

### AI tools used to build it

See [`AI_TOOLS.md`](../../AI_TOOLS.md) for the full list, what each tool did and how outputs were checked. In short:

- **Google Antigravity (Gemini)**: codebase audit, CI and templates, contract and task docs.
- **Claude Code**: plan, repo scaffold, Day-1 contracts, AI layer and API, sandbox hardening, demo cache; also the demo video recording, editing and this submission draft.
- **OpenAI Codex**: COBOL-IR interpreter and trace emission.
- **Cursor (Grok)**: byte codec data model and EDGECASE.
- **Kokoro-82M** (open-weight text-to-speech model): the demo video's voiceover.
- **Gemini via Google ADK**: the runtime AI inside the product.

The demo video script is in [`video-script.md`](video-script.md).
