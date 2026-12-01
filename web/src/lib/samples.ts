// Server-only: reads COBOL samples from the repo's samples/ folder at build/prerender time.
// Each sub-folder with a .cbl file becomes one sample (e.g. samples/loancalc/ once E-01 lands).
import fs from "node:fs";
import path from "node:path";
import type { SourceBundle } from "@/types/contracts";

export interface Sample {
  id: string;
  source: SourceBundle;
}

const SAMPLES_DIR = path.join(process.cwd(), "..", "samples");
const SOURCE_EXT = /\.(cbl|cob|cpy)$/i;

export function loadSamples(): Sample[] {
  if (!fs.existsSync(SAMPLES_DIR)) return [];
  return fs
    .readdirSync(SAMPLES_DIR, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => {
      const dir = path.join(SAMPLES_DIR, d.name);
      const names = fs.readdirSync(dir).filter((f) => SOURCE_EXT.test(f)).sort();
      const programs = names.filter((f) => !/\.cpy$/i.test(f));
      if (programs.length === 0) return null;
      const main = programs.find((f) => f.toLowerCase().startsWith(d.name.toLowerCase())) ?? programs[0];
      const files = Object.fromEntries(names.map((f) => [f, fs.readFileSync(path.join(dir, f), "utf-8")]));
      return { id: main, source: { main, files } };
    })
    .filter((s): s is Sample => s !== null);
}
