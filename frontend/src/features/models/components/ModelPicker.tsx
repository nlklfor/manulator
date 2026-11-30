"use client";

// ModelPicker — a searchable list of models for one step. Type to filter; arrow keys and Enter
// choose; a typed model name that is not listed (e.g. a brand-new model) can be used too.
// Models of a provider without a key are shown, but cannot be picked until the key is added.
import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Check, ChevronsUpDown, ImageIcon, Loader2, Search } from "lucide-react";
import {
  MODEL_NAME,
  modelLabel,
  providerOf,
  type ModelCatalog,
  type ProviderId,
} from "../api/modelSettings";

interface Option {
  value: string; // "" = the server's model
  label: string;
  detail?: string; // e.g. the model id under its name
  group: string;
  provider: ProviderId | null;
  vision: boolean | null;
  disabledReason?: string; // why it cannot be picked now
}

interface ModelPickerProps {
  id: string;
  label: string; // for screen readers, e.g. "Classify pages"
  value: string; // the saved model, "" = the server's model
  catalog: ModelCatalog;
  needsVision: boolean; // classifying reads the page image
  connected: ProviderId[]; // providers whose models can be used (key saved / Ollama running)
  saving: boolean;
  onPick: (model: string) => void;
}

export const PROVIDER_TAG: Record<ProviderId, string> = {
  claude: "bg-[#d97757]/15 text-[#b4532f] dark:text-[#e8a38a]",
  gemini: "bg-[#4285f4]/15 text-[#1a5fd0] dark:text-[#8ab4f8]",
  openai: "bg-mt-neutral-bg text-mt-neutral-fg",
  ollama: "bg-mt-success-bg text-mt-success-fg",
};

