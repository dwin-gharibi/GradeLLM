export type WorkerTask = [title: string, summary: string, example?: string];

const tasks = {
  "agent.langgraph": [
    "Agent review",
    "Coordinates reviewers and records how they reached a score.",
    "agent.graph.{criterion}",
  ],
  "archive.inspect": [
    "Archive contents",
    "Checks file paths, nested archives and expanded size.",
    "archive.entries",
  ],
  "asset.triage": [
    "File identification",
    "Identifies unknown files and flags mismatched extensions.",
    "triage.identified_as",
  ],
  "bundle.inspect": [
    "Mobile app package",
    "Checks signing, permissions and native libraries.",
    "bundle.permissions",
  ],
  "cad.inspect": [
    "CAD drawing",
    "Counts layers and identifies drawing entities.",
    "cad.layers",
  ],
  "code.metrics": [
    "Code metrics",
    "Measures lines, comments, indentation and complexity.",
    "code.complexity_estimate",
  ],
  "code.python_ast": [
    "Python structure",
    "Parses syntax and checks functions, imports and docstrings.",
    "syntax.valid",
  ],
  "code.risk": [
    "Code risk scan",
    "Flags patterns linked to security and quality issues.",
  ],
  "data.profile": [
    "Dataset quality",
    "Finds missing values, duplicate rows and mixed data types.",
    "data.missing_ratio",
  ],
  "design.figma": [
    "Figma layers",
    "Inspects frames, components, typography and colors.",
    "figma.frames",
  ],
  "doc.markdown": [
    "Markdown structure",
    "Checks heading levels and counts code blocks.",
    "md.structure_valid",
  ],
  "doc.pdf": [
    "PDF extraction",
    "Counts pages and checks for a readable text layer.",
    "pdf.has_text_layer",
  ],
  "doc.statistics": [
    "Text statistics",
    "Counts words, sentences, citations and links.",
    "doc.word_count",
  ],
  "i18n.profile": [
    "Language and readability",
    "Identifies the language and checks writing conventions.",
    "lang.readability",
  ],
  "integrity.authorship": [
    "Authorship signals",
    "Collects writing, code and image clues for human review.",
    "integrity.ai_authorship_score",
  ],
  "integrity.similarity": [
    "Submission similarity",
    "Looks for duplicate files and overlaps with other submissions.",
    "integrity.exact_duplicate",
  ],
  "judge.agentic": [
    "Sandbox review",
    "Lets a judge investigate the work with sandbox tools.",
    "agent.transcript.{criterion}",
  ],
  "judge.panel": [
    "Judge panel",
    "Combines judge assessments for a rubric criterion.",
    "judge.{criterion}",
  ],
  "judge.stage": [
    "Pipeline scoring",
    "Scores branches using results from earlier stages.",
    "judge.{criterion}",
  ],
  "media.ocr": [
    "Text recognition (OCR)",
    "Reads text from images and scanned PDF pages.",
    "ocr.text",
  ],
  "media.transcribe": [
    "Speech transcription",
    "Transcribes speech and measures pace and pauses.",
    "speech.transcript",
  ],
  "mesh.inspect": [
    "3D mesh",
    "Counts vertices and faces and checks for invalid geometry.",
    "mesh.vertices",
  ],
  "notebook.analyze": [
    "Notebook structure",
    "Reviews cell types and checks execution order.",
    "nb.execution_order_valid",
  ],
  "rules.evaluate": [
    "Rubric rules",
    "Checks submission evidence against the rubric’s rules.",
    "rule.{id}",
  ],
  "sandbox.tests": [
    "Project tests",
    "Runs the project’s tests and records pass rates and duration.",
    "tests.pass_ratio",
  ],
  "sheet.inspect": [
    "Spreadsheet formulas",
    "Finds formulas, hard-coded values and charts.",
    "sheet.formula_cells",
  ],
  "slides.inspect": [
    "Slide content",
    "Checks slide density, titles, images and speaker notes.",
    "slides.count",
  ],
  "structure.inspect": [
    "Project structure",
    "Looks for a README, tests and a license in the submitted files.",
    "structure.file_count",
  ],
  "tests.defined": [
    "Assignment tests",
    "Runs selected test suites and records each case result.",
    "tests.defined.passed",
  ],
  "web.accessibility": [
    "Web accessibility",
    "Checks headings, image descriptions and form labels.",
    "web.images_without_alt",
  ],
} satisfies Record<string, WorkerTask>;

export type WorkerName = keyof typeof tasks;

export function workerTask(id: string): WorkerTask | undefined {
  return Object.hasOwn(tasks, id) ? tasks[id as WorkerName] : undefined;
}
