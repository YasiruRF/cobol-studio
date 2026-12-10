# Demo video script

Final cut: `cobol-studio-demo.mp4`, 2:45, 1920×1080. The demo part is a screen recording of the **live deployment** (cobol-studio-c60a.roarai.app) with live Gemini answers through Roar AI.
Voiceover: Kokoro-82M text-to-speech, voice `af_heart`. Some words are spelled out for pronunciation (e.g. "Gnu COBOL", "A D K").

| # | Scene | Voiceover | Length |
|---|---|---|---|
| 1 | Slide: the world still runs on COBOL | Every day, around three trillion dollars in transactions runs on COBOL, a language from 1959. It still powers most of the world's banks, insurers and government benefit systems. But the people who wrote it are retiring, and almost no one new is learning it. In 2020, when the pandemic hit, New Jersey's governor had to publicly appeal for COBOL programmers, just to pay unemployment benefits. | 25s |
| 2 | Slide: rewrites fail silently | So organisations rewrite it in modern languages, and the rewrites fail silently. They look right, but they round, truncate or sign money differently, and those cents add up across millions of accounts. The real gap is people: a junior engineer can't safely understand the old code, or prove a replacement is correct. | 20s |
| 3 | Studio welcome screen | This is COBOL Studio. Gemini explains. Deterministic engines decide what's true. | 6s |
| 4 | Demo: compile error, Gemini explains | Here's a real loan calculation program. A junior engineer makes a typo and compiles. Gemini, running through Google's Agent Development Kit, explains the error in plain English, and every claim cites the exact line it relies on. | 15s |
| 5 | Demo: Simulator | Fix it, and run. Our own interpreter executes the program step by step, so you can watch every variable change, down to the packed decimal bytes banks actually store money in. | 11s |
| 6 | Demo: Visualiser and business rules | The Visualiser maps every path through the program. Gemini proposes the business rules hidden in the code, each linked to its line, and a human accepts or rejects them. Knowledge locked in a retiring expert's head becomes a reviewed catalogue. | 15s |
| 7 | Demo: EDGECASE | Now the real question: does the Python rewrite behave like the original? Edge Case generates fifty tricky boundary inputs, runs the real COBOL through Gnu COBOL and the Python port side by side, and in seconds finds rounding, truncation, sign and precision bugs. | 17s |
| 8 | Demo: Failure Analyst | Click a discrepancy, and Gemini's Failure Analyst explains the root cause and suggests a fix. But AI never decides pass or fail. Only the deterministic tests do. | 11s |
| 9 | Demo: save regression suite | Save the cases as a regression suite, so the bug never comes back. Days of manual checking become minutes. | 7s |
| 10 | Slide: under the hood | Under the hood: Gemini 3.8 Flash, orchestrated with Google A D K and served through the Roar AI gateway. A Fast API backend with our own COBOL parser and interpreter, Gnu COBOL as ground truth, and a Next JS studio. We built it with Google Antigravity and other AI coding tools, all listed in our submission. | 21s |
| 11 | Slide: closing | COBOL Studio. So the next generation of engineers can safely inherit the code the world still runs on. | 7s |

Statistics on the first slide: Reuters, "COBOL blues" (2017). New Jersey's appeal for COBOL programmers: April 2020.
