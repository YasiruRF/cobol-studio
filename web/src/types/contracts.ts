/* AUTO-GENERATED from contracts/schema by 'npm run gen:types'. DO NOT EDIT. */

export interface COBOLStudioContractsV070 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Accept".
 */
export interface Accept {
  op?: "ACCEPT";
  source?: "SYSIN" | "DATE" | "TIME" | "DAY" | "DAY-OF-WEEK";
  src: SrcLoc;
  target: Ref;
}
/**
 * A location in ORIGINAL source (after COPY expansion, mapped back).
 *
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "SrcLoc".
 */
export interface SrcLoc {
  col?: number;
  end_line?: number | null;
  file: string;
  line: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Ref".
 */
export interface Ref {
  /**
   * DataItem id
   */
  field: string;
  kind?: "ref";
  /**
   * Reference modification (start, length)
   */
  refmod?: [unknown, unknown] | null;
  subscripts?: (Ref | LitExpr | BinOp | Neg)[];
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "LitExpr".
 */
export interface LitExpr {
  kind?: "lit";
  value: NumLit | StrLit | FigLit;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "NumLit".
 */
export interface NumLit {
  kind?: "num";
  value: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "StrLit".
 */
export interface StrLit {
  /**
   * ALL "lit": repeat to fill the receiver (v0.3.0)
   */
  all?: boolean;
  kind?: "str";
  value: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "FigLit".
 */
export interface FigLit {
  all?: boolean;
  kind?: "fig";
  value: "ZERO" | "SPACE" | "HIGH-VALUE" | "LOW-VALUE" | "QUOTE";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "BinOp".
 */
export interface BinOp {
  kind?: "bin";
  left: Ref | LitExpr | BinOp | Neg;
  op: "+" | "-" | "*" | "/" | "**";
  right: Ref | LitExpr | BinOp | Neg;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Neg".
 */
export interface Neg {
  kind?: "neg";
  operand: Ref | LitExpr | BinOp | Neg;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "AdapterSpec".
 */
export interface AdapterSpec {
  cobol?: CobolTarget | null;
  /**
   * For kind=command, e.g. ['python', 'loancalc.py']
   */
  command?: string[];
  cwd?: string | null;
  kind: "cobol" | "command";
  /**
   * Display name, e.g. 'LOANCALC (COBOL)' or 'loancalc.py'
   */
  name: string;
  timeout_ms?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CobolTarget".
 */
export interface CobolTarget {
  copybook_dirs?: string[];
  executor?: "gnucobol" | "interpreter";
  /**
   * 01-level name read from stdin
   */
  input_record: string;
  /**
   * 01-level name written to stdout
   */
  output_record: string;
  /**
   * Path to .cbl relative to project root
   */
  program: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "ApiError".
 */
export interface ApiError {
  code: string;
  diagnostics?: Diagnostic[];
  message: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Diagnostic".
 */
export interface Diagnostic {
  /**
   * Stable code, e.g. 'CS1001'. Listed in docs/contracts.md.
   */
  code: string;
  hint?: string | null;
  message: string;
  severity: "error" | "warning" | "info";
  src?: SrcLoc | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "ArithTarget".
 */
export interface ArithTarget {
  ref: Ref;
  rounded?: boolean;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "BasicBlock".
 */
export interface BasicBlock {
  /**
   * Unique within the program, e.g. 'MAIN-PARA.b0'
   */
  id: string;
  instrs?: (
    Move | Compute | PerformCall | Display | Accept | SetTrue | Initialize | StringOp | InspectOp | UnstringOp
  )[];
  terminator: Jump | Branch | ParaEnd | Stop;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Move".
 */
export interface Move {
  op?: "MOVE";
  source: Ref | LitExpr | BinOp | Neg;
  src: SrcLoc;
  /**
   * @minItems 1
   */
  targets: [Ref, ...Ref[]];
}
/**
 * COMPUTE and the arithmetic verbs, all normalised to target := expr.
 *
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Compute".
 */
export interface Compute {
  expr: Ref | LitExpr | BinOp | Neg;
  op?: "COMPUTE";
  remainder?: Ref | null;
  src: SrcLoc;
  /**
   * @minItems 1
   */
  targets: [ArithTarget, ...ArithTarget[]];
  verb?: "COMPUTE" | "ADD" | "SUBTRACT" | "MULTIPLY" | "DIVIDE";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "PerformCall".
 */
export interface PerformCall {
  op?: "PERFORM_CALL";
  para: string;
  src: SrcLoc;
  thru?: string | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Display".
 */
export interface Display {
  items: (Ref | LitExpr | BinOp | Neg)[];
  no_advancing?: boolean;
  op?: "DISPLAY";
  src: SrcLoc;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "SetTrue".
 */
export interface SetTrue {
  /**
   * Condition88 id
   */
  condition: string;
  op?: "SET_TRUE";
  src: SrcLoc;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Initialize".
 */
export interface Initialize {
  op?: "INITIALIZE";
  src: SrcLoc;
  targets: Ref[];
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "StringOp".
 */
export interface StringOp {
  into: Ref;
  op?: "STRING";
  pointer?: Ref | null;
  /**
   * @minItems 1
   */
  sources: [StringSource, ...StringSource[]];
  src: SrcLoc;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "StringSource".
 */
export interface StringSource {
  /**
   * None means DELIMITED BY SIZE
   */
  delimited_by?: (Ref | LitExpr | BinOp | Neg) | null;
  value: Ref | LitExpr | BinOp | Neg;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "InspectOp".
 */
export interface InspectOp {
  op?: "INSPECT";
  replace_from?: (Ref | LitExpr | BinOp | Neg) | null;
  replace_mode?: ("ALL" | "LEADING" | "FIRST") | null;
  replace_to?: (Ref | LitExpr | BinOp | Neg) | null;
  src: SrcLoc;
  tally_counter?: Ref | null;
  tally_mode?: ("ALL" | "LEADING" | "CHARACTERS") | null;
  tally_pattern?: (Ref | LitExpr | BinOp | Neg) | null;
  target: Ref;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "UnstringOp".
 */
export interface UnstringOp {
  /**
   * @minItems 1
   */
  delimiters: [UnstringDelimiter, ...UnstringDelimiter[]];
  op?: "UNSTRING";
  pointer?: Ref | null;
  source: Ref;
  src: SrcLoc;
  tallying?: Ref | null;
  /**
   * @minItems 1
   */
  targets: [Ref, ...Ref[]];
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "UnstringDelimiter".
 */
export interface UnstringDelimiter {
  all?: boolean;
  value: Ref | LitExpr | BinOp | Neg;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Jump".
 */
export interface Jump {
  op?: "JUMP";
  src?: SrcLoc | null;
  /**
   * BasicBlock id
   */
  target: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Branch".
 */
export interface Branch {
  cond: Cmp | CondName | ClassTest | Logic | Not | SizeError;
  if_false: string;
  if_true: string;
  op?: "BRANCH";
  src?: SrcLoc | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Cmp".
 */
export interface Cmp {
  kind?: "cmp";
  left: Ref | LitExpr | BinOp | Neg;
  op: "=" | "<>" | "<" | "<=" | ">" | ">=";
  right: Ref | LitExpr | BinOp | Neg;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CondName".
 */
export interface CondName {
  /**
   * Condition88 id
   */
  condition: string;
  kind?: "cond88";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "ClassTest".
 */
export interface ClassTest {
  kind?: "class";
  operand: Ref | LitExpr | BinOp | Neg;
  test: "NUMERIC" | "ALPHABETIC" | "POSITIVE" | "NEGATIVE" | "ZERO";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Logic".
 */
export interface Logic {
  kind: "and" | "or";
  /**
   * @minItems 2
   */
  operands: [
    Cmp | CondName | ClassTest | Logic | Not | SizeError,
    Cmp | CondName | ClassTest | Logic | Not | SizeError,
    ...(Cmp | CondName | ClassTest | Logic | Not | SizeError)[]
  ];
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Not".
 */
export interface Not {
  kind?: "not";
  operand: Cmp | CondName | ClassTest | Logic | Not | SizeError;
}
/**
 * True if the LAST arithmetic instr in this block raised a size error.
 *
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "SizeError".
 */
export interface SizeError {
  kind?: "size_error";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "ParaEnd".
 */
export interface ParaEnd {
  /**
   * Paragraph that follows textually (fall-through)
   */
  next_para?: string | null;
  op?: "PARA_END";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Stop".
 */
export interface Stop {
  kind?: "STOP RUN" | "GOBACK" | "EXIT PROGRAM";
  op?: "STOP";
  src?: SrcLoc | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "BusinessRule".
 */
export interface BusinessRule {
  /**
   * @minItems 1
   */
  citations: [Citation, ...Citation[]];
  id: string;
  paragraph: string;
  program_id: string;
  reviewer?: string | null;
  reviewer_note?: string | null;
  /**
   * Plain-English rule, e.g. 'Late fee is 2% when overdue > 30 days'
   */
  statement: string;
  status?: "proposed" | "accepted" | "edited" | "rejected";
  /**
   * True only if every citation resolves (set by the verifier, never by the model)
   */
  verified?: boolean;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Citation".
 */
export interface Citation {
  kind: "source" | "trace" | "discrepancy" | "ir";
  /**
   * kind=discrepancy|ir: id
   */
  ref?: string | null;
  /**
   * kind=source
   */
  src?: SrcLoc | null;
  /**
   * kind=trace: TraceEvent.step
   */
  step?: number | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CaseResult".
 */
export interface CaseResult {
  candidate: Execution;
  case_id: string;
  discrepancies?: Discrepancy[];
  reference: Execution;
  verdict: "match" | "mismatch" | "error";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Execution".
 */
export interface Execution {
  duration_ms?: number;
  /**
   * AdapterSpec.name
   */
  implementation: string;
  /**
   * json_path -> exact text value
   */
  outputs?: {
    [k: string]: string | null;
  } | null;
  status: "ok" | "crash" | "timeout" | "invalid_output";
  stderr?: string;
  /**
   * Trace id for COBOL runs (drill-down)
   */
  trace_ref?: string | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Discrepancy".
 */
export interface Discrepancy {
  /**
   * Candidate value
   */
  actual: string | null;
  case_id: string;
  class: "ROUNDING" | "TRUNCATION" | "OVERFLOW" | "SIGN" | "PRECISION" | "FORMAT" | "CRASH";
  detail?: string;
  /**
   * Reference (COBOL) value
   */
  expected: string | null;
  /**
   * json_path that differs
   */
  field: string;
  id: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CaseTraceRequest".
 */
export interface CaseTraceRequest {
  inputs: {
    [k: string]: string | null;
  };
  mapping: Mapping;
  source: SourceBundle;
  step_limit?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Mapping".
 */
export interface Mapping {
  /**
   * @minItems 1
   */
  fields: [FieldMapping, ...FieldMapping[]];
  input_layout: RecordLayout;
  mapping_version?: string;
  output_layout: RecordLayout;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "FieldMapping".
 */
export interface FieldMapping {
  /**
   * LayoutField.path, e.g. 'LOAN-REC.BALANCE'
   */
  cobol_path: string;
  direction: "in" | "out";
  /**
   * Key in adapter JSON, e.g. 'balance'
   */
  json_path: string;
  json_type?: "number" | "integer" | "string" | "boolean";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RecordLayout".
 */
export interface RecordLayout {
  /**
   * @minItems 1
   */
  fields: [LayoutField, ...LayoutField[]];
  layout_version?: string;
  /**
   * Total record length in bytes
   */
  length: number;
  /**
   * 01-level record name, e.g. 'LOAN-REC'
   */
  name: string;
  src?: SrcLoc | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "LayoutField".
 */
export interface LayoutField {
  is_group?: boolean;
  /**
   * Byte length of ONE occurrence
   */
  length: number;
  level: number;
  name: string;
  occurs?: number | null;
  /**
   * Byte offset from the START OF THE RECORD
   */
  offset: number;
  /**
   * Dotted path from the record root, e.g. 'LOAN-REC.BALANCE'
   */
  path: string;
  /**
   * None for group items
   */
  pic?: Pic | null;
  /**
   * path of redefined field
   */
  redefines?: string | null;
  src?: SrcLoc | null;
  usage?: "DISPLAY" | "COMP" | "COMP-3";
}
/**
 * Parsed PICTURE clause. Example: raw="S9(7)V99" -> digits=9, scale=2, signed=True.
 *
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Pic".
 */
export interface Pic {
  category: "NUMERIC" | "ALPHANUMERIC" | "ALPHABETIC" | "NUMERIC-EDITED";
  /**
   * Numeric: total digits. Alphanumeric: characters.
   */
  digits: number;
  raw: string;
  /**
   * Digits after the implied decimal point (V).
   */
  scale?: number;
  signed?: boolean;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "SourceBundle".
 */
export interface SourceBundle {
  /**
   * filename -> content (programs and copybooks)
   */
  files: {
    [k: string]: string;
  };
  /**
   * filename of the main program
   */
  main: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Claim".
 */
export interface Claim {
  citations?: Citation[];
  kind: "fact" | "interpretation";
  text: string;
  verified?: boolean;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CompileRequest".
 */
export interface CompileRequest {
  source: SourceBundle;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CompileResult".
 */
export interface CompileResult {
  diagnostics?: Diagnostic[];
  ok: boolean;
  program?: Program | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Program".
 */
export interface Program {
  conditions?: Condition88[];
  entry_paragraph: string;
  fields: DataItem[];
  ir_version?: string;
  paragraphs: Paragraph[];
  program_id: string;
  source_files: string[];
  /**
   * Total bytes of WORKING-STORAGE
   */
  storage_size: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Condition88".
 */
export interface Condition88 {
  /**
   * id of the conditional variable
   */
  field: string;
  id: string;
  name: string;
  ranges?: [unknown, unknown][];
  src: SrcLoc;
  values?: (NumLit | StrLit | FigLit)[];
}
/**
 * One entry in DATA DIVISION. Group items have pic=None and children.
 *
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "DataItem".
 */
export interface DataItem {
  children?: string[];
  /**
   * Unique stable id, e.g. 'f12'. Referenced everywhere else.
   */
  id: string;
  /**
   * Byte length of ONE occurrence.
   */
  length: number;
  level: number;
  name: string;
  occurs?: number | null;
  /**
   * Byte offset in program storage.
   */
  offset: number;
  parent?: string | null;
  pic?: Pic | null;
  /**
   * id of redefined item
   */
  redefines?: string | null;
  section?: "WORKING-STORAGE" | "LINKAGE" | "FILE" | "LOCAL-STORAGE";
  src: SrcLoc;
  usage?: "DISPLAY" | "COMP" | "COMP-3";
  value?: (NumLit | StrLit | FigLit) | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Paragraph".
 */
export interface Paragraph {
  /**
   * @minItems 1
   */
  blocks: [BasicBlock, ...BasicBlock[]];
  entry_block: string;
  name: string;
  section?: string | null;
  src: SrcLoc;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "CustomEdgecaseRequest".
 */
export interface CustomEdgecaseRequest {
  candidate: AdapterSpec;
  include_ai_cases?: boolean;
  inputs: {
    [k: string]: string | null;
  };
  mapping: Mapping;
  max_cases?: number;
  reference: AdapterSpec;
  seed?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "EdgecaseRun".
 */
export interface EdgecaseRun {
  candidate: AdapterSpec;
  cases: TestCase[];
  /**
   * ISO-8601 UTC
   */
  created_at: string;
  lint?: LintFinding[];
  reference: AdapterSpec;
  results: CaseResult[];
  run_id: string;
  run_version?: string;
  summary: RunSummary;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "TestCase".
 */
export interface TestCase {
  description?: string;
  id: string;
  /**
   * json_path -> exact text value (decimal or string). None = omitted.
   */
  inputs: {
    [k: string]: string | null;
  };
  origin: "boundary" | "ai_suggested" | "regression" | "manual";
  /**
   * Generator rule, e.g. 'max', 'max+1', 'round-half', 'neg-zero'
   */
  rule: string;
  /**
   * json_path the rule targets
   */
  target_field?: string | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "LintFinding".
 */
export interface LintFinding {
  cobol_path: string;
  json_path?: string | null;
  message: string;
  /**
   * e.g. 'COMP3_TO_FLOAT', 'SIGN_DROPPED', 'LENGTH_MISMATCH'
   */
  rule: string;
  severity: "high" | "medium" | "low";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RunSummary".
 */
export interface RunSummary {
  by_class?: {
    [k: string]: number;
  };
  errored: number;
  matched: number;
  mismatched: number;
  total: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "EdgecaseRunRequest".
 */
export interface EdgecaseRunRequest {
  candidate: AdapterSpec;
  include_ai_cases?: boolean;
  mapping: Mapping;
  max_cases?: number;
  reference: AdapterSpec;
  seed?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "ExplainRequest".
 */
export interface ExplainRequest {
  program_id: string;
  question?: string | null;
  run_id?: string | null;
  /**
   * Paragraph name, DataItem id, Diagnostic code+line, Discrepancy id
   */
  target_id: string;
  target_kind: "paragraph" | "field" | "diagnostic" | "discrepancy" | "program";
  trace_id?: string | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Explanation".
 */
export interface Explanation {
  agent: "code_analyst" | "failure_analyst";
  claims: Claim[];
  /**
   * ISO-8601 UTC
   */
  generated_at: string;
  model: string;
  suggested_fix?: string | null;
  summary: string;
  target_id: string;
  target_kind: "paragraph" | "field" | "diagnostic" | "discrepancy" | "program";
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "FieldChange".
 */
export interface FieldChange {
  after_hex: string;
  after_value?: string | null;
  before_hex: string;
  before_value?: string | null;
  /**
   * DataItem id
   */
  field: string;
  name: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Health".
 */
export interface Health {
  gemini: boolean;
  gnucobol: boolean;
  status?: "ok";
  version: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "LayoutRequest".
 */
export interface LayoutRequest {
  /**
   * 01-level name
   */
  record: string;
  source: SourceBundle;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "LayoutResponse".
 */
export interface LayoutResponse {
  diagnostics?: Diagnostic[];
  layout?: RecordLayout | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RegressionSuite".
 */
export interface RegressionSuite {
  cases: TestCase[];
  /**
   * case_id -> expected outputs (from the reference implementation)
   */
  expected?: {
    [k: string]: {
      [k: string]: string | null;
    };
  };
  mapping: Mapping;
  name: string;
  suite_version?: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RuleCatalogue".
 */
export interface RuleCatalogue {
  program_id: string;
  rules?: BusinessRule[];
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RulesRequest".
 */
export interface RulesRequest {
  /**
   * Empty = all paragraphs
   */
  paragraphs?: string[];
  program_id: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RunOutcome".
 */
export interface RunOutcome {
  error?: RuntimeErr | null;
  exit_code?: number | null;
  status: "completed" | "runtime_error" | "step_limit" | "timeout" | "compile_error";
  stdout?: string;
  steps?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RuntimeErr".
 */
export interface RuntimeErr {
  code: string;
  message: string;
  src?: SrcLoc | null;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RunRequest".
 */
export interface RunRequest {
  executor?: "interpreter" | "gnucobol";
  source: SourceBundle;
  stdin?: string[];
  step_limit?: number;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "RunResponse".
 */
export interface RunResponse {
  diagnostics?: Diagnostic[];
  trace: Trace;
  trace_id: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "Trace".
 */
export interface Trace {
  events?: TraceEvent[];
  executor: "interpreter" | "gnucobol";
  granularity: "instruction" | "paragraph";
  /**
   * Storage before step 0
   */
  initial_storage_hex?: string | null;
  outcome: RunOutcome;
  program_id: string;
  trace_version?: string;
}
/**
 * This interface was referenced by `COBOLStudioContractsV070`'s JSON-Schema
 * via the `definition` "TraceEvent".
 */
export interface TraceEvent {
  /**
   * None at paragraph granularity
   */
  block?: string | null;
  branch_taken?: boolean | null;
  call_depth?: number;
  changes?: FieldChange[];
  /**
   * -1 = terminator
   */
  instr_index?: number | null;
  /**
   * IR op, e.g. 'COMPUTE', 'BRANCH', or 'PARA_ENTER' for paragraph traces
   */
  op: string;
  para: string;
  size_error?: boolean;
  src?: SrcLoc | null;
  /**
   * Text DISPLAYed by this step
   */
  stdout?: string | null;
  step: number;
}
