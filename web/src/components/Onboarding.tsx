"use client";
// First-visit welcome and a short guided tour, for people who have never seen COBOL Studio (judges,
// demo viewers). The welcome says what the product is for; the tour spotlights each panel in workflow
// order and lets the visitor press the real buttons. Shown once, then replayable from "How it works".
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "@/components/Icon";
import { useStudio, type Action } from "@/components/StudioProvider";
import { btn } from "@/components/styles";

const SEEN_KEY = "cobolstudio.onboarded.v1";

const FLOW = [
  { name: "Editor", text: "The original COBOL program, with compile errors underlined." },
  { name: "Simulator", text: "Run it one step at a time and watch every variable, down to its raw bytes." },
  { name: "Visualiser", text: "A map of the program: every path it can take, and the one this run took." },
  { name: "EDGECASE", text: "Feeds hundreds of tricky inputs to the COBOL original and its Python rewrite, and lists every answer that differs." },
];

interface Step {
  /** data-tour attribute of the element to spotlight. */
  target: string;
  title: string;
  body: string;
  action?: { run: Action; label: string };
}

const STEPS: Step[] = [
  {
    target: "actions",
    title: "Pick a program and compile it",
    body: "LOANCALC.cbl works out interest and late fees on a loan, the kind of code banks still run. Compile checks it and builds everything the other panels show.",
    action: { run: "compile", label: "Compile now" },
  },
  {
    target: "editor",
    title: "Read the COBOL",
    body: "Errors are underlined in the source. Click one in the list below the code, then Explain error to have Gemini say what went wrong and how to fix it.",
  },
  {
    target: "simulator",
    title: "Watch it run",
    body: "Run records every step. Step through and see each variable change. COBOL keeps money as packed decimal (COMP-3), two digits per byte, and the byte view shows exactly what was stored.",
    action: { run: "run", label: "Run now" },
  },
  {
    target: "visualiser",
    title: "See the program's map",
    body: "Each box is a block of code and each arrow a way control can move; the highlighted path is the one this run took. The Rules tab lists business rules Gemini proposes, for a person to accept or reject.",
  },
  {
    target: "edgecase",
    title: "Test the rewrite against the original",
    body: "This is the point of the product. EDGECASE runs the COBOL program and its Python rewrite on the same edge cases and lists every difference by kind: rounding, truncation, sign. Click a row to see the case, or Explain to ask Gemini why. The verdicts come from the tests, never from AI.",
    action: { run: "edgecase", label: "Run EDGECASE" },
  },
];

function WelcomeDialog({ onTour, onClose }: { onTour: () => void; onClose: () => void }) {
  const primary = useRef<HTMLButtonElement>(null);
  useEffect(() => primary.current?.focus(), []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-4 backdrop-blur-[2px]">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="welcome-title"
        onKeyDown={(e) => e.key === "Escape" && onClose()}
        className="max-h-full w-full max-w-2xl overflow-auto rounded-xl border border-line bg-surface p-6 shadow-2xl shadow-black/50 sm:p-8"
      >
        <h2 id="welcome-title" className="text-balance text-xl font-semibold tracking-tight text-fg-strong sm:text-2xl">
          Find where a COBOL rewrite gets the numbers wrong.
        </h2>
        <p className="mt-3 max-w-[62ch] text-sm leading-6 text-fg">
          Banks, insurers and governments still run on COBOL, and the people who wrote it are retiring. When that code is
          rewritten in a modern language, the new version can look right yet round, cut off or sign money differently.
          COBOL Studio runs the original, shows exactly what it does, and tests the rewrite against it case by case.
        </p>

        <ol className="mt-6 space-y-3">
          {FLOW.map((f, i) => (
            <li key={f.name} className="grid grid-cols-[1.5rem_6rem_1fr] items-baseline gap-x-3 text-sm">
              <span className="font-mono text-xs text-fg-muted tabular-nums">{i + 1}</span>
              <span className="font-medium text-fg-strong">{f.name}</span>
              <span className="text-fg">{f.text}</span>
            </li>
          ))}
        </ol>

        <p className="mt-6 flex items-start gap-2 rounded-lg bg-ai-surface/70 px-3 py-2.5 text-xs leading-5 text-fg">
          <Icon name="sparkle" className="mt-0.5 size-3.5 text-ai" />
          <span>
            Anything in <span className="text-ai">purple</span> was written by Gemini and cites the lines it relies on.
            Whether the rewrite passes is decided only by running the tests, never by AI.
          </span>
        </p>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <button ref={primary} type="button" onClick={onTour} className={`${btn.primary} h-8 px-3`}>
            Take the 1-minute tour
            <Icon name="arrowRight" className="size-3.5" />
          </button>
          <button type="button" onClick={onClose} className={`${btn.secondary} h-8 px-3`}>
            Explore on my own
          </button>
          <span className="text-2xs text-fg-muted">Replay it any time from How it works, top right.</span>
        </div>
      </div>
    </div>
  );
}

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

const PAD = 6;
const CARD_W = 340;

