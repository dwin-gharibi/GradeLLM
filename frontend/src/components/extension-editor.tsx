"use client";
import { useState } from "react";
import clsx from "clsx";
import {
  ClipboardList,
  FileSearch,
  ListOrdered,
  Play,
  TextSearch,
} from "lucide-react";
import { Icon } from "@/components/icon";
import {
  Button,
  Field,
  FormErrors,
  TextArea,
  TextInput,
  Toggle,
  SelectInput,
} from "@/components/panels/form";
import { Dialog } from "@/components/ui/dialog";
import { request, type InspectorDescription } from "@/lib/api";
import { useAction } from "@/lib/use-action";
import {
  types,
  route,
  path,
  refresh,
  type Definition,
  type Template,
  type Kind,
} from "@/lib/extensions";
interface ToolOption {
  name: string;
  inputs: string[];
}
function lines(value: string) {
  return value
    .split("\n")
    .map((term) => term.trim())
    .filter(Boolean);
}

export default function Editor({
  kind,
  existing,
  template,
  inspectors,
  skills,
  onClose,
}: {
  kind: Kind;
  existing?: Definition;
  template?: Template;
  inspectors: InspectorDescription[];
  skills: Definition[];
  onClose: () => void;
}) {
  const source = existing ?? template;
  const [title, setTitle] = useState(source?.title ?? "");
  const [description, setDescription] = useState(source?.description ?? "");
  const [instructions, setInstructions] = useState(source?.instructions ?? "");
  const [terms, setTerms] = useState(source?.terms.join("\n") ?? "");
  const [avoid, setAvoid] = useState(source?.avoid_terms?.join("\n") ?? "");
  const [wholeWord, setWholeWord] = useState(
    source?.match_mode === "whole_word",
  );
  const [sensitive, setSensitive] = useState(source?.case_sensitive ?? false);
  const [preview, setPreview] = useState<{
    input: string;
    findings: string[];
  }>();
  const [checking, setChecking] = useState(false);
  const [checks, setChecks] = useState(source?.checks ?? []);
  const [filter, setFilter] = useState("");
  const [sample, setSample] = useState(source?.sample ?? "");
  const [endpoint, setEndpoint] = useState(existing?.endpoint ?? "");
  const [token, setToken] = useState("");
  const [clear, setClear] = useState(false);
  const [tool, setTool] = useState(existing?.remote_tool ?? "");
  const [args, setArgs] = useState(
    JSON.stringify(existing?.arguments ?? {}, null, 2),
  );
  const [tools, setTools] = useState<ToolOption[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [discovering, setDiscovering] = useState(false);
  const action = useAction<Definition>();
  const busy = action.busy || discovering || checking;
  const secret = clear ? { token: "" } : token ? { token } : {};
  const inputs = tools?.find((item) => item.name === tool)?.inputs;
  const phrases = lines(terms);
  const avoided = lines(avoid);
  const allTerms = [...phrases, ...avoided];
  const unique = new Set(
    allTerms.map((term) => (sensitive ? term : term.toLowerCase())),
  );
  const custom = skills.filter((item) => item.is_active);
  const options = [
    ...custom.map((item) => ({ ...item, filename: "custom skill" })),
    ...inspectors,
  ];
  const selected = checks.flatMap((key) =>
    options.filter((item) => item.name === key),
  );
  const missing = checks.filter(
    (key) => !options.some((item) => item.name === key),
  );
  const formats = new Set(
    selected
      .filter((item) => !item.name.startsWith("custom_"))
      .map((item) => item.filename.split(".").pop()?.toLowerCase()),
  );
  const visible = options.filter((item) =>
    [item.title, item.description, item.filename]
      .join(" ")
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  );

  function checkIssue() {
    if (kind === "mcp") return "";
    if (kind === "skill") {
      if (!allTerms.length || allTerms.length > 20)
        return "Enter 1–20 terms across both lists.";
      if (unique.size !== allTerms.length)
        return "Use each term only once across both lists.";
      if (allTerms.some((term) => [...term].length > 96))
        return "Shorten terms to 96 characters or fewer.";
    }
    if (kind === "plugin") {
      if (!checks.length) return "Choose at least one inspection or skill.";
      if (missing.length)
        return "Remove unavailable checks or resume the skills first.";
    }
    return sample.trim() ? "" : "Add sample text to try this check.";
  }

  const ruleIssue = checkIssue();
  const issue =
    !title.trim() || !description.trim()
      ? "Enter a title and description."
      : ruleIssue;
  const definition =
    kind === "skill"
      ? {
          terms: phrases,
          avoid_terms: avoided,
          case_sensitive: sensitive,
          match_mode: wholeWord ? "whole_word" : "substring",
        }
      : { checks };
  const input = JSON.stringify({ kind, ...definition, sample });
  async function runSample() {
    if (busy || ruleIssue || kind === "mcp") return;
    setPreview(undefined);
    setError(null);
    setChecking(true);
    try {
      const result = await request<{ findings: string[] }>(route + "preview/", {
        method: "POST",
        body: input,
      });
      setPreview({ input, findings: result.findings });
    } catch (e) {
      setError(e);
    } finally {
      setChecking(false);
    }
  }
  async function discover() {
    setError(null);
    setDiscovering(true);
    setTools(null);
    try {
      const data = await request<{ tools: ToolOption[] }>(route + "discover/", {
        method: "POST",
        body: JSON.stringify({ endpoint, id: existing?.id, ...secret }),
      });
      setTools(data.tools);
      if (!data.tools.some((item) => item.name === tool))
        setTool(data.tools[0]?.name ?? "");
    } catch (e) {
      setError(e);
    } finally {
      setDiscovering(false);
    }
  }
  async function save() {
    if (busy || issue) return;
    setError(null);
    let argumentsObject;
    if (kind === "mcp") {
      try {
        argumentsObject = JSON.parse(args);
        if (
          !argumentsObject ||
          typeof argumentsObject !== "object" ||
          Array.isArray(argumentsObject)
        )
          throw Error();
      } catch {
        setError(Error("Enter a JSON object for the arguments."));
        return;
      }
    }
    const config =
      kind === "mcp"
        ? { endpoint, remote_tool: tool, arguments: argumentsObject, ...secret }
        : { ...definition, sample, instructions };
    await action.run(
      () =>
        request<Definition>(existing ? path(existing) : route, {
          method: existing ? "PATCH" : "POST",
          body: JSON.stringify({ title, description, kind, ...config }),
        }),
      {
        success: existing ? "Extension saved." : "Extension created.",
        failure: "Could not save the extension",
        revalidate: refresh,
        onDone: onClose,
        onError: setError,
      },
    );
  }
  return (
    <Dialog
      open
      variant="sheet"
      size="lg"
      dismissable={!busy}
      closeOnBackdrop={false}
      onClose={onClose}
      title={
        existing
          ? "Edit " + existing.title
          : template
            ? "Customize a copy"
            : types[kind].button
      }
      description={
        template
          ? "Save a separate definition. Existing reviewers keep their original tools."
          : types[kind].description
      }
      footer={
        <div className="flex w-full flex-wrap items-center justify-end gap-2">
          {issue && (
            <span className="me-auto min-w-0 flex-1 basis-32 text-xs text-ink-muted">
              {issue}
            </span>
          )}
          <Button disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={busy || !!issue} tone="primary" onClick={save}>
            <Icon name={existing ? "save" : "plus"} size={15} />
            {action.busy
              ? "Saving…"
              : existing
                ? "Save changes"
                : "Create extension"}
          </Button>
        </div>
      }
    >
      <fieldset
        disabled={busy}
        aria-label="Extension details"
        className="min-w-0 space-y-4 [overflow-wrap:anywhere]"
      >
        <Field label="Title">
          {(props) => (
            <TextInput
              {...props}
              maxLength={96}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Description"
          hint="Describe what this tool checks and when to use it."
        >
          {(props) => (
            <TextArea
              {...props}
              rows={2}
              maxLength={480}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          )}
        </Field>
        {kind === "skill" && (
          <fieldset className="min-w-0 space-y-3 border-t border-line pt-4">
            <legend className="sr-only">Matching rules</legend>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold">
                <TextSearch size={16} aria-hidden /> Matching rules
              </h3>
              <span className="text-xs tabular-nums text-ink-muted">
                {allTerms.length} of 20 terms
              </span>
            </div>
            <div className="grid min-w-0 gap-3 sm:grid-cols-2">
              <Field label="Required terms">
                {(props) => (
                  <TextArea
                    {...props}
                    rows={4}
                    value={terms}
                    onChange={(event) => setTerms(event.target.value)}
                    placeholder={"Methods\nResults"}
                  />
                )}
              </Field>
              <Field label="Terms to avoid">
                {(props) => (
                  <TextArea
                    {...props}
                    rows={4}
                    value={avoid}
                    onChange={(event) => setAvoid(event.target.value)}
                    placeholder={"TODO\nInsert text here"}
                  />
                )}
              </Field>
            </div>
            <p className="text-xs text-ink-muted">
              Use either list or both. Enter one word or phrase per line, up to
              96 characters each.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Toggle
                label="Whole words only"
                checked={wholeWord}
                onChange={setWholeWord}
                hint={
                  wholeWord
                    ? "“art” matches “art.” and skips “part”."
                    : "“art” also matches “part”."
                }
              />
              <Toggle
                label="Case sensitive"
                checked={sensitive}
                onChange={setSensitive}
                hint={
                  sensitive
                    ? "“SQL” and “sql” are distinct."
                    : "“SQL” and “sql” count as the same term."
                }
              />
            </div>
          </fieldset>
        )}
        {kind === "plugin" && (
          <fieldset className="min-w-0 space-y-2 border-t border-line pt-4">
            <legend className="sr-only">Inspections</legend>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold">
                <ListOrdered size={17} aria-hidden /> Checks in this plugin
              </h3>
              <span className="text-xs text-ink-muted">
                {checks.length} of 4 selected
              </span>
            </div>
            <p className="text-xs leading-relaxed text-ink-muted">
              Combine installed inspections and active workspace skills. Each
              check reads the same file in the order you choose.
            </p>
            {options.length > 6 && (
              <TextInput
                type="search"
                aria-label="Find an inspection"
                placeholder="Find a skill, inspection or file type"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
            )}
            {visible.length === 0 && (
              <p className="text-sm text-ink-muted">No matching inspections.</p>
            )}
            <div className="grid max-h-60 gap-x-2 overflow-auto border-y border-line py-1 sm:grid-cols-2">
              {visible.map((item) => (
                <label
                  key={item.name}
                  title={item.description}
                  className={clsx(
                    "flex min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 py-2 text-[13px] has-[:disabled]:cursor-default",
                    checks.includes(item.name)
                      ? "bg-accent-soft"
                      : "hover:bg-surface-muted",
                  )}
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 accent-[rgb(var(--accent))]"
                    aria-label={item.title}
                    checked={checks.includes(item.name)}
                    disabled={checks.length >= 4 && !checks.includes(item.name)}
                    onChange={(e) => {
                      if (e.target.checked) {
                        setChecks([...checks, item.name]);
                        if (!sample) setSample(item.sample);
                      } else
                        setChecks(checks.filter((name) => name !== item.name));
                    }}
                  />
                  <span className="min-w-0">
                    <span className="block font-medium">{item.title}</span>
                    <span className="block text-xs text-ink-muted">
                      {item.name.startsWith("custom_")
                        ? "Workspace skill"
                        : item.filename}
                    </span>
                  </span>
                  {checks.includes(item.name) && (
                    <span aria-hidden className="ms-auto text-xs text-accent">
                      {checks.indexOf(item.name) + 1}
                    </span>
                  )}
                </label>
              ))}
            </div>
            {formats.size > 1 && (
              <p className="rounded-lg bg-warn-soft p-2 text-xs text-warn">
                These checks use different sample formats. Make sure the same
                file works for every selected check.
              </p>
            )}
            {checks.length > 0 && (
              <ol className="space-y-1.5">
                {checks.map((key, index) => {
                  const label =
                    options.find((i) => i.name === key)?.title ??
                    skills.find((i) => i.name === key)?.title ??
                    "Unavailable check";
                  return (
                    <li
                      key={key}
                      className="flex flex-wrap items-center gap-2 rounded-lg bg-surface-muted px-3 py-1 text-xs"
                    >
                      <span className="me-auto">
                        {index + 1}. {label}
                        {missing.includes(key) && (
                          <span className="ms-1 text-warn">Unavailable</span>
                        )}
                      </span>
                      {([-1, 1] as const).map((step) => {
                        const next = index + step;
                        return (
                          <button
                            type="button"
                            key={step}
                            disabled={next < 0 || next >= checks.length}
                            aria-label={`Move ${label} ${step < 0 ? "up" : "down"}`}
                            className="rounded-md px-2 py-1.5 text-accent hover:bg-accent-soft disabled:opacity-40"
                            onClick={() => {
                              const ordered = checks.slice();
                              ordered.splice(index, 1);
                              ordered.splice(next, 0, key);
                              setChecks(ordered);
                            }}
                          >
                            <Icon name={step < 0 ? "up" : "down"} size={16} />
                          </button>
                        );
                      })}
                      <button
                        type="button"
                        className="rounded-md p-1.5 text-bad"
                        aria-label={"Remove " + label}
                        onClick={() =>
                          setChecks(checks.filter((k) => k !== key))
                        }
                      >
                        <Icon name="close" size={16} />
                      </button>
                    </li>
                  );
                })}
              </ol>
            )}
          </fieldset>
        )}
        {kind !== "mcp" ? (
          <div className="space-y-3 border-t border-line pt-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <FileSearch size={16} aria-hidden /> Try your check
            </h3>
            <Field
              label="Sample text"
              hint="Everyone with access to Skill Lab can see the sample. Use a public example."
            >
              {(props) => (
                <TextArea
                  {...props}
                  maxLength={4096}
                  rows={5}
                  className="font-mono"
                  value={sample}
                  onChange={(e) => setSample(e.target.value)}
                />
              )}
            </Field>
            {kind === "plugin" && selected.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-ink-muted">
                  Replace sample with
                </span>
                {selected.map((item) => (
                  <button
                    key={item.name}
                    type="button"
                    disabled={item.sample === sample}
                    className="rounded-md border border-line px-2 py-1 text-xs text-accent hover:bg-accent-soft disabled:text-ink-muted"
                    onClick={() => setSample(item.sample)}
                  >
                    {item.title}
                  </button>
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={runSample} disabled={busy || !!ruleIssue}>
                <Play size={14} aria-hidden />{" "}
                {checking ? "Checking…" : "Run sample"}
              </Button>
              <span className="text-xs text-ink-muted">
                Preview findings without saving.
              </span>
            </div>
            {preview && (
              <div role="status" className="text-[13px]">
                {preview.input === input ? (
                  <>
                    <p className="flex items-center gap-1.5 font-medium">
                      <ClipboardList size={15} aria-hidden /> Sample findings (
                      {preview.findings.length})
                    </p>
                    <ul className="mt-1 max-h-56 divide-y divide-line overflow-auto">
                      {preview.findings.map((finding, index) => (
                        <li key={index} className="py-1.5 text-ink-muted">
                          {finding}
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <p className="text-ink-muted">
                    Your check changed. Run the sample again for current
                    findings.
                  </p>
                )}
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="rounded-lg bg-warn-soft p-3 text-xs leading-relaxed text-warn">
              Only connect trusted servers. A read-only annotation is a server
              claim. The agent can call this tool with the fixed arguments below
              and see its text response.
            </div>
            <Field
              label="MCP endpoint"
              hint="Streamable HTTP over HTTPS. Keep secrets out of the URL."
            >
              {(props) => (
                <TextInput
                  {...props}
                  type="url"
                  placeholder="https://example.org/mcp"
                  value={endpoint}
                  disabled={discovering}
                  onChange={(e) => {
                    setEndpoint(e.target.value);
                    setToken("");
                    setTools(null);
                    setTool("");
                  }}
                />
              )}
            </Field>
            <Field
              label="Bearer token"
              hint={
                existing?.has_token
                  ? "Stored. Leave blank to keep it at this endpoint."
                  : "Optional. Stored encrypted and never shown again."
              }
            >
              {(props) => (
                <TextInput
                  {...props}
                  type="password"
                  autoComplete="new-password"
                  disabled={clear || discovering}
                  value={token}
                  onChange={(e) => {
                    setToken(e.target.value);
                    setTools(null);
                  }}
                />
              )}
            </Field>
            {existing?.has_token && (
              <Toggle
                label="Clear stored token"
                checked={clear}
                onChange={(value) => {
                  setClear(value);
                  setTools(null);
                  setToken("");
                }}
              />
            )}
            <Button onClick={discover} disabled={busy || !endpoint}>
              {discovering ? "Checking…" : "Discover read-only tools"}
            </Button>
            {tools?.length === 0 && (
              <p role="status" className="text-xs text-warn">
                This server advertised no tools with readOnlyHint enabled.
              </p>
            )}
            <Field
              label="Remote tool"
              hint={
                inputs?.length
                  ? "Inputs · " + inputs.join(", ")
                  : "GradeLLM verifies that the tool is marked read-only before each call."
              }
            >
              {(props) =>
                tools?.length ? (
                  <SelectInput
                    {...props}
                    value={tool}
                    onChange={(e) => setTool(e.target.value)}
                  >
                    {tools.map((item) => (
                      <option key={item.name} value={item.name}>
                        {item.name}
                      </option>
                    ))}
                  </SelectInput>
                ) : (
                  <TextInput
                    {...props}
                    value={tool}
                    onChange={(e) => setTool(e.target.value)}
                  />
                )
              }
            </Field>
            <Field
              label="Fixed JSON arguments"
              hint="Use non-sensitive values. The agent cannot add arguments or send files."
            >
              {(props) => (
                <TextArea
                  {...props}
                  className="font-mono"
                  maxLength={4096}
                  rows={4}
                  value={args}
                  onChange={(e) => setArgs(e.target.value)}
                />
              )}
            </Field>
          </>
        )}
        {kind !== "mcp" && (
          <Field
            label="Reviewer instructions"
            hint="Optional guidance for the reviewer. Skill Lab previews only the file checks."
          >
            {(props) => (
              <TextArea
                {...props}
                rows={3}
                maxLength={4096}
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="Cite the lines that support each finding and explain how they affect the rubric."
              />
            )}
          </Field>
        )}
        <FormErrors error={error} />
      </fieldset>
    </Dialog>
  );
}
