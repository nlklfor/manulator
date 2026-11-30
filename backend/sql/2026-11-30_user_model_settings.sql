-- The models each user picked on the Models page, and their own API keys for paid models.
-- Run once in the Supabase dashboard (SQL Editor) BEFORE deploying the code that uses it:
-- without this table, classifying, summarizing and the Models page fail.

-- classifier_model / summary_model: e.g. "claude-haiku-5-5", "gemini:gemini-3.5-flash",
-- "ollama:qwen3-vl"; empty = the server's model (CLASSIFIER_MODEL in ml/.env).
-- anthropic_api_key / gemini_api_key / openai_api_key: encrypted by the backend (MODEL_KEYS_SECRET in
-- backend/.env), never stored in plain text and never sent back to the browser.
create table if not exists public.user_model_settings (
  user_id uuid primary key references auth.users (id) on delete cascade,
  classifier_model text check (char_length(classifier_model) <= 100),
  summary_model text check (char_length(summary_model) <= 100),
  anthropic_api_key text,
  gemini_api_key text,
  openai_api_key text,
  updated_at timestamptz not null default now()
);
-- For a table created before OpenAI was added
alter table public.user_model_settings add column if not exists openai_api_key text;

-- Only the backend reads and writes this table: logged-in users get no access at all,
-- so their keys can never be read from the browser, not even their own.
alter table public.user_model_settings enable row level security;
revoke all on table public.user_model_settings from anon, authenticated;
grant select, insert, update, delete on table public.user_model_settings to service_role;

notify pgrst, 'reload schema';