function useTargetRect(target: string): Rect | null {
  const [rect, setRect] = useState<Rect | null>(null);
  useLayoutEffect(() => {
    const el = document.querySelector<HTMLElement>(`[data-tour="${target}"]`);
    el?.scrollIntoView({ block: "nearest" }); // on phones the panels are one scrolling column
    const measure = () => {
      const r = el?.getBoundingClientRect();
      setRect(r ? { top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 } : null);
    };
    // ResizeObserver reports once on observe, so the first measurement happens in its callback.
    const ro = new ResizeObserver(measure);
    if (el) ro.observe(el);
    else ro.observe(document.body);
    window.addEventListener("resize", measure);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [target]);
  return rect;
}

/** Put the card beside the spotlight where there's room, else below or above it, inside the viewport. */
function cardPosition(rect: Rect | null): { top: number; left: number } {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const clampX = (x: number) => Math.min(Math.max(x, 12), vw - CARD_W - 12);
  const clampY = (y: number) => Math.min(Math.max(y, 12), vh - 260);
  if (!rect) return { top: vh / 2 - 120, left: vw / 2 - CARD_W / 2 };
  if (rect.left + rect.width + CARD_W + 24 <= vw) return { top: clampY(rect.top), left: rect.left + rect.width + 12 };
  if (rect.left - CARD_W - 24 >= 0) return { top: clampY(rect.top), left: rect.left - CARD_W - 12 };
  if (rect.top + rect.height + 240 <= vh) return { top: rect.top + rect.height + 12, left: clampX(rect.left) };
  return { top: clampY(rect.top - 252), left: clampX(rect.left) };
}

function Tour({ onClose }: { onClose: () => void }) {
  const { runAction, busy } = useStudio();
  const [index, setIndex] = useState(0);
  const step = STEPS[index];
  const rect = useTargetRect(step.target);
  const card = useRef<HTMLDivElement>(null);
  const last = index === STEPS.length - 1;
  const next = useCallback(() => (last ? onClose() : setIndex((i) => i + 1)), [last, onClose]);

  useEffect(() => card.current?.focus(), [index]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowRight") next();
    else if (e.key === "ArrowLeft") setIndex((i) => Math.max(i - 1, 0));
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  const pos = cardPosition(rect);
  const move = "transition-[top,left,width,height] duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] motion-reduce:transition-none";

  return (
    <div className="fixed inset-0 z-50" onKeyDown={onKey}>
      {/* Spotlight: a transparent box whose huge shadow dims everything around the target. */}
      <div
        aria-hidden
        className={`pointer-events-none fixed rounded-lg ring-2 ring-accent ${move}`}
        style={rect ? { ...rect, boxShadow: "0 0 0 100vmax rgb(10 10 12 / 0.72)" } : { inset: 0, boxShadow: "inset 0 0 0 100vmax rgb(10 10 12 / 0.72)" }}
      />
      {/* Clicks outside the card shouldn't reach the studio underneath. */}
      <div className="absolute inset-0" onClick={(e) => e.stopPropagation()} />
      <div
        ref={card}
        role="dialog"
        aria-modal="true"
        aria-labelledby="tour-title"
        aria-describedby="tour-body"
        tabIndex={-1}
        className={`fixed rounded-xl border border-line bg-surface p-4 shadow-2xl shadow-black/60 outline-none ${move}`}
        style={{ ...pos, width: CARD_W }}
      >
        <div className="flex items-center justify-between text-2xs text-fg-muted tabular-nums">
          <span>
            Step {index + 1} of {STEPS.length}
          </span>
          <button type="button" onClick={onClose} className="hover:text-fg">
            Skip tour
          </button>
        </div>
        <h2 id="tour-title" className="mt-2 text-sm font-semibold text-fg-strong">
          {step.title}
        </h2>
        <p id="tour-body" className="mt-1.5 text-xs leading-5 text-fg">
          {step.body}
        </p>
        <div className="mt-4 flex items-center gap-2">
          {step.action && (
            <button
              type="button"
              onClick={() => void runAction(step.action!.run)}
              disabled={busy !== null}
              className={btn.secondary}
            >
              {busy === step.action.run ? "Working…" : step.action.label}
            </button>
          )}
          <span className="flex-1" />
          {index > 0 && (
            <button type="button" onClick={() => setIndex((i) => i - 1)} className={btn.secondary}>
              Back
            </button>
          )}
          <button type="button" onClick={next} className={btn.primary}>
            {last ? "Finish" : "Next"}
          </button>
        </div>
        <div className="mt-3 flex gap-1" aria-hidden>
          {STEPS.map((s, i) => (
            <span key={s.target} className={`h-0.5 flex-1 rounded-full ${i <= index ? "bg-accent" : "bg-line"}`} />
          ))}
        </div>
      </div>
    </div>
  );
}

/** Mounted once in the page; reads and sets the guide state shared through useStudio(). */
export function Onboarding() {
  const { guide, setGuide, samples, sample, selectSample } = useStudio();
  const opener = useRef<Element | null>(null);

  // First visit only. Read after mount: localStorage doesn't exist during prerender.
  useEffect(() => {
    if (!localStorage.getItem(SEEN_KEY)) setGuide("welcome");
  }, [setGuide]);

  useEffect(() => {
    if (guide) opener.current ??= document.activeElement;
  }, [guide]);

  const close = useCallback(() => {
    localStorage.setItem(SEEN_KEY, "1");
    setGuide(null);
    (opener.current as HTMLElement | null)?.focus?.();
    opener.current = null;
  }, [setGuide]);

  // The tour talks about LOANCALC (the loan-interest sample with a Python rewrite), so open it first.
  const startTour = () => {
    const loan = samples.find((s) => /loancalc/i.test(s.id));
    if (loan && loan.id !== sample?.id) selectSample(loan.id);
    setGuide("tour");
  };

  if (guide === "welcome") return <WelcomeDialog onTour={startTour} onClose={close} />;
  if (guide === "tour") return <Tour onClose={close} />;
  return null;
}
