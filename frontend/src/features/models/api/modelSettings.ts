import { apiFetch } from "@/lib/api/client";
import { getAuthToken } from "@/lib/auth/session";

const ENDPOINT = "/api/model-settings";

// The steps a user can pick a model for
export type ModelTask = "classifier_model" | "summary_model";
export type KeyField = "anthropic_api_key" | "gemini_api_key" | "openai_api_key";

// What the user picked. null = the server's model.
// The API keys never come back, only their last 4 characters (e.g. "…a1b2").
export interface ModelSettings {
  classifier_model: string | null;
  summary_model: string | null;
  anthropic_key_hint: string | null;
  gemini_key_hint: string | null;
  openai_key_hint: string | null;
}

// Send only what should change. A model "" goes back to the server's model,
// a key "" removes the saved key.
export type ModelSettingsUpdate = Partial<Record<ModelTask | KeyField, string>>;

// One model as its provider lists it
export interface CatalogModel {
  id: string; // what is saved, e.g. "claude-opus-5-5", "gemini:gemini-3.5-flash", "ollama:qwen3-vl"
  label: string; // e.g. "Claude Opus 5.5"
  vision: boolean | null; // reads images (needed to classify pages); null = not known
}

export type ProviderId = "claude" | "gemini" | "openai" | "ollama";

// A provider and its models, listed with the user's key
export interface Provider {
  id: ProviderId;
  name: string;
  // connected: its models, listed with the user's key; no_key: suggested models (need a key);
  // rejected: the key was not accepted; error: could not be listed; Ollama: running / offline
  status: "connected" | "no_key" | "rejected" | "error" | "running" | "offline";
  message: string | null;
  models: CatalogModel[];
}

export interface ModelCatalog {
  default: string; // the server's model
  providers: Provider[];
}

function authHeaders() {
  return { Authorization: `Bearer ${getAuthToken()}` };
}

export function getModelSettings(): Promise<ModelSettings> {
  return apiFetch<ModelSettings>(ENDPOINT, { headers: authHeaders() });
}

export function saveModelSettings(update: ModelSettingsUpdate): Promise<ModelSettings> {
  return apiFetch<ModelSettings>(ENDPOINT, {
    method: "PUT",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(update),
  });
}

export function getModelCatalog(): Promise<ModelCatalog> {
  return apiFetch<ModelCatalog>(`${ENDPOINT}/models`, { headers: authHeaders() });
}

type KeyHint = "anthropic_key_hint" | "gemini_key_hint" | "openai_key_hint";

// The paid providers: where a key is saved, and where to get one
export const PAID_PROVIDERS: Record<
  Exclude<ProviderId, "ollama">,
  { keyField: KeyField; hint: KeyHint; placeholder: string; keyUrl: string }
> = {
  claude: {
    keyField: "anthropic_api_key",
    hint: "anthropic_key_hint",
    placeholder: "sk-ant-…",
    keyUrl: "https://console.anthropic.com/settings/keys",
  },
  gemini: {
    keyField: "gemini_api_key",
    hint: "gemini_key_hint",
    placeholder: "AIza…",
    keyUrl: "https://aistudio.google.com/apikey",
  },
  openai: {
    keyField: "openai_api_key",
    hint: "openai_key_hint",
    placeholder: "sk-…",
    keyUrl: "https://platform.openai.com/api-keys",
  },
};

// Which provider a model name belongs to
export function providerOf(model: string): ProviderId | null {
  if (model.startsWith("claude-")) return "claude";
  if (model.startsWith("gemini:")) return "gemini";
  if (model.startsWith("openai:")) return "openai";
  if (model.startsWith("ollama:")) return "ollama";
  return null;
}

// "gemini:gemini-3.5-flash" -> "gemini-3.5-flash"
export function modelLabel(model: string): string {
  return model.replace(/^(gemini|openai|ollama|local):/, "");
}

// The names a model can have (the backend checks the same), e.g. for a typed name
export const MODEL_NAME =
  /^(claude-[a-z0-9.-]+|(gemini|openai):[A-Za-z0-9._-]+|ollama:[A-Za-z0-9._:/-]+)$/;
