"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { useFormStatus } from "react-dom";
import { conductFindings, NOT_TEXT_FIELDS } from "@/lib/profile/conduct";

const TEXT_TYPES = new Set(["text", "search", ""]);

/** Conduct-wording phrases in the form's free-text fields (links, phones, emails, dates and times are skipped). */
function formFindings(form: HTMLFormElement): string[] {
  const fields = form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea");
  const hits = [...fields].flatMap((field) => {
    const key = field.name || field.dataset.field || "";
    if (NOT_TEXT_FIELDS.has(key)) return [];
    if (field instanceof HTMLInputElement && !TEXT_TYPES.has(field.getAttribute("type") ?? "")) return [];
    return conductFindings(field.value);
  });
  return [...new Set(hits)];
}

function SaveButton({ label }: { label: string }) {
  const { pending } = useFormStatus();
  return (
    <button className="primary-button fit" type="submit" disabled={pending} aria-busy={pending}>
      {label}
    </button>
  );
}

/**
 * One profile tab's form. Warns while typing when free text claims a success
 * rate, a percentage or a guaranteed result; the backend refuses it anyway.
 */
export function ProfileSectionForm({
  action,
  section,
  saveLabel,
  warning,
  children,
}: {
  action: (formData: FormData) => Promise<void>;
  section: string;
  saveLabel: string;
  /** Template with {phrases}. */
  warning: string;
  children: ReactNode;
}) {
  const [phrases, setPhrases] = useState<string[]>([]);
  const check = (event: FormEvent<HTMLFormElement>) => setPhrases(formFindings(event.currentTarget));

  return (
    <form action={action} className="profile-form profile-section-form" onInput={check} onChange={check}>
      <input type="hidden" name="section" value={section} />
      {children}
      {phrases.length > 0 ? (
        <p className="conduct-warning" role="alert">
          {warning.replace("{phrases}", phrases.map((phrase) => `“${phrase}”`).join(", "))}
        </p>
      ) : null}
      <div className="confirm-actions">
        <SaveButton label={saveLabel} />
      </div>
    </form>
  );
}
