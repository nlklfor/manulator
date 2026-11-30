import { ModelSettingsPanel } from "@/features/models/components/ModelSettingsPanel";

export default function ModelsPage() {
  return (
    <main className="min-h-screen">
      <header className="flex flex-col gap-1 px-10 pt-9 pb-5">
        <h1 className="text-[28px] leading-9 font-semibold text-mt-text">
          Models &amp; evaluation
        </h1>
        <p className="text-sm text-mt-text-muted">
          Choose the models that classify and summarize your pages.
        </p>
      </header>
      <div className="flex max-w-[800px] flex-col gap-5 px-10 pb-10">
        <ModelSettingsPanel />
      </div>
    </main>
  );
}