export function ModelPicker({
  id,
  label,
  value,
  catalog,
  needsVision,
  connected,
  saving,
  onPick,
}: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  // Every model, grouped by provider, with the reason it cannot be picked (if any)
  const allOptions = useMemo<Option[]>(() => {
    const options: Option[] = [
      {
        value: "",
        label: "Server default",
        detail: modelLabel(catalog.default),
        group: "",
        provider: null,
        vision: null,
      },
    ];
    for (const provider of catalog.providers) {
      for (const model of provider.models) {
        let disabledReason: string | undefined;
        if (!connected.includes(provider.id)) disabledReason = "Add key";
        else if (needsVision && model.vision === false) disabledReason = "No images";
        options.push({
          value: model.id,
          label: model.label,
          detail: model.label !== modelLabel(model.id) ? modelLabel(model.id) : undefined,
          group: provider.name,
          provider: provider.id,
          vision: model.vision,
          disabledReason,
        });
      }
    }
    return options;
  }, [catalog, connected, needsVision]);

  // The options that match the search, plus "Use <typed name>" for a model that is not listed
  const options = useMemo<Option[]>(() => {
    const words = query.trim().toLowerCase();
    const matching = words
      ? allOptions.filter((option) =>
          `${option.label} ${option.value} ${option.group}`.toLowerCase().includes(words),
        )
      : allOptions;
    const typed = query.trim();
    if (!MODEL_NAME.test(typed) || allOptions.some((option) => option.value === typed)) {
      return matching;
    }
    const provider = providerOf(typed);
    const typedOption: Option = {
      value: typed,
      label: `Use “${modelLabel(typed)}”`,
      detail: "Not in the list",
      group: "Typed name",
      provider,
      vision: null,
      disabledReason: provider && !connected.includes(provider) ? "Add key" : undefined,
    };
    return [...matching, typedOption];
  }, [allOptions, query, connected]);

  const current = allOptions.find((option) => option.value === value);
  const currentProvider = value ? providerOf(value) : null;

  // Close when clicking outside
  useEffect(() => {
    if (!open) return;
    function handleClick(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  function openList() {
    setQuery("");
    setActive(
      Math.max(
        0,
        allOptions.findIndex((option) => option.value === value),
      ),
    );
    setOpen(true);
    // Focus the search after the list is shown
    requestAnimationFrame(() => inputRef.current?.focus());
  }

  function choose(option: Option) {
    if (option.disabledReason) return;
    setOpen(false);
    if (option.value !== value) onPick(option.value);
  }

  // Arrow keys skip models that cannot be picked
  function move(step: number) {
    if (options.length === 0) return;
    let next = active;
    for (let i = 0; i < options.length; i++) {
      next = (next + step + options.length) % options.length;
      if (!options[next].disabledReason) break;
    }
    setActive(next);
    document.getElementById(`${listId}-${next}`)?.scrollIntoView({ block: "nearest" });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      move(1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      move(-1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (options[active]) choose(options[active]);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  return (
    <div ref={rootRef} className="relative w-full sm:w-[320px]">
      <button
        id={id}
        type="button"
        onClick={() => (open ? setOpen(false) : openList())}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`${label}: ${current?.label ?? modelLabel(value)}`}
        disabled={saving}
        className="flex h-9 w-full items-center gap-2 rounded-mt-md border border-mt-border-strong bg-mt-raised px-2.5 text-left text-sm text-mt-text hover:bg-mt-hover focus-visible:outline-2 focus-visible:outline-mt-accent disabled:opacity-60"
      >
        {currentProvider ? (
          <span
            className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${PROVIDER_TAG[currentProvider]}`}
          >
            {currentProvider}
          </span>
        ) : (
          <span className="shrink-0 rounded bg-mt-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-mt-accent-text uppercase">
            Default
          </span>
        )}
        <span className="min-w-0 flex-1 truncate">
          {value ? (current?.label ?? modelLabel(value)) : modelLabel(catalog.default)}
        </span>
        {saving ? (
          <Loader2
            className="h-4 w-4 shrink-0 animate-spin text-mt-text-subtle"
            aria-hidden="true"
          />
        ) : (
          <ChevronsUpDown className="h-4 w-4 shrink-0 text-mt-text-subtle" aria-hidden="true" />
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-30 mt-1.5 w-full min-w-[300px] overflow-hidden rounded-mt-lg border border-mt-border bg-mt-surface shadow-lg sm:w-[380px]">
          <div className="flex items-center gap-2 border-b border-mt-border px-3">
            <Search className="h-4 w-4 shrink-0 text-mt-text-subtle" aria-hidden="true" />
            <input
              ref={inputRef}
              role="combobox"
              aria-expanded="true"
              aria-controls={listId}
              aria-activedescendant={options[active] ? `${listId}-${active}` : undefined}
              aria-label={`Search models for ${label}`}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Search, or type a model name…"
              spellCheck={false}
              className="h-10 w-full bg-transparent text-sm text-mt-text outline-none placeholder:text-mt-text-subtle"
            />
          </div>
          <ul
            id={listId}
            role="listbox"
            aria-label={label}
            className="max-h-80 overflow-y-auto py-1"
          >
            {options.length === 0 && (
              <li className="px-3 py-6 text-center text-sm text-mt-text-subtle">
                No model matches. Type a full name, e.g. openai:gpt-5.5
              </li>
            )}
            {options.map((option, index) => {
              const showGroup = option.group && option.group !== options[index - 1]?.group;
              const selected = option.value === value;
              return (
                <li key={`${option.group}-${option.value}`} role="presentation">
                  {showGroup && (
                    <div className="flex items-baseline justify-between gap-2 px-3 pt-2.5 pb-1">
                      <span className="text-[11px] font-semibold tracking-wide text-mt-text-subtle uppercase">
                        {option.group}
                      </span>
                      {/* A locked group says how to unlock it */}
                      {option.provider && !connected.includes(option.provider) && (
                        <span className="text-[11px] text-mt-text-subtle">
                          {option.provider === "ollama"
                            ? "Start Ollama to use"
                            : "Add a key under Providers to use"}
                        </span>
                      )}
                    </div>
                  )}
                  <div
                    id={`${listId}-${index}`}
                    role="option"
                    aria-selected={selected}
                    aria-disabled={Boolean(option.disabledReason)}
                    onMouseEnter={() => setActive(index)}
                    onClick={() => choose(option)}
                    className={`mx-1 flex cursor-pointer items-center gap-2 rounded-mt-md px-2 py-1.5 text-sm ${
                      index === active && !option.disabledReason ? "bg-mt-hover" : ""
                    } ${option.disabledReason ? "cursor-not-allowed opacity-50" : "text-mt-text"}`}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{option.label}</span>
                      {option.detail && (
                        <span className="block truncate font-mono text-[11px] text-mt-text-subtle">
                          {option.detail}
                        </span>
                      )}
                    </span>
                    {option.vision && (
                      <ImageIcon
                        className="h-3.5 w-3.5 shrink-0 text-mt-text-subtle"
                        aria-label="Reads images"
                      />
                    )}
                    {option.disabledReason && (
                      <span className="shrink-0 rounded bg-mt-neutral-bg px-1.5 py-0.5 text-[10px] text-mt-neutral-fg">
                        {option.disabledReason}
                      </span>
                    )}
                    {selected && (
                      <Check className="h-4 w-4 shrink-0 text-mt-accent-text" aria-hidden="true" />
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
