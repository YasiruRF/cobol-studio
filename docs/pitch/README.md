# Round 2 pitch: Sat 19 Dec 2026, IIT Colombo

10 minutes, strict, then 5 minutes of Q&A. Deck (Claude Slides, private to the owner until shared):
<https://claude.ai/artifact/U1fRkdqqjykrEnBYrUto2C>. Use Share › Export to get PowerPoint or PDF for offline use.

## Running order (about 9:45)

| # | Slide | Time | Say |
|---|---|---|---|
| 1 | Cover | 0:30 | Hands up if you have a bank account: you are a COBOL user. |
| 2 | The problem (4 headlines) | 1:30 | Money runs on COBOL, the experts are retiring, rewrites fail silently. |
| 3 | What we built | 0:45 | Four tools: compile, simulate, visualise, EDGECASE. |
| — | **Live demo** | 3:30 | SAVINGS, then REMIT if time allows (script below). |
| 4 | Compiler design | 1:00 | Our own compiler; money is never a float; GnuCOBOL is the referee. |
| 5 | EDGECASE | 1:00 | 163.125: COBOL says 163.13, Python says 163.12. |
| 6 | Gemini | 0:45 | Explains, never decides pass or fail. |
| 7 | Close | 0:45 | Numbers found, closing line, thank you. |

Speaker notes in the deck hold the full talk track for each slide.

## Live demo script

Open <https://cobol-studio-c563.roarai.app> (or run locally: `make dev-api` + `make dev-web`).

**SAVINGS.cbl** (`samples/savings/`): month-end interest on a savings account. Senior citizens get +1.50%, minors pay no withholding tax, everyone else has 5% withheld.

1. Pick `SAVINGS.cbl`. Compile. Show the Visualiser graph.
2. Run. Input is Rs 27,375.00 at 7.25% for 30 days, regular customer. Step through; point at the bytes.
3. Expected output: interest **163.13**, tax **8.16**, new balance **27,529.97**.
4. EDGECASE: **50 cases, 44 match, 6 differ** (TRUNCATION 3, PRECISION 2, OVERFLOW 1, ROUNDING 2).
5. Click a ROUNDING row (`0.005` / `-0.005` input-truncation examples), Explain (Gemini), Save as Regression.
6. Say: separately, for the Rs 27,375.00 customer above, the Python rewrite pays **163.12**. The exact value is 163.125; COBOL rounds half-up, Python's `round()` rounds half-to-even on a float.

**REMIT.cbl** (`samples/remit/`): money sent home from abroad, converted to rupees. Fee: flat 2.50 under 100, 1.5% under 1,000, 0.75% above.

1. Pick `REMIT.cbl`. Delete the last letter of `FX-RATE` on the `COMPUTE LKR-CREDITED` line, Compile: error `CS3010 'FX-RAT' is not defined`. Click "Explain error" (Gemini). Put the letter back.
2. Run: $100.00 at Rs 298.45, fee **1.50**, family receives **Rs 29,397.33**. The rewrite credits **29,397.32**.
3. EDGECASE: **47 cases, 44 match, 3 differ** (PRECISION 2, ROUNDING 2 across fields). The precision case: $10,000,000.00 does not fit `PIC 9(7)V99`, so COBOL silently sees 0.00.

Pasting code into the editor shows compile, run, simulator, visualiser and Gemini for any program. EDGECASE needs the sample selected, because its Python rewrite lives next to it on the server.

## Backup videos

In `videos/`, also in the deck's appendix. Silent, captioned, 1600×900 H.264.

| File | What | Length | Recorded on |
|---|---|---|---|
| `1-savings-interest.mp4` | SAVINGS: compile, visualise, step, EDGECASE, regression | 1:36 | local build of this branch |
| `2-remittance.mp4` | REMIT: typo, diagnostic, run, EDGECASE | 1:33 | local build of this branch |
| `3-paste-any-program.mp4` | Paste SAVINGS into the editor, compile, graph, data flow | 0:35 | local build of this branch |
| `4-live-gemini-loancalc.mp4` | LOANCALC with live Gemini: error explained, rules, EDGECASE 14/50, Failure Analyst | 1:25 | the live site |

Clips 1–3 have no Gemini panels: the local build had no API key.

## How the demo programs were verified

- Both programs compile and run in **GnuCOBOL 3.1.2** and in our interpreter with **byte-identical output** on every input tried (3 SAVINGS customer types, 3 REMIT amounts).
- Hand-checked: 150,000.00 × 7.5% × 31 / 365 = 955.479… → 955.48; 5% tax 47.77.
- EDGECASE CLI, COBOL reference in GnuCOBOL: buggy ports 6/50 and 3/47 mismatches; corrected ports (`*_fixed.py`) **0 mismatches**. The two story inputs above, run as manual cases, are both flagged ROUNDING.
- Backend suite: 436 passed, 5 skipped; ruff clean on the new files.

## Sources for the problem slide

- Reuters, 10–11 Apr 2017, "Banks scramble to fix old systems as IT 'cowboys' ride into sunset" ($3 trillion daily commerce, 43% of banking systems, 220 billion lines). Republished by CNBC: <https://www.cnbc.com/2017/04/11/banks-scramble-to-fix-old-systems-as-it-cowboys-ride-into-sunset.html>
- CNBC, 6 Apr 2020, "New Jersey seeks COBOL programmers to fix unemployment system": <https://www.cnbc.com/2020/04/06/new-jersey-seeks-cobol-programmers-to-fix-unemployment-system.html> (the 1,600% jump in claims: NPR, 22 Apr 2020).
- FCA, 20 Dec 2022, "TSB fined £48.65m for operational resilience failings": <https://www.fca.org.uk/news/press-releases/tsb-fined-ps4865m-operational-resilience-failings> (about two million customers affected in 2018, per press coverage).
- WIRED, 28 Mar 2025, "DOGE Plans to Rebuild SSA Code Base in Months, Risking Benefits and System Collapse": <https://www.wired.com/story/doge-rebuild-social-security-administration-cobol-benefits/>
