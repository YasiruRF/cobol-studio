// Server-only: reads COBOL samples from the repo's samples/ folder at build/prerender time.
// Each sub-folder with a .cbl file becomes one sample. A folder that also has mapping.json and a
// <folder>.py port (samples/loancalc/) gets an EDGECASE request: COBOL reference vs the Python port.
// An optional stdin.json (array of strings, one per ACCEPT) is sent as stdin when the sample is Run (#76).
// Local switch: EDGECASE_REFERENCE=port uses <folder>_fixed.py as the reference instead of COBOL, so
// EDGECASE works without Docker (the COBOL side runs GnuCOBOL in a container). Never use it for the demo.
import fs from "node:fs";
import path from "node:path";
import type { AdapterSpec, EdgecaseRunRequest, Mapping, SourceBundle } from "@/types/contracts";

export interface Sample {
  id: string;
  source: SourceBundle;
  edgecase: EdgecaseRunRequest | null;
  stdin: string[];
  portName?: string;
  portCode?: string;
  fixedPortName?: string;
  fixedPortCode?: string;
}

const SAMPLES = "samples";
const SAMPLES_DIR = path.join(process.cwd(), "..", SAMPLES);
const SOURCE_EXT = /\.(cbl|cob|cpy)$/i;
const MAX_CASES = 50;
const PORT_REFERENCE = process.env.EDGECASE_REFERENCE === "port";

function readStdin(dir: string): string[] {
  const file = path.join(dir, "stdin.json");
  if (!fs.existsSync(file)) return [];
  const lines: unknown = JSON.parse(fs.readFileSync(file, "utf-8"));
  if (!Array.isArray(lines) || !lines.every((l) => typeof l === "string")) {
    throw new Error(`${file} must be a JSON array of strings`);
  }
  return lines;
}

function edgecaseRequest(dir: string, folder: string, main: string): EdgecaseRunRequest | null {
  const port = `${folder}.py`;
  const fixedPort = `${folder}_fixed.py`;
  const mappingFile = path.join(dir, "mapping.json");
  if (!fs.existsSync(mappingFile) || !fs.existsSync(path.join(dir, port))) return null;
  if (PORT_REFERENCE && !fs.existsSync(path.join(dir, fixedPort))) return null;
  const mapping = JSON.parse(fs.readFileSync(mappingFile, "utf-8")) as Mapping;
  // The API only runs files under samples/, addressed relative to the repo root (backend api/guard.py).
  const rel = (f: string) => `${SAMPLES}/${folder}/${f}`;
  const command = (f: string): AdapterSpec => ({ name: f, kind: "command", command: ["python", rel(f)] });
  return {
    reference: PORT_REFERENCE
      ? command(fixedPort)
      : {
          name: `${path.parse(main).name} (COBOL)`,
          kind: "cobol",
          cobol: {
            program: rel(main),
            input_record: mapping.input_layout.name,
            output_record: mapping.output_layout.name,
          },
        },
    candidate: command(port),
    mapping,
    // The API's default of 500 cases can outrun its 120 s budget (each case starts a process); keep it interactive.
    max_cases: MAX_CASES,
  };
}

export function loadSamples(): Sample[] {
  if (!fs.existsSync(SAMPLES_DIR)) return [];
  return fs
    .readdirSync(SAMPLES_DIR, { withFileTypes: true })
    .filter((d) => d.isDirectory() && d.name !== "conformance")
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((d) => {
      const dir = path.join(SAMPLES_DIR, d.name);
      const names = fs.readdirSync(dir).filter((f) => SOURCE_EXT.test(f)).sort();
      const programs = names.filter((f) => !/\.cpy$/i.test(f));
      if (programs.length === 0) return null;
      const main = programs.find((f) => f.toLowerCase().startsWith(d.name.toLowerCase())) ?? programs[0];
      const files = Object.fromEntries(names.map((f) => [f, fs.readFileSync(path.join(dir, f), "utf-8")]));
      const portFile = `${d.name}.py`;
      const fixedPortFile = `${d.name}_fixed.py`;
      const portPath = path.join(dir, portFile);
      const fixedPortPath = path.join(dir, fixedPortFile);
      const sample: Sample = {
        id: main,
        source: { main, files },
        edgecase: edgecaseRequest(dir, d.name, main),
        stdin: readStdin(dir),
        portName: fs.existsSync(portPath) ? portFile : undefined,
        portCode: fs.existsSync(portPath) ? fs.readFileSync(portPath, "utf-8") : undefined,
        fixedPortName: fs.existsSync(fixedPortPath) ? fixedPortFile : undefined,
        fixedPortCode: fs.existsSync(fixedPortPath) ? fs.readFileSync(fixedPortPath, "utf-8") : undefined,
      };
      return sample;
    })
    .filter((s): s is Sample => s !== null);
}
