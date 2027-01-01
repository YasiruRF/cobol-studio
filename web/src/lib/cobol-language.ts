// COBOL syntax highlighting (Monarch) and a Monaco theme that matches globals.css. Highlighting only:
// the backend parser stays the single source of truth for what the program means.
import type { Monaco } from "@monaco-editor/react";

const KEYWORDS = [
  "IDENTIFICATION", "ID", "ENVIRONMENT", "DATA", "PROCEDURE", "DIVISION", "SECTION", "PROGRAM-ID",
  "WORKING-STORAGE", "LOCAL-STORAGE", "LINKAGE", "FILE", "FD", "PIC", "PICTURE", "VALUE", "VALUES",
  "USAGE", "COMP", "COMP-3", "COMP-4", "COMPUTATIONAL", "COMPUTATIONAL-3", "COMPUTATIONAL-4",
  "BINARY", "PACKED-DECIMAL", "DISPLAY",
  "OCCURS", "TIMES", "REDEFINES", "MOVE", "CORR", "CORRESPONDING", "TO", "FROM", "INTO", "BY",
  "GIVING", "REMAINDER", "ADD",
  "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE", "ROUNDED", "ON", "SIZE", "ERROR", "NOT", "END-ADD",
  "END-SUBTRACT", "END-MULTIPLY", "END-DIVIDE", "END-COMPUTE", "IF", "THEN", "ELSE", "END-IF",
  "EVALUATE", "WHEN", "OTHER", "END-EVALUATE", "PERFORM", "THRU", "THROUGH", "UNTIL", "VARYING",
  "AFTER", "END-PERFORM", "GO", "STOP", "RUN", "GOBACK", "EXIT", "PARAGRAPH", "PROGRAM", "ACCEPT",
  "INITIALIZE", "SET",
  "STRING", "END-STRING", "UNSTRING", "END-UNSTRING", "INSPECT", "TALLYING", "REPLACING",
  "DELIMITED", "POINTER", "CHARACTERS", "FIRST", "FOR", "WITH", "IN",
  "TRUE", "FALSE", "AND", "OR", "IS", "EQUAL", "GREATER", "LESS", "THAN", "NUMERIC", "ALPHABETIC",
  "POSITIVE", "NEGATIVE", "ZERO", "ZEROS", "ZEROES", "SPACE", "SPACES", "HIGH-VALUE", "HIGH-VALUES",
  "LOW-VALUE", "LOW-VALUES", "QUOTE", "QUOTES", "ALL", "NO", "ADVANCING", "COPY", "CONTINUE", "SIGN",
  "LEADING", "TRAILING", "SEPARATE",
];

export const COBOL_THEME = "cobol-studio";

export function registerCobol(monaco: Monaco) {
  if (monaco.languages.getLanguages().some((l: { id: string }) => l.id === "cobol")) return;
  monaco.languages.register({ id: "cobol", extensions: [".cbl", ".cob", ".cpy"] });
  monaco.languages.setMonarchTokensProvider("cobol", {
    ignoreCase: true,
    keywords: KEYWORDS,
    tokenizer: {
      root: [
        [/^.{6}[*/].*$/, "comment"], // fixed format: indicator column 7
        [/\*>.*$/, "comment"], // free format inline comment
        [/^\s*>>.*$/, "keyword.directive"],
        // Monarch needs every group to match, so no optional "IS" group here.
        [/(PIC|PICTURE)(\s+)(\S+)/, ["keyword", "", "type"]],
        [/"([^"]|"")*"/, "string"],
        [/'([^']|'')*'/, "string"],
        [/^\s*(0[1-9]|[1-4]\d|66|77|88)(?=\s)/, "number.level"],
        [/[+-]?\d+(\.\d+)?/, "number"],
        [/[A-Za-z][\w-]*/, { cases: { "@keywords": "keyword", "@default": "identifier" } }],
      ],
    },
  });
  monaco.editor.defineTheme(COBOL_THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "6a9955", fontStyle: "italic" },
      { token: "keyword", foreground: "569cd6" },
      { token: "keyword.directive", foreground: "c586c0" },
      { token: "type", foreground: "4ec9b0" },
      { token: "string", foreground: "ce9178" },
      { token: "number", foreground: "b5cea8" },
      { token: "number.level", foreground: "8a8a8a" },
      { token: "identifier", foreground: "d4d4d4" },
    ],
    colors: {
      "editor.background": "#252526",
      "editor.lineHighlightBackground": "#2d2d30",
      "editorLineNumber.foreground": "#8a8a8a",
      "editorGutter.background": "#252526",
    },
  });
}
