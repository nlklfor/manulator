"use client";

// TranscriptionPanel — right panel of the workspace.
// It shows one of three states, depending on the page status:
//   "uploaded"                -> empty state: pick a recognition model and start
//                                (with the error of the last run, if it failed)
//   "transcribing"            -> waiting for the HTR model
//   "transcribed"/"corrected" -> the editable list of lines
import { useState } from "react";
import { Field, Label, Switch } from "@headlessui/react";
import { CircleAlert, CircleCheck, RotateCw, ScanLine, SpellCheck, X } from "lucide-react";
import { hasTranscription } from "@/features/upload-manuscript/constants/status";
import type { UploadStatus } from "@/features/upload-manuscript/types/upload";
import type { CorrectionSuggestion } from "../api/correct-transcription";
import { hasUncertainWords, isConfidenceMissing } from "../transcription";
import type { TranscriptionLine, WordRef } from "../types";
import { NothingToReview, TranscriptionLines } from "./TranscriptionLines";

// Placeholder list. The ML team replaces it with the models the backend offers.
const HTR_MODELS = [
  { id: "default", label: "Default HTR model" },
  { id: "latin-medieval", label: "Latin medieval" },
  { id: "carolingian", label: "Carolingian minuscule" },
  { id: "gothic", label: "Gothic cursive" },
] as const;

interface TranscriptionPanelProps {
  status: UploadStatus;
  lines: TranscriptionLine[]; // filled by the transcription flow (ML team)
  selectedN: number | null;
  onSelectLine: (n: number) => void;
  focusedWord: WordRef | null;
  onFocusWord: (word: WordRef) => void;
  onSaveLine: (n: number, text: string) => Promise<void>;
  highlightUncertain: boolean;
  onHighlightUncertainChange: (show: boolean) => void;
  // Called with the id of the model the user picked
  onTranscribe: (modelId: string) => void;
  error: string | null;
  // The optional "Run correction model" step
  suggestions: CorrectionSuggestion[]; // not accepted or rejected yet
  isCorrecting: boolean;
  correctError: string | null;
  noCorrectionsFound: boolean;
  onRetryCorrection: () => void;
  onDismissNoCorrections: () => void;
  // Resolves once the line is saved, throws an Error if it could not be saved
  onAcceptSuggestion: (suggestion: CorrectionSuggestion) => Promise<void>;
  onRejectSuggestion: (suggestion: CorrectionSuggestion) => void;
}

