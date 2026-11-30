"use client";

// ModelSettingsPanel — the Models page: which model each step uses (saved as soon as it is
// picked), and the providers the models come from. Paid providers (Claude, Gemini, OpenAI) list
// their current models with the user's own key; Ollama lists the models running on this computer.
import { useCallback, useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import { Toast } from "@/components/ui/Toast";
import { ApiError } from "@/lib/api/client";
import {
  getModelCatalog,
  getModelSettings,
  modelLabel,
  PAID_PROVIDERS,
  saveModelSettings,
  type ModelCatalog,
  type ModelSettings,
  type ModelSettingsUpdate,
  type ModelTask,
  type ProviderId,
} from "../api/modelSettings";
import { ModelPicker } from "./ModelPicker";
import { ProviderCard } from "./ProviderCard";

const TASKS: { task: ModelTask; label: string; hint: string; needsVision: boolean }[] = [
  {
    task: "classifier_model",
    label: "Classify pages",
    hint: "Suggests document type, century, script, language and region from the page image.",
    needsVision: true,
  },
  {
    task: "summary_model",
    label: "Summarize pages",
    hint: "Writes a short summary of the translation.",
    needsVision: false,
  },
];

interface ToastState {
  message: string;
  variant: "success" | "error";
}

// The backend's reason when it refused (e.g. "Unknown model"), else a general message
function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && typeof error.detail === "string") return error.detail;
  return fallback;
}

export function ModelSettingsPanel() {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [savingTask, setSavingTask] = useState<ModelTask | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);

  useEffect(() => {
    getModelSettings()
      .then(setSettings)
      .catch(() => setLoadError(true));
    getModelCatalog()
      .then(setCatalog)
      .catch(() => setLoadError(true));
  }, []);

  // The models change when a key is added or Ollama is started, so the list can be reloaded
  async function refreshCatalog() {
    setRefreshing(true);
    try {
      setCatalog(await getModelCatalog());
    } catch {
      setToast({ message: "Could not reload the models.", variant: "error" });
    } finally {
      setRefreshing(false);
    }
  }

  async function save(update: ModelSettingsUpdate, message: string): Promise<boolean> {
    try {
      setSettings(await saveModelSettings(update));
      setToast({ message, variant: "success" });
      return true;
    } catch (error) {
      setToast({
        message: errorMessage(error, "Could not save. Please try again."),
        variant: "error",
      });
      return false;
    }
  }

  async function pickModel(task: ModelTask, label: string, model: string) {
    setSavingTask(task);
    const name = model ? modelLabel(model) : "the server default";
    await save({ [task]: model }, `${label} now uses ${name}`);
    setSavingTask(null);
  }

  // A new key changes which models the provider lists, so the list is loaded again
  async function saveKey(provider: Exclude<ProviderId, "ollama">, name: string, key: string) {
    const saved = await save(
      { [PAID_PROVIDERS[provider].keyField]: key },
      key ? `${name} key saved` : `${name} key removed`,
    );
    if (saved) await refreshCatalog();
    return saved;
  }

  const closeToast = useCallback(() => setToast(null), []);

  if (loadError) {
    return (
      <p role="alert" className="text-sm text-mt-danger-fg">
        Could not load your model settings. Please reload the page.
      </p>
    );
  }
  if (!settings || !catalog) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading">
        <div className="h-[124px] animate-pulse rounded-mt-xl bg-mt-sunken" />
        <div className="grid gap-3 sm:grid-cols-2">
          {[0, 1, 2, 3].map((n) => (
            <div key={n} className="h-[118px] animate-pulse rounded-mt-lg bg-mt-sunken" />
          ))}
        </div>
      </div>
    );
  }

  // Providers whose models can be picked: a key is saved and accepted, or Ollama is running
  const connected = catalog.providers
    .filter((provider) => provider.status === "connected" || provider.status === "running")
    .map((provider) => provider.id);

  return (
    <>
      <section aria-labelledby="steps-title" className="flex flex-col gap-2">
        <h2 id="steps-title" className="text-[13px] font-semibold text-mt-text-muted">
          Steps
        </h2>
        {connected.length === 0 && (
          <p
            role="note"
            className="flex items-center gap-2 rounded-mt-md border border-mt-accent/30 bg-mt-accent-soft px-3 py-2 text-xs text-mt-accent-text"
          >
            <KeyRound className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Only the server default can be used now. Add an API key under Providers, or start
            Ollama, to pick other models.
          </p>
        )}
        <div className="divide-y divide-mt-border rounded-mt-xl border border-mt-border bg-mt-surface">
          {TASKS.map(({ task, label, hint, needsVision }) => (
            <div
              key={task}
              className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0">
                <label htmlFor={`picker-${task}`} className="text-sm font-medium text-mt-text">
                  {label}
                </label>
                <p className="text-xs text-mt-text-muted">{hint}</p>
              </div>
              <ModelPicker
                id={`picker-${task}`}
                label={label}
                value={settings[task] ?? ""}
                catalog={catalog}
                needsVision={needsVision}
                connected={connected}
                saving={savingTask === task}
                onPick={(model) => void pickModel(task, label, model)}
              />
            </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="providers-title" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <h2 id="providers-title" className="text-[13px] font-semibold text-mt-text-muted">
            Providers
          </h2>
          <p className="text-xs text-mt-text-subtle">
            Paid models run with your own key: you pay the provider. Keys are saved encrypted.
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {catalog.providers.map((provider) => (
            <ProviderCard
              key={provider.id}
              provider={provider}
              settings={settings}
              refreshing={refreshing}
              onRefresh={() => void refreshCatalog()}
              onSaveKey={(key) =>
                provider.id === "ollama"
                  ? Promise.resolve(false)
                  : saveKey(provider.id, provider.name, key)
              }
            />
          ))}
        </div>
      </section>

      {toast && <Toast message={toast.message} variant={toast.variant} onClose={closeToast} />}
    </>
  );
}
