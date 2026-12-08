"use client";

import { useEffect, useRef, useState } from "react";
import { Download, FileText, X } from "lucide-react";
import { downloadBlob, downloadTextExport, pdfFileName, type TextExport } from "../export";

interface ExportDialogProps {
  title: string;
  files: TextExport[];
  onClose: () => void;
}

export function ExportDialog({ title, files, onClose }: ExportDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [downloadMessage, setDownloadMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCreatingPdf, setIsCreatingPdf] = useState(false);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  function handleDownload(file: TextExport) {
    setError(null);
    setDownloadMessage(null);
    try {
      downloadTextExport(file);
      setDownloadMessage(`${file.label} download started.`);
    } catch {
      setError("Could not start the download. Please try again.");
    }
  }

  async function handlePdfDownload() {
    if (isCreatingPdf) return;
    setIsCreatingPdf(true);
    setError(null);
    setDownloadMessage(null);
    try {
      // Load the PDF library and fonts only when a PDF is requested.
      const { createManuscriptPdf, loadPdfFonts } = await import("../pdf");
      const pdf = createManuscriptPdf(title, files, await loadPdfFonts());
      downloadBlob(
        pdfFileName(title),
        new Blob([pdf.output("arraybuffer")], { type: "application/pdf" }),
      );
      setDownloadMessage("PDF download started.");
    } catch {
      setError("Could not create the PDF. Please try again.");
    } finally {
      setIsCreatingPdf(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      onCancel={onClose}
      aria-labelledby="export-dialog-title"
      aria-describedby="export-dialog-description"
      className="m-auto max-h-[90vh] w-full max-w-md overflow-y-auto rounded-mt-lg border border-mt-border bg-mt-surface p-6 text-mt-text shadow-lg backdrop:bg-black/40"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="export-dialog-title" className="text-lg font-semibold">
            Export
          </h2>
          <p className="truncate text-sm text-mt-text-muted">{title}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="flex size-8 items-center justify-center rounded-mt-md text-mt-text-muted hover:bg-mt-hover"
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      </div>

      <p id="export-dialog-description" className="mt-4 text-sm text-mt-text-muted">
        Download a PDF with all available saved results, or separate text files. Save any line edits
        before exporting.
      </p>
      <button
        type="button"
        onClick={() => void handlePdfDownload()}
        disabled={isCreatingPdf || files.length === 0}
        className="mt-5 flex w-full items-center gap-3 rounded-mt-md bg-mt-accent px-4 py-3 text-left text-sm font-medium text-mt-accent-fg hover:opacity-90 disabled:cursor-wait disabled:opacity-60"
      >
        <FileText className="size-5 shrink-0" aria-hidden="true" />
        <span>
          <span className="block">{isCreatingPdf ? "Creating PDF…" : "Download PDF"}</span>
          <span className="block text-xs font-normal">
            Includes: {files.map((file) => file.label.toLowerCase()).join(", ")}
          </span>
        </span>
      </button>
      <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-mt-text-muted">
        Separate text files
      </h3>
      <div className="mt-2 flex flex-col gap-2">
        {files.map((file) => (
          <button
            key={file.kind}
            type="button"
            onClick={() => handleDownload(file)}
            className="flex items-center gap-3 rounded-mt-md border border-mt-border-strong bg-mt-raised px-4 py-3 text-left text-sm font-medium hover:bg-mt-hover"
          >
            <Download className="size-4 shrink-0" aria-hidden="true" />
            <span className="min-w-0">
              <span className="block">{file.label} (.txt)</span>
              <span className="block truncate text-xs font-normal text-mt-text-muted">
                {file.fileName}
              </span>
            </span>
          </button>
        ))}
      </div>
      {downloadMessage && (
        <p role="status" className="mt-4 text-sm text-mt-text-muted">
          {downloadMessage}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-4 text-sm text-mt-danger">
          {error}
        </p>
      )}
    </dialog>
  );
}
