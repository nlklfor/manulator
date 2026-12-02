"use client";

// ClassFields — the 5 classes of a page (document type, century, script, language, region),
// shared by the upload and the edit form. Each one is chosen from its list (constants/classes.ts).
// Document type is required, the others may stay "Unknown".
// While the classifier reads the page, empty fields say "Detecting…".
import type { UploadDetails } from "../api/uploadImage";
import { CLASS_FIELDS, CLASS_VALUES, REQUIRED_CLASSES, type ClassName } from "../constants/classes";

export type { ClassName };
export type ClassValues = Pick<UploadDetails, ClassName>;

export const EMPTY_CLASSES: ClassValues = {
  documentType: "",
  century: "",
  script: "",
  language: "",
  region: "",
};

const LABELS: Record<ClassName, string> = {
  documentType: "Document type",
  century: "Century",
  script: "Script",
  language: "Language",
  region: "Region",
};

interface ClassFieldsProps {
  idPrefix: string; // keeps the ids unique when both forms exist on one page
  values: ClassValues;
  onChange: (name: ClassName, value: string) => void;
  disabled?: boolean;
  detecting?: boolean; // the classifier is reading the page
}

export function ClassFields({
  idPrefix,
  values,
  onChange,
  disabled,
  detecting = false,
}: ClassFieldsProps) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {CLASS_FIELDS.map((name) => {
        const id = `${idPrefix}-${name}`;
        const value = values[name];
        const required = REQUIRED_CLASSES.includes(name);
        const options = CLASS_VALUES[name];
        // A value saved before the lists were fixed stays visible until the user changes it
        const allOptions = value && !options.includes(value) ? [value, ...options] : options;
        const emptyLabel = detecting && !value ? "Detecting…" : required ? "Choose…" : "Unknown";
        return (
          // Document type is the most important class, so it gets the full width
          <div key={name} className={name === "documentType" ? "col-span-2" : undefined}>
            <label htmlFor={id} className="block text-sm font-medium text-mt-text">
              {LABELS[name]}
            </label>
            <select
              id={id}
              name={name}
              value={value}
              required={required}
              onChange={(event) => onChange(name, event.target.value)}
              disabled={disabled}
              className={`mt-1.5 w-full rounded-mt-md border border-mt-border-strong bg-mt-raised px-3 py-2 text-sm outline-none transition focus:border-mt-accent focus:ring-2 focus:ring-mt-accent/20 disabled:opacity-60 ${
                value ? "text-mt-text" : "text-mt-text-subtle"
              }`}
            >
              {/* A required list cannot be set back to empty once chosen */}
              <option value="" disabled={required && Boolean(value)}>
                {emptyLabel}
              </option>
              {allOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </div>
        );
      })}
    </div>
  );
}
