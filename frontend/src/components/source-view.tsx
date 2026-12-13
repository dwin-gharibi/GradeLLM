"use client";

import { useEffect, useRef, type RefObject } from "react";
import { closeBrackets, closeBracketsKeymap } from "@codemirror/autocomplete";
import {
  defaultKeymap,
  history,
  historyKeymap,
  indentWithTab,
  undo,
  undoDepth,
  redo,
  redoDepth,
} from "@codemirror/commands";
import {
  bracketMatching,
  foldGutter,
  foldKeymap,
  HighlightStyle,
  indentOnInput,
  indentUnit,
  syntaxHighlighting,
} from "@codemirror/language";
import {
  openSearchPanel,
  searchKeymap,
  highlightSelectionMatches,
} from "@codemirror/search";
import {
  Compartment,
  EditorState,
  Prec,
  Transaction,
  type Extension,
} from "@codemirror/state";
import {
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  keymap,
  lineNumbers,
  placeholder,
} from "@codemirror/view";
import { tags } from "@lezer/highlight";
import type { Syntax } from "./source-editor";

const loaders: Record<Syntax, () => Promise<Extension>> = {
  python: () => import("@codemirror/lang-python").then((m) => m.python()),
  javascript: () =>
    import("@codemirror/lang-javascript").then((m) =>
      m.javascript({ jsx: true }),
    ),
  typescript: () =>
    import("@codemirror/lang-javascript").then((m) =>
      m.javascript({ typescript: true, jsx: true }),
    ),
  java: () => import("@codemirror/lang-java").then((m) => m.java()),
  cpp: () => import("@codemirror/lang-cpp").then((m) => m.cpp()),
  rust: () => import("@codemirror/lang-rust").then((m) => m.rust()),
  go: () => import("@codemirror/lang-go").then((m) => m.go()),
  sql: () => import("@codemirror/lang-sql").then((m) => m.sql()),
  json: () => import("@codemirror/lang-json").then((m) => m.json()),
  markdown: () => import("@codemirror/lang-markdown").then((m) => m.markdown()),
  html: () => import("@codemirror/lang-html").then((m) => m.html()),
};
const highlight = syntaxHighlighting(
  HighlightStyle.define([
    {
      tag: [tags.keyword, tags.modifier, tags.operatorKeyword],
      color: "var(--keyword)",
    },
    {
      tag: [
        tags.typeName,
        tags.tagName,
        tags.function(tags.variableName),
        tags.definition(tags.propertyName),
      ],
      color: "var(--function)",
    },
    {
      tag: [tags.string, tags.regexp, tags.attributeValue],
      color: "var(--string)",
    },
    {
      tag: [tags.number, tags.bool, tags.null, tags.atom],
      color: "var(--literal)",
    },
    { tag: tags.comment, color: "rgb(var(--ink-faint))", fontStyle: "italic" },
    { tag: tags.heading, fontWeight: "bold" },
    { tag: tags.link, textDecoration: "underline" },
  ]),
);

export interface EditorCommands {
  undo: () => void;
  redo: () => void;
  focus: () => void;
  find: () => void;
}
interface ViewProps {
  label: string;
  value: string;
  language: Syntax | "text";
  wrap: boolean;
  disabled: boolean;
  onChange: (value: string) => void;
  commands: RefObject<EditorCommands | null>;
  report: (position: {
    line: number;
    column: number;
    undo: boolean;
    redo: boolean;
  }) => void;
  onLanguageError: (language: Syntax) => void;
}

