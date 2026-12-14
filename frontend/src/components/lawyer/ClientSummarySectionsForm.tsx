"use client";

import type { SummaryCopy } from "@/components/lawyer/clientSummaryParts";
import { format } from "@/lib/i18n";
import {
  SECTION_HEADINGS,
  SECTION_ORDER,
  formatSummaryDate,
  type SectionDraft,
  type SectionKey,
  type SummaryLanguage,
  type SummarySectionsData,
  type VisibleSection,
} from "@/lib/summarySections";

const LIST_KEYS: ReadonlySet<SectionKey> = new Set(["client_actions", "next_steps"]);
const ROWS: Partial<Record<SectionKey, number>> = { case_overview: 3, notes: 3, client_actions: 4, next_steps: 3 };

/** One field per section, under the heading the client will see (Bangla). Empty sections are hidden. */
export function ClientSummarySectionsForm({
  id,
  draft,
  original,
  copy,
  disabled,
  onChange,
}: {
  id: string;
  draft: SectionDraft;
  original: SummarySectionsData;
  copy: SummaryCopy;
  disabled: boolean;
  onChange: (key: SectionKey, value: string) => void;
}) {
  return (
    <div className="grid gap-3">
      <p className="summary-hint">{copy.sectionsHint}</p>
      {SECTION_ORDER.map((key) => {
        const fieldId = `summary-${key}-${id}`;
        const hearing = key === "last_hearing" || key === "next_hearing" ? original[key] : null;
        const date = hearing ? formatSummaryDate(hearing.date, "bn") : "";
        return (
          <div key={key}>
            <label className="field-label" htmlFor={fieldId}>
              {SECTION_HEADINGS.bn[key]}
            </label>
            {hearing ? (
              <p className="summary-hint" lang="bn">
                {date ? format(copy.recordDate, { date }) : copy.noRecordDate}
              </p>
            ) : null}
            <textarea
              id={fieldId}
              className="summary-input summary-textarea"
              value={draft[key]}
              rows={ROWS[key] ?? 2}
              maxLength={LIST_KEYS.has(key) ? 8 * 1_200 : 1_200}
              disabled={disabled}
              onChange={(event) => onChange(key, event.target.value)}
            />
            {LIST_KEYS.has(key) ? <small className="summary-hint">{copy.listHint}</small> : null}
          </div>
        );
      })}
    </div>
  );
}

/** Read-only sections (the English reference), the way the client would read them. */
export function SummarySectionsView({ sections, language }: { sections: VisibleSection[]; language: SummaryLanguage }) {
  return (
    <div className="grid gap-3" lang={language}>
      {sections.map((section) => (
        <section key={section.key}>
          <h4 className="m-0 text-[11px] font-bold">{section.heading}</h4>
          {section.kind === "list" ? (
            <ul className="mt-1 list-disc pl-5">
              {section.lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : (
            section.lines.filter(Boolean).map((line) => (
              <p key={line} className="mt-1">
                {line}
              </p>
            ))
          )}
        </section>
      ))}
    </div>
  );
}
