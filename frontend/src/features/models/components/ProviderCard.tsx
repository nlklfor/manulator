"use client";

// ProviderCard — one provider on the Models page: whether it can be used, how many models it
// has, and (for paid providers) the user's API key, added or replaced right in the card.
import { useState } from "react";
import type { SubmitEvent } from "react";
import { ExternalLink, KeyRound, RotateCw, Trash2 } from "lucide-react";
import { PAID_PROVIDERS, type ModelSettings, type Provider } from "../api/modelSettings";
import { PROVIDER_TAG } from "./ModelPicker";

const STATUS: Record<Provider["status"], { label: string; className: string }> = {
  connected: { label: "Connected", className: "bg-mt-success-bg text-mt-success-fg" },
  running: { label: "Running", className: "bg-mt-success-bg text-mt-success-fg" },
  no_key: { label: "No key", className: "bg-mt-neutral-bg text-mt-neutral-fg" },
  rejected: { label: "Key rejected", className: "bg-mt-danger-bg text-mt-danger-fg" },
  error: { label: "Unavailable", className: "bg-mt-warning-bg text-mt-warning-fg" },
  offline: { label: "Offline", className: "bg-mt-neutral-bg text-mt-neutral-fg" },
};

const SMALL_BUTTON =
  "inline-flex h-8 items-center gap-1.5 rounded-mt-md px-2.5 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-45";

interface ProviderCardProps {
  provider: Provider;
  settings: ModelSettings;
  refreshing: boolean;
  onSaveKey: (key: string) => Promise<boolean>; // "" removes the key; true when saved
  onRefresh: () => void;
}

export function ProviderCard({
  provider,
  settings,
  refreshing,
  onSaveKey,
  onRefresh,
}: ProviderCardProps) {
  const status = STATUS[provider.status];
  const paid = provider.id === "ollama" ? null : PAID_PROVIDERS[provider.id];
  const keyHint = paid ? settings[paid.hint] : null;
  const usable = provider.status === "connected" || provider.status === "running";

  let detail: string;
  if (usable) {
    const count = provider.models.length;
    detail = `${count} model${count === 1 ? "" : "s"} available`;
  } else if (provider.status === "no_key") {
    detail = "Add your key to load and use its models.";
  } else if (provider.status === "offline") {
    detail = "Start Ollama on this computer, then refresh.";
  } else {
    detail = provider.message ?? "Could not load the models.";
  }

  return (
    <article className="flex flex-col gap-3 rounded-mt-lg border border-mt-border bg-mt-surface p-4">
      <header className="flex items-center gap-2">
        <span
          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${PROVIDER_TAG[provider.id]}`}
        >
          {provider.id}
        </span>
        <h3 className="text-sm font-semibold text-mt-text">{provider.name}</h3>
        <span
          className={`ml-auto rounded-full px-2 py-0.5 text-[11px] font-medium ${status.className}`}
        >
          {status.label}
        </span>
      </header>
      <p
        className={`text-xs ${provider.status === "rejected" || provider.status === "error" ? "text-mt-danger-fg" : "text-mt-text-muted"}`}
      >
        {detail}
      </p>

      {paid ? (
        <KeyEditor
          providerName={provider.name}
          keyHint={keyHint}
          placeholder={paid.placeholder}
          keyUrl={paid.keyUrl}
          onSaveKey={onSaveKey}
        />
      ) : (
        <div className="flex items-center justify-between gap-2">
          <code className="truncate rounded bg-mt-sunken px-1.5 py-0.5 font-mono text-[11px] text-mt-text-muted">
            ollama pull qwen3-vl
          </code>
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className={`${SMALL_BUTTON} border border-mt-border-strong bg-mt-raised text-mt-text hover:bg-mt-hover`}
          >
            <RotateCw
              className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>
      )}
    </article>
  );
}

interface KeyEditorProps {
  providerName: string;
  keyHint: string | null; // last 4 characters of the saved key, null = none
  placeholder: string;
  keyUrl: string;
  onSaveKey: (key: string) => Promise<boolean>;
}

// Shows the saved key (only its end) with Replace / Remove, or a field to add one
function KeyEditor({ providerName, keyHint, placeholder, keyUrl, onSaveKey }: KeyEditorProps) {
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const [saving, setSaving] = useState(false);

  async function send(value: string) {
    setSaving(true);
    const saved = await onSaveKey(value);
    setSaving(false);
    if (saved) {
      setKey("");
      setEditing(false);
    }
  }

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (key.trim()) void send(key.trim());
  }

  if (editing) {
    return (
      <form onSubmit={handleSubmit} className="flex flex-col gap-1.5">
        <div className="flex gap-1.5">
          <input
            type="password"
            value={key}
            onChange={(event) => setKey(event.target.value)}
            onKeyDown={(event) => event.key === "Escape" && setEditing(false)}
            placeholder={placeholder}
            aria-label={`${providerName} API key`}
            autoComplete="off"
            spellCheck={false}
            maxLength={300}
            autoFocus
            className="h-8 min-w-0 flex-1 rounded-mt-md border border-mt-border-strong bg-mt-raised px-2.5 font-mono text-xs text-mt-text focus:outline-2 focus:outline-mt-accent"
          />
          <button
            type="submit"
            disabled={!key.trim() || saving}
            className={`${SMALL_BUTTON} bg-mt-accent text-mt-accent-fg hover:bg-mt-accent-hover`}
          >
            {saving ? "Saving…" : "Save"}
          </button>
          <button
            type="button"
            onClick={() => setEditing(false)}
            className={`${SMALL_BUTTON} text-mt-text-muted hover:bg-mt-hover`}
          >
            Cancel
          </button>
        </div>
        <a
          href={keyUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 self-start text-[11px] text-mt-accent-text hover:underline"
        >
          Get a {providerName} key
          <ExternalLink className="h-3 w-3" aria-hidden="true" />
        </a>
      </form>
    );
  }

  return (
    <div className="flex items-center gap-1.5">
      {keyHint ? (
        <>
          <span className="inline-flex items-center gap-1 font-mono text-xs text-mt-text-muted">
            <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
            {keyHint}
          </span>
          <button
            type="button"
            onClick={() => setEditing(true)}
            className={`${SMALL_BUTTON} ml-auto border border-mt-border-strong bg-mt-raised text-mt-text hover:bg-mt-hover`}
          >
            Replace
          </button>
          <button
            type="button"
            onClick={() => void send("")}
            disabled={saving}
            aria-label={`Remove the ${providerName} key`}
            title="Remove key"
            className={`${SMALL_BUTTON} text-mt-text-muted hover:bg-mt-danger-bg hover:text-mt-danger-fg`}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </>
      ) : (
        <button
          type="button"
          onClick={() => setEditing(true)}
          className={`${SMALL_BUTTON} bg-mt-accent text-mt-accent-fg hover:bg-mt-accent-hover`}
        >
          <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
          Add key
        </button>
      )}
    </div>
  );
}
