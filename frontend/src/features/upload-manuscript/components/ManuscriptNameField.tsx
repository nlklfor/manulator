"use client";

import { useState } from "react";
import TextField from "@/features/auth/components/TextField";

interface ManuscriptNameFieldProps {
  id: string;
  defaultValue: string;
  disabled?: boolean;
}

// Native form validation blocks empty and whitespace-only names before any API call.
// Show that failure beside the field instead of the browser's validation tooltip.
export function ManuscriptNameField({ id, defaultValue, disabled }: ManuscriptNameFieldProps) {
  const [error, setError] = useState<string | null>(null);

  return (
    <TextField
      id={id}
      name="title"
      label="Name"
      required
      pattern=".*\S.*"
      maxLength={200}
      defaultValue={defaultValue}
      disabled={disabled}
      error={error}
      onInvalid={(event) => {
        event.preventDefault();
        setError("Enter a manuscript name.");
        event.currentTarget.focus();
      }}
      onChange={(event) => {
        if (event.currentTarget.value.trim()) setError(null);
      }}
    />
  );
}
