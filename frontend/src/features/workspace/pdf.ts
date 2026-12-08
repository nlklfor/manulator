import { jsPDF } from "jspdf";
import type { TextExport } from "./export";

export interface PdfFonts {
  body: string;
  heading: string;
}

async function loadFont(path: string): Promise<string> {
  const response = await fetch(path);
  if (!response.ok) throw new Error("Could not load the PDF fonts. Please try again.");
  const bytes = new Uint8Array(await response.arrayBuffer());
  return Array.from(bytes, (byte) => String.fromCharCode(byte)).join("");
}

export async function loadPdfFonts(): Promise<PdfFonts> {
  const [body, heading] = await Promise.all([
    loadFont("/fonts/export/Junicode-Regular.ttf"),
    loadFont("/fonts/export/IBMPlexSans-SemiBold.ttf"),
  ]);
  return { body, heading };
}

// Text is drawn directly (never interpreted as HTML), with embedded fonts so
// accents and Latin manuscript characters remain selectable in the PDF.
export function createManuscriptPdf(title: string, files: TextExport[], fonts: PdfFonts): jsPDF {
  if (files.length === 0) throw new Error("There is no saved text to export yet.");
  const pdf = new jsPDF({ unit: "mm", format: "a4", compress: true, putOnlyUsedFonts: true });
  pdf.addFileToVFS("Junicode.ttf", fonts.body);
  pdf.addFont("Junicode.ttf", "Junicode", "normal");
  pdf.addFileToVFS("IBMPlexSans.ttf", fonts.heading);
  pdf.addFont("IBMPlexSans.ttf", "IBMPlexSans", "normal");
  pdf.setProperties({ title, subject: "Saved manuscript results", creator: "Manulator" });

  const margin = 20;
  const width = pdf.internal.pageSize.getWidth();
  const height = pdf.internal.pageSize.getHeight();
  const textWidth = width - margin * 2;
  const bottom = height - 24;
  let y = 22;

  function brand() {
    pdf.setFont("IBMPlexSans", "normal").setFontSize(9).setTextColor("#8a3624");
    pdf.text("manulator", margin, y);
    y += 12;
  }

  function ensureSpace(required: number) {
    if (y + required <= bottom) return;
    pdf.addPage();
    y = 20;
    brand();
  }

  function writeText(text: string, size: number, lineHeight: number, heading = false) {
    const font = heading ? "IBMPlexSans" : "Junicode";
    pdf.setFont(font, "normal").setFontSize(size).setTextColor("#24211c");
    for (const paragraph of text.replace(/\r\n?/g, "\n").split("\n")) {
      const wrapped: string[] = pdf.splitTextToSize(paragraph || " ", textWidth);
      for (const line of wrapped) {
        ensureSpace(lineHeight);
        // A new page draws the small brand header in a different font.
        pdf.setFont(font, "normal").setFontSize(size).setTextColor("#24211c");
        pdf.text(line, margin, y);
        y += lineHeight;
      }
    }
  }

  brand();
  writeText(title, 20, 9);
  y += 3;
  writeText("Saved manuscript results", 10, 6);
  y += 8;

  for (const file of files) {
    ensureSpace(28);
    writeText(file.label, 14, 8, true);
    pdf.setDrawColor("#d8cfc0").setLineWidth(0.3);
    pdf.line(margin, y - 3, width - margin, y - 3);
    y += 4;
    writeText(file.text.replace(/\n$/, ""), 11, 6);
    y += 10;
  }

  const pageCount = pdf.getNumberOfPages();
  for (let page = 1; page <= pageCount; page++) {
    pdf.setPage(page);
    pdf.setFont("IBMPlexSans", "normal").setFontSize(8).setTextColor("#756d61");
    pdf.text(`Page ${page} of ${pageCount}`, width - margin, height - 12, { align: "right" });
  }
  return pdf;
}