export default function SourceView({
  label,
  value,
  language,
  wrap,
  disabled,
  onChange,
  commands,
  report,
  onLanguageError,
}: ViewProps) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const initial = useRef(value);
  const callbacks = useRef({ report, onChange, onLanguageError });
  useEffect(() => {
    callbacks.current = { report, onChange, onLanguageError };
  }, [report, onChange, onLanguageError]);
  const { syntax, mode, editable, wrapping } = useRef({
    syntax: new Compartment(),
    mode: new Compartment(),
    editable: new Compartment(),
    wrapping: new Compartment(),
  }).current;

  useEffect(() => {
    const editor = new EditorView({
      parent: host.current!,
      doc: initial.current,
      extensions: [
        history(),
        highlightSpecialChars(),
        highlight,
        EditorView.contentAttributes.of({
          "aria-label": label,
          "aria-multiline": "true",
          spellcheck: "false",
          autocapitalize: "off",
          autocorrect: "off",
        }),
        syntax.of([]),
        mode.of([]),
        editable.of([]),
        wrapping.of([]),
        keymap.of([...defaultKeymap, ...historyKeymap, ...searchKeymap]),
        EditorView.updateListener.of((update) => {
          if (!update.docChanged && !update.selectionSet) return;
          const { state } = update;
          const head = state.selection.main.head;
          const line = state.doc.lineAt(head);
          callbacks.current.report({
            line: line.number,
            column: head - line.from + 1,
            undo: undoDepth(state) > 0,
            redo: redoDepth(state) > 0,
          });
          if (
            update.docChanged &&
            !update.transactions.some((t) => t.annotation(Transaction.remote))
          )
            callbacks.current.onChange(state.doc.toString());
        }),
      ],
    });
    view.current = editor;
    commands.current = {
      undo: () => {
        undo(editor);
        editor.focus();
      },
      redo: () => {
        redo(editor);
        editor.focus();
      },
      find: () => {
        openSearchPanel(editor);
      },
      focus: () => editor.focus(),
    };
    return () => {
      commands.current = null;
      view.current = null;
      editor.destroy();
    };
  }, [label, commands, syntax, mode, editable, wrapping]);

  useEffect(() => {
    const editor = view.current;
    if (!editor || editor.state.doc.toString() === value) return;
    editor.dispatch({
      changes: { from: 0, to: editor.state.doc.length, insert: value },
      annotations: [
        Transaction.remote.of(true),
        Transaction.addToHistory.of(false),
      ],
    });
  }, [value]);

  useEffect(() => {
    view.current?.dispatch({
      effects: [
        editable.reconfigure([
          EditorState.readOnly.of(disabled),
          EditorView.editable.of(!disabled),
        ]),
        wrapping.reconfigure(wrap ? EditorView.lineWrapping : []),
      ],
    });
  }, [disabled, wrap, editable, wrapping]);

  useEffect(() => {
    const editor = view.current!;
    let cancelled = false;
    const code: Extension[] = [
      lineNumbers(),
      foldGutter({
        markerDOM(open) {
          const marker = document.createElement("span");
          marker.dataset.fold = open ? "open" : "closed";
          marker.title = open ? "Fold code" : "Unfold code";
          return marker;
        },
      }),
      highlightActiveLine(),
      highlightActiveLineGutter(),
      highlightSelectionMatches(),
      indentOnInput(),
      bracketMatching(),
      closeBrackets(),
      indentUnit.of(language === "python" ? "    " : "  "),
      Prec.high(
        keymap.of([...closeBracketsKeymap, ...foldKeymap, indentWithTab]),
      ),
      placeholder("Paste or write your code here…"),
    ];
    editor.dispatch({
      effects: [
        syntax.reconfigure([]),
        mode.reconfigure(
          language === "text"
            ? placeholder("Paste or write your text here…")
            : code,
        ),
      ],
    });
    if (language !== "text")
      void loaders[language]()
        .then((extension) => {
          if (!cancelled)
            editor.dispatch({ effects: syntax.reconfigure(extension) });
        })
        .catch(() => {
          if (!cancelled) callbacks.current.onLanguageError(language);
        });
    return () => {
      cancelled = true;
    };
  }, [language, mode, syntax]);

  return <div ref={host} data-mode={language === "text" ? "text" : "code"} />;
}
