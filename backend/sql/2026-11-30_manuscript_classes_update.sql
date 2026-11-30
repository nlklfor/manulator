-- Lets the backend change the classes of a manuscript (the edit form).
-- 2026-11-20_manuscript_classes.sql added the columns century, script, language and region,
-- but the backend (service_role) could only update title and document_type, so every edit
-- of a class failed with "permission denied for table manuscripts".
-- Run once in the Supabase dashboard (SQL Editor).
grant update (century, script, language, region) on table public.manuscripts to service_role;

notify pgrst, 'reload schema';