export function TranscriptionPanel({
  status,
  lines,
  selectedN,
  onSelectLine,
  focusedWord,
  onFocusWord,
  onSaveLine,
  highlightUncertain,
  onHighlightUncertainChange,
  onTranscribe,
  error,
  suggestions,
  isCorrecting,
  correctError,
  noCorrectionsFound,
  onRetryCorrection,
  onDismissNoCorrections,
  onAcceptSuggestion,
  onRejectSuggestion,
}: TranscriptionPanelProps) {
  const [modelId, setModelId] = useState<string>(HTR_MODELS[0].id);
  const [lineFilter, setLineFilter] = useState<"all" | "review">("all");

  const isUploaded = status === "uploaded";
  const isTranscribing = status === "transcribing";
  const isTranscribed = hasTranscription(status);

  const needsReview = (l: TranscriptionLine) =>
    hasUncertainWords(l) || suggestions.some((s) => s.lineN === l.n);
  const reviewCount = lines.filter(needsReview).length;
  const correctedCount = lines.filter((l) => l.originalText !== null).length;
  const visibleLines = lineFilter === "review" ? lines.filter(needsReview) : lines;
  // Transcriptions saved before the model reported confidences have nothing to show
  const hasConfidence = lines.some((l) => l.uncertainWords !== null);
  const confidenceMissing = isConfidenceMissing(lines);
  const summary = [`${lines.length} lines`, `${correctedCount} corrected`];
  if (reviewCount > 0) summary.push(`${reviewCount} to review`);
  else if (!confidenceMissing) summary.push("all reviewed");

  return (
    <>
      {/* Panel header */}
      <div className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-mt-border px-4">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[15px] font-semibold text-mt-text">Transcription</h2>
          <span className="text-xs text-mt-text-subtle">
            {isTranscribed ? summary.join(" · ") : isTranscribing ? "Working…" : "No text yet"}
          </span>
        </div>

        {isTranscribed && (
          <div className="flex items-center gap-3">
            <Field
              disabled={!hasConfidence}
              title={
                hasConfidence
                  ? undefined
                  : confidenceMissing
                    ? "This transcription was saved without confidence values. Re-transcribe the page to get them."
                    : "There are no uncertain words left on this page."
              }
              className="flex h-8 items-center gap-2 data-disabled:opacity-50"
            >
              <Switch
                checked={highlightUncertain && hasConfidence}
                onChange={onHighlightUncertainChange}
                className="group inline-flex h-4 w-7 shrink-0 cursor-pointer items-center rounded-full bg-mt-border-strong transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-mt-accent data-checked:bg-mt-accent"
              >
                <span className="h-3 w-3 translate-x-0.5 rounded-full bg-mt-raised shadow-sm transition-transform group-data-checked:translate-x-3.5" />
              </Switch>
              <Label className="cursor-pointer text-xs text-mt-text-muted">
                Highlight uncertain words
              </Label>
            </Field>

            <div
              role="group"
              aria-label="Which lines to show"
              className="flex gap-0.5 rounded-mt-md bg-mt-sunken p-0.5"
            >
              {(["all", "review"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={lineFilter === f}
                  onClick={() => setLineFilter(f)}
                  className={`h-7 rounded px-2.5 text-xs font-medium ${
                    lineFilter === f
                      ? "bg-mt-raised text-mt-text shadow-sm"
                      : "text-mt-text-muted hover:text-mt-text"
                  }`}
                >
                  {f === "all" ? "All lines" : "Needs review"}
                  {f === "review" && (
                    <span className="ml-1 font-mono text-[10px] opacity-75">{reviewCount}</span>
                  )}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {isTranscribed && (
        <CorrectionStatus
          count={suggestions.length}
          isRunning={isCorrecting}
          error={correctError}
          noneFound={noCorrectionsFound}
          onlyUncertain={hasConfidence}
          onRetry={onRetryCorrection}
          onDismissNoneFound={onDismissNoCorrections}
        />
      )}

      {/* Empty state: nothing transcribed yet */}
      {isUploaded && (
        <div className="flex flex-1 flex-col items-center justify-center gap-4 px-8 py-12 text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-full bg-mt-accent-soft text-mt-accent-text">
            <ScanLine className="h-7 w-7" aria-hidden="true" />
          </div>
          <div className="flex flex-col items-center gap-1.5">
            <h3 className="text-lg font-semibold text-mt-text">Not transcribed yet</h3>
            <p className="max-w-xs text-sm text-mt-text-muted">
              Run handwriting recognition to find the lines of text on this page and turn them into
              an editable transcription.
            </p>
          </div>

          {/* The last run failed: the button below starts it again */}
          {error && (
            <div
              role="alert"
              className="flex w-full max-w-[320px] items-start gap-2 rounded-mt-md bg-mt-danger-bg px-3 py-2.5 text-left text-sm text-mt-danger-fg"
            >
              <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                <strong className="font-semibold">Transcription failed.</strong> {error}
              </span>
            </div>
          )}

          {/* Recognition model selector */}
          <div className="flex w-full max-w-[280px] flex-col gap-1.5 text-left">
            <label htmlFor="htr-model" className="text-sm font-medium text-mt-text">
              Recognition model
            </label>
            <div className="relative">
              <select
                id="htr-model"
                value={modelId}
                onChange={(e) => setModelId(e.target.value)}
                className="h-10 w-full cursor-pointer appearance-none rounded-mt-md border border-mt-border-strong bg-mt-raised pl-3 pr-9 text-sm text-mt-text focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-1 focus-visible:outline-mt-accent"
              >
                {HTR_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
              {/* Chevron (the native arrow is hidden by appearance-none) */}
              <svg
                className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-mt-text-muted"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                aria-hidden="true"
              >
                <path d="M6 9l6 6 6-6" />
              </svg>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onTranscribe(modelId)}
            className="inline-flex h-10 items-center gap-2 rounded-mt-md bg-mt-accent px-5 text-sm font-medium text-mt-accent-fg hover:bg-mt-accent-hover"
          >
            <ScanLine className="h-4 w-4" aria-hidden="true" />
            {error ? "Try again" : "Transcribe page"}
          </button>
          <p className="text-xs text-mt-text-subtle">Every line stays editable afterwards.</p>
        </div>
      )}

      {/* Waiting for the HTR model */}
      {isTranscribing && (
        <div
          role="status"
          className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center"
        >
          <span
            className="h-7 w-7 animate-spin rounded-full border-2 border-mt-accent border-r-transparent"
            aria-hidden="true"
          />
          <p className="text-sm font-medium text-mt-text">Transcribing…</p>
          <p className="text-xs text-mt-text-subtle">
            Waiting for the HTR model to return results.
          </p>
        </div>
      )}

      {/* Finished transcription */}
      {isTranscribed &&
        (lines.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
            <strong className="text-sm font-semibold text-mt-text">No lines of text found</strong>
            <span className="max-w-xs text-xs text-mt-text-muted">
              The model did not find any handwriting on this page. Use Re-transcribe to run it
              again.
            </span>
          </div>
        ) : visibleLines.length === 0 ? (
          <NothingToReview confidenceMissing={confidenceMissing} />
        ) : (
          <TranscriptionLines
            lines={visibleLines}
            selectedN={selectedN}
            onSelectLine={onSelectLine}
            focusedWord={focusedWord}
            onFocusWord={onFocusWord}
            onSaveLine={onSaveLine}
            suggestions={suggestions}
            onAcceptSuggestion={onAcceptSuggestion}
            onRejectSuggestion={onRejectSuggestion}
            highlightUncertain={highlightUncertain && hasConfidence}
          />
        ))}
    </>
  );
}

interface CorrectionStatusProps {
  count: number;
  isRunning: boolean;
  error: string | null;
  noneFound: boolean;
  onlyUncertain: boolean;
  onRetry: () => void;
  onDismissNoneFound: () => void;
}

function CorrectionStatus({
  count,
  isRunning,
  error,
  noneFound,
  onlyUncertain,
  onRetry,
  onDismissNoneFound,
}: CorrectionStatusProps) {
  const checked = onlyUncertain ? "in the uncertain words" : "on this page";
  const stripClass = "flex shrink-0 items-center gap-2 border-b border-mt-border px-4 py-2 text-sm";

  if (isRunning) {
    return (
      <div role="status" className={`${stripClass} bg-mt-accent-soft text-mt-accent-text`}>
        <span
          className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent"
          aria-hidden="true"
        />
        <span>
          <strong className="font-semibold">Checking transcription…</strong> The correction model is
          looking for reading errors {checked}. This can take a minute.
        </span>
      </div>
    );
  }

  if (error) {
    return (
      <div role="alert" className={`${stripClass} bg-mt-danger-bg text-mt-danger-fg`}>
        <CircleAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <strong className="font-semibold">Couldn&apos;t run the correction model.</strong> {error}
        </span>
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-mt-md border border-mt-danger-fg/40 bg-mt-raised px-2.5 text-xs font-medium text-mt-danger-fg hover:bg-mt-hover"
        >
          <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  if (noneFound) {
    return (
      <div role="status" className={`${stripClass} bg-mt-success-bg text-mt-success-fg`}>
        <CircleCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <strong className="font-semibold">No corrections found.</strong> The model did not find
          any reading errors {checked}.
        </span>
        <button
          type="button"
          onClick={onDismissNoneFound}
          aria-label="Dismiss"
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-mt-md hover:bg-black/5"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    );
  }

  if (count > 0) {
    return (
      <div role="status" className={`${stripClass} bg-mt-accent-soft text-mt-accent-text`}>
        <SpellCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          <strong className="font-semibold">
            {count} {count === 1 ? "correction" : "corrections"} left
          </strong>{" "}
          · Click a highlighted word to accept or reject it.
        </span>
      </div>
    );
  }

  return null;
}
