"use client";
import { JudgeChart, Gauge } from "@/components/result-flow";
import { ExtensionHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import Link from "next/link";
import { BookOpen, Plus, Settings2 } from "lucide-react";
import {
  JudgeIdentity,
  JudgePicker,
  panelDefaults,
} from "@/components/judge-picker";
import {
  AppliedCriterion,
  CriterionPicker,
  type CriterionCopy,
} from "./criterion-picker";
import {
  Attachments,
  FileReadings,
  OCR_LANGUAGES,
  fileKind,
  type Inspection,
} from "./attachments";
import SourceEditor from "@/components/source-editor";
import { Notice } from "@/components/notice";

import { useCallback, useEffect, useRef, useState } from "react";
import useSWR from "swr";
import clsx from "clsx";

import {
  Card,
  ConfidenceBar,
  ErrorNote,
  Loading,
} from "@/components/primitives";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
} from "@/components/panels/form";
import {
  api,
  ApiError,
  fetcher,
  request,
  type Me,
  type JudgeDescription,
  type JudgeAsk,
  type Judgement,
  type JudgeVerdict,
  type OcrLanguage,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";
import { judgeSource } from "@/lib/judge-source";
import {
  JUDGE_MODES,
  PROFILE_LIST,
  judgeProfiles,
  type JudgeProfile,
} from "@/lib/judge-profiles";

const STRATEGIES = [
  { name: "weighted", label: "Weighted by confidence" },
  { name: "mean", label: "Mean" },
  { name: "median", label: "Median" },
  { name: "min", label: "Lowest" },
  { name: "max", label: "Highest" },
];

const examples = [
  [
    "Writing",
    "Does the argument connect each claim to a specific piece of evidence? Identify any unsupported claims.",
  ],
  [
    "Code",
    "Does the implementation cover the required behavior and handle edge cases? Refer to the relevant lines.",
  ],
  [
    "Presentation",
    "Can the audience identify the central idea and follow how each example supports it?",
  ],
];

function encodeFile(
  file: File,
): Promise<{ path: string; content_base64: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      resolve({
        path: file.name,
        content_base64: String(reader.result).split(",", 2)[1],
      });
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.readAsDataURL(file);
  });
}

