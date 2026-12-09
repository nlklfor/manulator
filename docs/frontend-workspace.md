# Workspace page (frontend)

The workspace is the detail view of one manuscript page. It opens when a user clicks a page in the library (`/manuscript/<id>`). The scanned image is on the left, the transcription is on the right.

The page calls the backend to run handwriting recognition, then displays the saved transcription for editing. The recognition model is configured by the ML service; the workspace does not offer a model selector.

## Files

| File                                                           | Purpose                                                                                       |
| -------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `src/app/(dashboard)/manuscript/[id]/page.tsx`                 | Route. Awaits `params` (a Promise in Next.js 15+) and renders `WorkspacePage`.                |
| `src/features/workspace/components/WorkspacePage.tsx`          | Top bar (breadcrumb, status, Re-transcribe, Export) and the two panels. Holds the `lines`.    |
| `src/features/workspace/components/ImageViewer.tsx`            | Left panel: zoom in/out, fit, drag to pan.                                                    |
| `src/features/workspace/components/TranscriptionPanel.tsx`     | Right panel: transcription controls, "transcribing" state, filter tabs.                        |
| `src/features/workspace/components/TranscriptionLines.tsx`     | The editable list of lines (select, edit, keyboard navigation).                               |
| `src/features/workspace/types.ts`                              | `TranscriptionLine`, the shape of one line.                                                   |
| `src/features/upload-manuscript/context/LibraryContext.tsx`    | Shares the library state with every page through `useLibrary()`.                              |
| `src/app/providers.tsx`                                        | Client wrapper that mounts `LibraryProvider`. Used in the dashboard layout.                   |
| `src/features/upload-manuscript/components/ManuscriptCard.tsx` | The card image and name link to `/manuscript/<id>`. The delete button stays outside the link. |

## Shared library state

The library page and the workspace must read the same list of uploaded pages. Each call to `useFileSelection()` creates its own copy of the state, so components use `useLibrary()` instead. `LibraryProvider` is mounted through `providers.tsx` in `src/app/(dashboard)/layout.tsx`, so it lives for as long as the user is inside the dashboard: it survives navigation between the library and the workspace, it is not created on the sign-in pages (no requests before login), and it is discarded when the user leaves the dashboard (for example on logout).

The library is loaded from the backend (`GET /api/upload-manuscripts`) when the dashboard opens, so a page refresh keeps it, and the workspace works for any saved manuscript. While the list is loading, the workspace shows "Loading manuscript…" instead of "Manuscript not found". The saved `status` and `transcription` (with the latest corrections) come from the same response.

## States of the right panel

The panel follows the status of the page (`LibraryEntry.status`):

1. `uploaded`: "Not transcribed yet" and the **Transcribe page** button.
2. `transcribing`: a spinner while the model works.
3. `transcribed` or `corrected`: the list of lines. Click a line to select it, click again or press Enter to edit, arrow up/down move. With **Highlight uncertain words** on, words with a confidence below 50% are underlined and tinted. The **Needs review** tab shows only lines that still have uncertain words. Corrected lines (lines with `original_text`) are tinted green with a green bar on the left (the bar stays when the line is selected), and the header counts the corrected lines.

**Re-transcribe** (top bar, only after a transcription) clears the lines and goes back to state 1.

## Transcription flow

The **Transcribe page** button calls `handleTranscribe` in `WorkspacePage.tsx`. It sends the manuscript id and the transcription plan to `POST /api/process-manuscripts/{id}`. The ML service uses its configured recognition model; no model id is sent by the frontend.

The result updates the shared library transcription and status. Saved lines survive navigation and reload through the backend. If recognition fails, the page returns to the uploaded state and shows an error with a **Try again** button.

## Export

The **Export** button opens a dialog with a **Download PDF** option containing all available saved results, plus a separate UTF-8 `.txt` download for each available result: transcription, translation and summary. The dialog lists exactly what the PDF includes; missing results are not generated automatically. Transcription lines and translated parts are exported in reading order. Transcriptions include saved corrections, not the model's original reading or pending suggestions. Save any open line edits before exporting.

The button stays disabled when there is no saved text or a processing step is running. Downloads are created locally in the browser, without an extra backend or ML request. The PDF library (`jsPDF`) is loaded only on request. The PDF uses A4 pages, wrapping, page numbers and embedded Junicode/IBM Plex Sans fonts from `public/fonts/export/` (with their SIL OFL licenses). PDF file names use the manuscript title; text file names also have a `-transcription`, `-translation` or `-summary` suffix. PAGE XML is not supported.

## Not done yet

- **PDF preview:** PDFs show a placeholder instead of the page. The plan is to convert PDFs to images in the backend. Only the first page of a PDF is used.