export default function JudgePage() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const mayJudge =
    permissions.includes("*") || permissions.includes("run.execute");
  const mayInspect =
    permissions.includes("*") || permissions.includes("rubric.read");
  const catalogue = useSWR<{
    judges: JudgeDescription[];
    default_judges: string[];
    max_panel_size?: number;
  }>(mayInspect ? "/judges/" : null, fetcher);
  const profiles = useSettingsList<JudgeProfile>(
    mayInspect ? PROFILE_LIST : null,
  );
  const [profileId, setProfileId] = useState("");
  const [revision, setRevision] = useState("");
  const activeProfiles = (profiles.data?.results ?? []).filter(
    (row) => row.is_active,
  );
  const profile = activeProfiles.find((row) => row.id === profileId);
  const changed = !!profile && !!revision && profile.updated_at !== revision;

  const [criterion, setCriterion] = useState("");
  const [picking, setPicking] = useState(false);
  const [copied, setCopied] = useState<CriterionCopy | null>(null);
  const [text, setText] = useState("");
  const [mediaMode, setMediaMode] = useState<"native" | "sampled">("native");
  const [imageMode, setImageMode] = useState<"native" | "ocr">("native");
  const [ocrLanguage, setOcrLanguage] = useState<OcrLanguage>("eng");
  const [files, setFiles] = useState<File[]>([]);
  const [maxScore, setMaxScore] = useState(10);
  const [mode, setMode] = useState("balanced");
  const [strategy, setStrategy] = useState("weighted");
  const [guidance, setGuidance] = useState("");
  const [seed, setSeed] = useState("0");
  const [refresh, setRefresh] = useState(false);
  const [choice, setChoice] = useState<string[] | null>(null);
  const [result, setResult] = useState<Judgement | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [recording, setRecording] = useState(false);
  const [inspecting, setInspecting] = useState(false);
  const [inspection, setInspection] = useState<Inspection[] | null>(null);
  const [inspectError, setInspectError] = useState<unknown>(null);
  const [showEditor, setShowEditor] = useState(true);
  const resultPanel = useRef<HTMLDivElement>(null);
  const requestVersion = useRef(0);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const judge = params.get("judge");
    const saved = params.get("profile");
    if (saved) setProfileId(saved);
    else if (judge) setChoice([judge]);
  }, []);
  useEffect(() => {
    if (profile && !revision) setRevision(profile.updated_at);
  }, [profile, revision]);
  useEffect(() => {
    if (result) {
      resultPanel.current?.focus({ preventScroll: true });
      resultPanel.current?.scrollIntoView({ block: "start" });
    }
  }, [result]);

  const action = useAction<Judgement>();
  const judges = catalogue.data?.judges ?? [];
  const usable = judges.filter((judge) => judge.available);
  const defaults = panelDefaults(catalogue.data?.default_judges ?? [], usable);
  const chosen = choice ?? defaults.selected;
  const selected = profileId ? (profile ? [profile.base_judge] : []) : chosen;
  const profileJudge = judges.find(
    (judge) => judge.name === profile?.base_judge,
  );
  const unavailable = selected.filter(
    (name) => !usable.some((judge) => judge.name === name),
  );
  const invalidScore = !Number.isFinite(maxScore) || maxScore < 0.01;
  const invalidSeed = !Number.isSafeInteger(Number(seed)) || !seed.trim();
  const resetResult = useCallback(() => {
    requestVersion.current++;
    setResult(null);
    setError(null);
  }, []);
  const panelVersion = JSON.stringify([
    mayInspect,
    profileId,
    profile?.updated_at,
    selected.map((name) => {
      const judge = judges.find((row) => row.name === name);
      return [name, judge?.available, judge?.provider, judge?.model];
    }),
  ]);
  useEffect(resetResult, [panelVersion, resetResult]);

  function applyCriterion(copy: CriterionCopy | null) {
    setPicking(false);
    setCopied(copy);
    setCriterion(copy?.criterion ?? "");
    setMaxScore(copy?.max_score ?? 10);
    setGuidance(copy?.guidance ?? "");
    resetResult();
  }
  function detachCriterion() {
    if (!copied) return;
    if (guidance === copied.guidance) setGuidance("");
    setCopied(null);
  }
  function selectProfile(id: string) {
    setProfileId(id);
    setRevision(activeProfiles.find((row) => row.id === id)?.updated_at ?? "");
    resetResult();
    const url = new URL(window.location.href);
    if (id) {
      url.searchParams.set("profile", id);
      url.searchParams.delete("judge");
    } else {
      url.searchParams.delete("profile");
    }
    window.history.replaceState(window.history.state, "", url);
  }
  function selectJudges(names: string[] | null) {
    setChoice(names);
    resetResult();
    const url = new URL(window.location.href);
    if (url.searchParams.has("judge")) {
      url.searchParams.delete("judge");
      window.history.replaceState(window.history.state, "", url);
    }
  }

  const uploadError =
    files.length > 8
      ? "Choose up to eight files."
      : files.some((file) => !file.size)
        ? "Remove empty files or replace them with files that contain the answer."
        : files.reduce((sum, file) => sum + file.size, 0) > 8 * 1024 * 1024
          ? "Reduce the combined file size to 8 MiB or less."
          : "";

  if (me.error) return <ErrorNote error={me.error} />;
  if (!me.data) return <Loading />;
  const kinds = files.map((file, index) => fileKind(file, inspection?.[index]));
  const hasImage = kinds.includes("image");
  const ocr = hasImage && imageMode === "ocr";
  const imageOptions = {
    image_mode: hasImage ? imageMode : undefined,
    ocr_language: ocr ? ocrLanguage : undefined,
  };
  const hasRecording = kinds.some(
    (kind) => kind === "audio" || kind === "video",
  );
  const needsPixels = hasImage && !ocr;
  const needsRecording =
    hasRecording && (mediaMode === "native" || kinds.includes("video"));
  const needsMedia = needsPixels || needsRecording;
  const requiredMedia = new Set<string>();
  if (needsPixels || (mediaMode === "sampled" && kinds.includes("video")))
    requiredMedia.add("image");
  if (mediaMode === "native") {
    if (kinds.includes("audio")) requiredMedia.add("audio");
    if (kinds.includes("video")) requiredMedia.add("video");
  }
  const mediaJudges = usable.filter(
    (judge) =>
      judge.native_media &&
      [...requiredMedia].every(
        (kind) =>
          !judge.native_media_kinds || judge.native_media_kinds.includes(kind),
      ),
  );
  const eligible = selected.filter((name) =>
    (needsMedia ? mediaJudges : usable).some((judge) => judge.name === name),
  );
  const mediaMissing = needsMedia && mayInspect && !eligible.length;
  const canRefresh = eligible.some((name) => name !== "heuristic");
  const inspectionBlocked = inspection?.some((file) => file.error);
  const failedOcrPreview =
    ocr && inspectError instanceof ApiError && inspectError.status === 400;
  const catalogLoading = mayInspect && !catalogue.data && !catalogue.error;

  function clearInspection() {
    setInspection(null);
    setInspectError(null);
  }

  async function inspect() {
    if (
      !mayInspect ||
      recording ||
      inspecting ||
      action.busy ||
      uploadError ||
      !files.length
    )
      return;
    resetResult();
    setInspecting(true);
    setInspection(null);
    setInspectError(null);
    try {
      const response = await request<{ read: Inspection[] }>("/inspect/", {
        method: "POST",
        body: JSON.stringify({
          files: await Promise.all(files.map(encodeFile)),
          ...imageOptions,
        }),
      });
      if (
        !Array.isArray(response.read) ||
        response.read.length !== files.length
      )
        throw new Error(
          "Some files were missing from the preview. Inspect the files again.",
        );
      setInspection(response.read);
    } catch (caught) {
      setInspectError(caught);
    } finally {
      setInspecting(false);
    }
  }

  async function ask() {
    if (!canSubmit) return;
    resetResult();
    const version = requestVersion.current;
    const judgement = await action.run(
      async () => {
        const input: Omit<JudgeAsk, "judges" | "mode" | "strategy"> = {
          media_mode: mediaMode,
          ...imageOptions,
          files: await Promise.all(files.map(encodeFile)),
          criterion,
          ...(mayInspect && copied
            ? { key: copied.key, title: copied.title, anchors: copied.anchors }
            : {}),
          text,
          max_score: maxScore,
          seed: Number(seed),
          guidance: guidance || undefined,
          ...(canRefresh && refresh ? { refresh: true } : {}),
        };
        if (profileId && (!profile || changed))
          throw new Error("Choose an active judge profile.");
        const response = profile
          ? await judgeProfiles.ask(profile, input)
          : await api.judge({
              ...input,
              mode,
              strategy,
              judges: mayInspect ? chosen : undefined,
            });
        if (version !== requestVersion.current)
          throw new Error(
            "The answer or judge selection changed during grading.",
          );
        if (response?.blocked) return response;
        if (!response?.verdicts?.length || !response.panel?.used?.length)
          throw new Error(
            "No judge returned a score. Check the selected judges and try again.",
          );
        if (
          mayInspect &&
          !selected.includes("heuristic") &&
          response.panel.used.includes("heuristic")
        )
          throw new Error(
            "The panel returned an unexpected offline preview. Check model availability and try again.",
          );
        return response;
      },
      {
        success: profile
          ? "Judge feedback is ready."
          : "Panel feedback is ready.",
        failure: profile
          ? "Could not use this judge profile"
          : "The panel could not be asked",
        onError: (caught) => {
          if (version !== requestVersion.current) return;
          if (profileId && caught instanceof ApiError && caught.status === 400)
            void profiles.mutate();
          if (caught instanceof ApiError && caught.status === 422) {
            const response = caught.detail as Judgement;
            if (response?.blocked && Array.isArray(response.guardrails)) {
              setResult(response);
              return;
            }
          }
          setError(caught);
        },
      },
    );
    if (judgement && version === requestVersion.current) setResult(judgement);
  }

  const missing = !criterion.trim()
    ? "Enter a criterion to start."
    : !text.trim() && !files.length
      ? "Add text, code or a file."
      : mayInspect && !profileId && !chosen.length && !catalogLoading
        ? "Select a judge to continue."
        : mayInspect &&
            selected.length > (catalogue.data?.max_panel_size ?? Infinity)
          ? "Remove judges to stay within the workspace panel limit."
          : "";
  const canSubmit =
    mayJudge &&
    (!profileId || (mayInspect && !!profile && !profiles.error && !changed)) &&
    !action.busy &&
    !recording &&
    !inspecting &&
    !inspectionBlocked &&
    !failedOcrPreview &&
    !mediaMissing &&
    !catalogLoading &&
    !catalogue.error &&
    !invalidScore &&
    !invalidSeed &&
    !unavailable.length &&
    !uploadError &&
    !missing;
  function changeFiles(next: File[]) {
    if (inspecting || action.busy) return;
    clearInspection();
    if (!next.some((file) => fileKind(file) === "image")) {
      setImageMode("native");
      setOcrLanguage("eng");
    }
    setFiles(next);
    if (!next.length || !files.length) setShowEditor(!next.length || !!text);
    resetResult();
  }

  return (
    <div className="space-y-6">
      <ExtensionHeader scene="judge" title="Judge anything">
        Evaluate one answer without creating an assignment. Describe what to
        check, then paste the answer or attach files.
      </ExtensionHeader>
      {!mayJudge && (
        <Notice tone="warning">
          Ask a workspace administrator for permission to run evaluations.
        </Notice>
      )}

      <fieldset
        disabled={action.busy}
        onChangeCapture={(event) => {
          if (
            !(event.target as HTMLElement).closest(
              "[data-source-editor], [data-judge-search]",
            )
          )
            resetResult();
        }}
        className="grid min-w-0 items-start gap-6 border-t border-line pt-5 lg:grid-cols-[minmax(0,1fr)_19rem] xl:gap-8 [overflow-wrap:anywhere]"
      >
        <div className="min-w-0 space-y-5">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                className="text-sm font-semibold"
                htmlFor="judge-criterion"
              >
                Criterion
              </label>
              {mayInspect && (
                <button
                  type="button"
                  aria-haspopup="dialog"
                  onClick={() => setPicking(true)}
                  className="ms-auto inline-flex min-h-8 items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
                >
                  <BookOpen aria-hidden size={15} /> Use rubric criterion
                </button>
              )}
              <select
                aria-label="Start with an example"
                className="min-h-7 max-w-full cursor-pointer rounded-md bg-transparent text-[13px] font-medium text-accent"
                value=""
                onChange={(e) => {
                  const example = examples.find(
                    ([label]) => label === e.target.value,
                  );
                  if (example) {
                    detachCriterion();
                    setCriterion(example[1]);
                  }
                }}
              >
                <option value="" disabled>
                  {criterion ? "Replace with example" : "Use an example"}
                </option>
                {examples.map(([label]) => (
                  <option key={label} value={label}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            <TextArea
              id="judge-criterion"
              className="[field-sizing:content] !min-h-16 max-h-64"
              rows={2}
              value={criterion}
              placeholder="What should the judge check?"
              onChange={(event) => {
                detachCriterion();
                setCriterion(event.target.value);
              }}
            />
            {mayInspect && copied && (
              <AppliedCriterion
                copy={copied}
                onClear={() => applyCriterion(null)}
              />
            )}
          </div>

          <Attachments
            onRecordingChange={setRecording}
            files={files}
            change={changeFiles}
            busy={action.busy}
            mayInspect={mayInspect}
            inspect={inspect}
            inspecting={inspecting}
            inspected={inspection}
            invalid={uploadError}
            error={inspectError}
          />
          {hasImage && (
            <div className="grid min-w-0 gap-3 sm:grid-cols-2">
              <Field
                label="Image evidence"
                hint={
                  ocr
                    ? "GradeLLM extracts words locally from each still image. Judges receive the text and file details without the pixels."
                    : "Use a multimedia judge to assess diagrams, colors and layout. For written answers, try Text only (OCR)."
                }
              >
                {(props) => (
                  <SelectInput
                    {...props}
                    value={imageMode}
                    disabled={inspecting}
                    onChange={(event) => {
                      clearInspection();
                      setImageMode(
                        event.target.value === "ocr" ? "ocr" : "native",
                      );
                    }}
                  >
                    <option value="native">Image pixels</option>
                    <option value="ocr">Text only (OCR)</option>
                  </SelectInput>
                )}
              </Field>
              {ocr && (
                <Field
                  label="OCR language"
                  hint={
                    mayInspect
                      ? "Choose the language of the writing, then inspect the files to check names, digits and units."
                      : "Choose the language of the writing. The server needs the matching language pack."
                  }
                >
                  {(props) => (
                    <SelectInput
                      {...props}
                      value={ocrLanguage}
                      disabled={inspecting}
                      onChange={(event) => {
                        clearInspection();
                        setOcrLanguage(event.target.value as OcrLanguage);
                      }}
                    >
                      {Object.entries(OCR_LANGUAGES).map(([code, label]) => (
                        <option key={code} value={code}>
                          {label}
                        </option>
                      ))}
                    </SelectInput>
                  )}
                </Field>
              )}
            </div>
          )}
          {!showEditor && (
            <Button onClick={() => setShowEditor(true)}>
              <Plus size={15} aria-hidden /> Add text or code
            </Button>
          )}
          <div className="min-w-0 space-y-2" hidden={!showEditor}>
            <p className="text-sm font-semibold">Content</p>
            <SourceEditor
              label="Content"
              value={text}
              startInCode
              disabled={action.busy}
              onChange={(value) => {
                setText(value);
                resetResult();
              }}
            />
          </div>
          {hasRecording && (
            <Field
              label="Recording evidence"
              hint="A local sample includes a transcript of the first 30 seconds of speech or up to eight video frames."
            >
              {(props) => (
                <SelectInput
                  {...props}
                  value={mediaMode}
                  onChange={(event) =>
                    setMediaMode(
                      event.target.value === "sampled" ? "sampled" : "native",
                    )
                  }
                >
                  <option value="native">Full recording</option>
                  <option value="sampled">Local sample</option>
                </SelectInput>
              )}
            </Field>
          )}

          {needsMedia && !catalogLoading && (
            <Notice
              tone={mediaMissing ? "warning" : "info"}
              title="Multimedia judge required"
            >
              {needsRecording
                ? mediaMode === "sampled"
                  ? "Sampled video frames still require a judge that sees images. "
                  : "A full recording requires a compatible judge. "
                : "Image pixels require a judge with vision. "}
              {mediaMissing
                ? mediaJudges.length
                  ? profileId
                    ? "Choose a multimedia profile or select a multimedia judge individually."
                    : `Select a multimedia judge that accepts ${[...requiredMedia].join(" and ")}.`
                  : "No multimedia judge is available. Use text evidence or replace the media with a description or transcript."
                : eligible.length < selected.length
                  ? `Only ${eligible.join(", ")} can evaluate all attached media.`
                  : "Only multimedia judges can contribute to this score."}
            </Notice>
          )}
        </div>

        <div className="min-w-0 space-y-5 border-t border-line pt-5 lg:border-s lg:border-t-0 lg:ps-6 lg:pt-0">
          <div>
            <div className="flex min-h-7 flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Judges</h2>
              <Link
                href="/judges"
                className="text-[13px] font-medium text-accent hover:underline"
              >
                Browse judges
              </Link>
            </div>
            {mayInspect && (
              <div className="my-3 min-w-0 space-y-2">
                {(profileId || activeProfiles.length > 0) && (
                  <Field label="Judge profile">
                    {(props) => (
                      <SelectInput
                        {...props}
                        value={profileId}
                        onChange={(event) => selectProfile(event.target.value)}
                      >
                        <option value="">Choose judges individually</option>
                        {profileId && !profile && (
                          <option value={profileId} disabled>
                            {profiles.isLoading
                              ? "Loading profile…"
                              : "Unavailable profile"}
                          </option>
                        )}
                        {activeProfiles.map((row) => (
                          <option key={row.id} value={row.id}>
                            {row.title} · {row.base_judge} · {row.mode}
                          </option>
                        ))}
                      </SelectInput>
                    )}
                  </Field>
                )}
                {profiles.error && (
                  <ErrorNote
                    error={profiles.error}
                    onRetry={() => void profiles.mutate()}
                  />
                )}
                {!profileId &&
                  !activeProfiles.length &&
                  profiles.data &&
                  (permissions.includes("*") ||
                    permissions.includes("rubric.write")) && (
                    <Link
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                      href="/judges?new=1"
                    >
                      <Plus size={14} aria-hidden /> Add a judge profile
                    </Link>
                  )}
              </div>
            )}
            {profileId && !mayInspect && (
              <Notice tone="warning">
                Your role cannot use saved profiles.{" "}
                <button
                  type="button"
                  className="underline"
                  onClick={() => selectProfile("")}
                >
                  Use the panel
                </button>
              </Notice>
            )}
            {!!unavailable.length &&
              !profileId &&
              !catalogLoading &&
              !catalogue.error && (
                <Notice tone="warning" className="mb-3">
                  {mayInspect
                    ? `${unavailable.join(", ")} ${unavailable.length === 1 ? "is" : "are"} unavailable.`
                    : "Your role cannot select individual judges."}{" "}
                  <button
                    type="button"
                    className="font-medium underline"
                    onClick={() =>
                      selectJudges(
                        mayInspect
                          ? chosen.filter((name) => !unavailable.includes(name))
                          : null,
                      )
                    }
                  >
                    {mayInspect ? "Remove unavailable judges" : "Use defaults"}
                  </button>
                </Notice>
              )}
            {catalogue.error ? (
              <ErrorNote
                error={catalogue.error}
                onRetry={() => void catalogue.mutate()}
              />
            ) : catalogLoading ? (
              <Loading label="Loading judges" />
            ) : !mayInspect ? (
              <p className="text-xs text-ink-muted">
                Your role uses the workspace defaults and cannot inspect files.
              </p>
            ) : profileId ? (
              profile ? (
                <div className="space-y-3 text-[13px] leading-relaxed text-ink-muted">
                  <p className="font-medium text-ink">
                    {profile.title} · {profile.mode}
                  </p>
                  {profileJudge && (
                    <div className="flex items-center gap-2.5">
                      <JudgeIdentity judge={profileJudge} />
                    </div>
                  )}
                  <div className="border-s-2 border-line-strong ps-3">
                    <p className="font-medium text-ink">Profile instructions</p>
                    <p className="mt-1 max-h-44 overflow-auto whitespace-pre-wrap">
                      {profile.instructions}
                    </p>
                  </div>
                  {!profileJudge?.available ? (
                    <Notice tone="warning">
                      {profileJudge?.reason || "The base judge is unavailable."}{" "}
                      Choose another profile or select judges individually.
                    </Notice>
                  ) : (
                    profile.base_judge === "heuristic" && (
                      <p className="text-warn">
                        The offline heuristic uses fixed rules and cannot
                        interpret custom instructions.
                      </p>
                    )
                  )}
                  {changed && (
                    <Notice tone="warning">
                      This profile changed. Check the judge and instructions
                      above before continuing.
                      <Button
                        className="mt-2"
                        onClick={() => selectProfile(profile.id)}
                      >
                        Use updated profile
                      </Button>
                    </Notice>
                  )}
                </div>
              ) : profiles.isLoading ? (
                <Loading label="Loading judge profile" />
              ) : (
                !profiles.error && (
                  <Notice tone="warning">
                    This profile is inactive or no longer available. Choose
                    another profile or select judges individually.
                  </Notice>
                )
              )
            ) : (
              <JudgePicker
                usable={usable}
                limit={catalogue.data?.max_panel_size}
                defaults={defaults}
                choice={choice}
                onChange={selectJudges}
              />
            )}
          </div>

          <div className="space-y-3 border-t border-line pt-4">
            <h2 className="text-sm font-semibold">Scoring</h2>
            <div
              className={
                profileId
                  ? ""
                  : "grid grid-cols-[minmax(4rem,1fr)_minmax(0,2fr)] gap-3"
              }
            >
              <Field label="Out of">
                {(props) => (
                  <TextInput
                    {...props}
                    type="number"
                    min={0.01}
                    step="any"
                    value={maxScore || ""}
                    onChange={(event) => {
                      const next = Number(event.target.value);
                      if (next !== maxScore) detachCriterion();
                      setMaxScore(next);
                    }}
                  />
                )}
              </Field>

              {!profileId && (
                <Field label="Mode">
                  {(props) => (
                    <SelectInput
                      {...props}
                      value={mode}
                      onChange={(event) => setMode(event.target.value)}
                    >
                      {JUDGE_MODES.map((one) => (
                        <option key={one.name} value={one.name}>
                          {one.label}
                        </option>
                      ))}
                    </SelectInput>
                  )}
                </Field>
              )}
            </div>
            {invalidScore && (
              <p role="alert" className="text-xs text-bad">
                Enter at least 0.01 points.
              </p>
            )}
            {!profileId && (
              <Field
                label="Consensus"
                hint="Choose how to combine scores when several judges respond."
              >
                {(props) => (
                  <SelectInput
                    {...props}
                    disabled={mayInspect && eligible.length < 2}
                    value={strategy}
                    onChange={(event) => setStrategy(event.target.value)}
                  >
                    {STRATEGIES.map((one) => (
                      <option key={one.name} value={one.name}>
                        {one.label}
                      </option>
                    ))}
                  </SelectInput>
                )}
              </Field>
            )}
          </div>
          <details className="border-y border-line py-1">
            <summary className="cursor-pointer text-[13px] font-medium">
              <Settings2 size={15} aria-hidden />
              Guidance and seed
            </summary>
            <div className="disclosure-body space-y-3 pb-3">
              <Field
                label="Guidance"
                hint={
                  profileId
                    ? "Add context for this answer. The saved profile instructions also apply."
                    : "Tell the judges which evidence to prioritize."
                }
              >
                {(props) => (
                  <TextArea
                    {...props}
                    rows={3}
                    value={guidance}
                    placeholder="Prioritize the learner’s approach."
                    onChange={(e) => setGuidance(e.target.value)}
                  />
                )}
              </Field>
              <Field
                label="Random seed"
                hint="Reuse the same whole number to make results more consistent on supported models."
              >
                {(props) => (
                  <TextInput
                    {...props}
                    type="number"
                    step={1}
                    value={seed}
                    onChange={(e) => setSeed(e.target.value)}
                  />
                )}
              </Field>
            </div>
          </details>
          {invalidSeed && (
            <p role="alert" className="text-xs text-bad">
              Enter a whole number for Random seed under Guidance and seed.
            </p>
          )}
          {canRefresh && (
            <div>
              <label className="flex cursor-pointer items-center gap-2 text-[13px] font-medium">
                <input
                  type="checkbox"
                  className="h-4 w-4 shrink-0"
                  aria-describedby="judge-refresh-hint"
                  checked={refresh}
                  onChange={(event) => setRefresh(event.target.checked)}
                />
                Request a fresh verdict
              </label>
              <p
                id="judge-refresh-hint"
                className="mt-1 ps-6 text-xs leading-5 text-ink-muted"
              >
                Skip cached responses. Provider charges may apply.
              </p>
            </div>
          )}
          <JudgeErrors error={error} />
          <div className="space-y-2">
            {!!eligible.length && !unavailable.length && (
              <p
                id="judge-selection"
                className="text-center text-xs leading-5 text-ink-muted"
              >
                {eligible.includes("heuristic")
                  ? "Offline preview only. No model will be called."
                  : `Grading with ${eligible.join(", ")}`}
              </p>
            )}
            <Button
              tone="primary"
              className="w-full"
              aria-describedby={
                eligible.length && !unavailable.length
                  ? "judge-selection"
                  : undefined
              }
              disabled={!canSubmit}
              onClick={ask}
            >
              <Icon name="judge" size={16} />
              {action.busy
                ? profile
                  ? "Asking the judge…"
                  : "Asking the panel…"
                : "Judge it"}
            </Button>
            {inspectionBlocked && (
              <p className="text-xs text-bad">
                Replace or remove the flagged files before grading.
              </p>
            )}
            {failedOcrPreview && (
              <p className="text-xs text-bad">
                Check the OCR language or replace the image, then inspect again.
              </p>
            )}
            {mediaMissing && (
              <p className="text-xs text-warn">
                {needsRecording
                  ? "Choose a multimedia judge or replace the recording with a transcript."
                  : "Choose a multimedia judge or use Text only (OCR)."}
              </p>
            )}
            {mayJudge && missing && (
              <p className="text-center text-xs text-ink-muted">{missing}</p>
            )}
          </div>
        </div>
      </fieldset>
      {mayInspect && picking && (
        <CriterionPicker
          onClose={() => setPicking(false)}
          onApply={applyCriterion}
        />
      )}
      {action.busy && <Loading label="Waiting for panel feedback" />}
      {result && (
        <div ref={resultPanel} tabIndex={-1} className="scroll-mt-20">
          <Result judgement={result} judges={judges} />
        </div>
      )}
    </div>
  );
}

function JudgeErrors({ error }: { error: unknown }) {
  if (
    error instanceof ApiError &&
    (error.status === 403 || error.status === 503)
  ) {
    const panel = (error.detail as Partial<Judgement> | null)?.panel;
    if (panel && Array.isArray(panel.failed) && Array.isArray(panel.refused)) {
      return (
        <Notice tone="error" title="No grade returned">
          <p>{error.message}</p>
          {[...panel.failed, ...panel.refused].map((detail, index) => (
            <p key={index} className="mt-1">
              {detail}
            </p>
          ))}
        </Notice>
      );
    }
  }
  return <FormErrors error={error} />;
}

function Result({
  judgement,
  judges,
}: {
  judgement: Judgement;
  judges: JudgeDescription[];
}) {
  const [filter, select] = useState("");
  if (judgement.blocked) {
    return (
      <Card
        title="Blocked before any judge was asked"
        subtitle="A content rule blocked this request. No model charges were incurred."
      >
        <FileReadings files={judgement.read} />
        <ul className="space-y-2">
          {judgement.guardrails.map((finding, index) => (
            <li key={index} className="well px-3 py-2.5 text-[12px]">
              <p className="font-medium">
                {String(finding.rule ?? "guardrail")}
              </p>
              <p className="mt-0.5 text-ink-muted">
                {String(finding.detail ?? "")}
              </p>
            </li>
          ))}
        </ul>
      </Card>
    );
  }

  const entries = judgement.verdicts.map((verdict, index, all) => {
    const duplicate = all.some(
      (other, i) => i !== index && other.judge === verdict.judge,
    );
    const label = duplicate ? `${verdict.judge} (${index + 1})` : verdict.judge;
    return { verdict, label };
  });
  const chosen = entries.some(({ label }) => label === filter) ? filter : "";
  const ratios = Object.fromEntries(
    entries.map(({ verdict, label }) => [
      label,
      verdict.max_score ? verdict.score / verdict.max_score : 0,
    ]),
  );
  const single = entries.length < 2;
  const cached = entries.filter(({ verdict }) => verdict.from_cache).length;
  const offline =
    judgement.panel.used.length === 1 &&
    judgement.panel.used[0] === "heuristic";
  const prefix = offline
    ? "Offline preview"
    : cached === entries.length
      ? "Cached result"
      : cached
        ? "Partly cached"
        : "";
  const sources = new Set(
    judgement.panel.used.map((name) =>
      judgeSource(name, judges.find((judge) => judge.name === name)?.provider),
    ),
  );

  return (
    <Card
      title={`${prefix ? prefix + " · " : ""}${judgement.score.toFixed(1)} of ${judgement.max_score}`}
      subtitle={
        single
          ? "One judge responded. Measuring disagreement requires at least two scores."
          : `${judgement.verdicts.length} judges · ${judgement.disagreement.toFixed(2)} disagreement · ${judgement.strategy}`
      }
    >
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        {offline ? (
          <p className="text-[13px] text-warn">
            Fixed rules produced this preview. No language model evaluated the
            answer.
          </p>
        ) : (
          <p className="text-[13px] text-ink-muted">
            {sources.size === 1 ? "Panel provider" : "Panel providers"}{" "}
            <strong className="font-medium text-ink">
              {[...sources].join(", ")}
            </strong>
            {cached > 0 && (
              <span className="mt-1 block">
                {cached === entries.length
                  ? "All scores came from saved model responses."
                  : `${cached} of ${entries.length} scores came from saved model responses.`}
              </span>
            )}
          </p>
        )}
        <FileReadings files={judgement.read} />
        <div className="well flex flex-wrap items-center gap-5 p-4">
          <Gauge
            value={judgement.ratio}
            label={+(judgement.ratio * 100).toFixed(1) + "%"}
          />
          <div className="min-w-[min(240px,100%)] flex-1">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[13px]">
              <strong>Individual scores</strong>
              {chosen && (
                <button
                  type="button"
                  className="text-accent hover:underline"
                  onClick={() => select("")}
                >
                  Show all judges
                </button>
              )}
            </div>
            <JudgeChart
              scores={ratios}
              selection={chosen}
              select={(name) => select(chosen === name ? "" : name)}
            />
            {!single && (
              <p className="mt-2 text-xs text-ink-muted">
                Select a bar to read that judge’s reasoning. The total still
                includes every judge’s score.
              </p>
            )}
          </div>
        </div>
        <ConfidenceBar value={judgement.confidence} />

        {judgement.panel.failed
          .concat(judgement.panel.refused)
          .map((detail, i) => (
            <p key={i} className="text-sm text-warn">
              {detail}
            </p>
          ))}
        {judgement.panel.unavailable.length > 0 && (
          <p className="text-[11.5px] text-warn">
            {judgement.panel.unavailable
              .map((name) => `Unavailable: ${name}`)
              .join(" · ")}
          </p>
        )}

        <ul className="space-y-3">
          {entries
            .filter(({ label }) => !chosen || chosen === label)
            .map(({ label, verdict }) => (
              <VerdictRow key={label} label={label} verdict={verdict} />
            ))}
        </ul>

        {(judgement.cost_usd > 0 || judgement.tokens_used > 0) && (
          <p className="text-[11.5px] text-ink-faint">
            ${judgement.cost_usd.toFixed(4)} · {judgement.tokens_used} tokens
          </p>
        )}
      </div>
    </Card>
  );
}

function VerdictRow({
  label,
  verdict,
}: {
  label: string;
  verdict: JudgeVerdict;
}) {
  const ratio = verdict.max_score ? verdict.score / verdict.max_score : 0;

  return (
    <li className="well px-3 py-2.5">
      <p className="flex flex-wrap items-center gap-2 text-[13px] font-medium">
        {label}
        <span
          className={clsx(
            "delta",
            ratio >= 0.7
              ? "bg-ok-soft text-ok"
              : ratio >= 0.4
                ? "bg-warn-soft text-warn"
                : "bg-bad-soft text-bad",
          )}
        >
          {verdict.score.toFixed(1)}/{verdict.max_score}
        </span>
        <span className="delta bg-surface-muted text-ink-muted">
          {Math.round(verdict.confidence * 100)}% sure
        </span>
        {verdict.from_cache && (
          <span className="delta bg-surface-muted text-ink-faint">cached</span>
        )}
      </p>
      {verdict.reasoning && (
        <p className="mt-1.5 text-[12px] leading-relaxed text-ink-muted">
          {verdict.reasoning}
        </p>
      )}
      {verdict.strengths.length > 0 && (
        <ul className="mt-2 space-y-1">
          {verdict.strengths.map((strength, index) => (
            <li key={index} className="flex gap-2 text-xs text-ok">
              <Icon name="check" size={14} className="shrink-0" /> {strength}
            </li>
          ))}
        </ul>
      )}
      {verdict.weaknesses.length > 0 && (
        <ul className="mt-2 space-y-1">
          {verdict.weaknesses.map((weakness, index) => (
            <li key={index} className="text-[11.5px] text-ink-muted">
              — {weakness}
            </li>
          ))}
        </ul>
      )}
      {verdict.citations.length > 0 && (
        <details className="mt-3 text-xs text-ink-muted">
          <summary className="cursor-pointer text-accent">
            Citations ({verdict.citations.length})
          </summary>
          <ul className="mt-2 space-y-1">
            {verdict.citations.map((citation, index) => (
              <li key={index}>
                {typeof citation === "string"
                  ? citation
                  : JSON.stringify(citation)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
