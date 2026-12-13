"use client";

import { useState } from "react";
import type { AiCopy } from "@/components/lawyer/aiParts";
import { LongActionButton } from "@/components/ui/LongActionButton";

export type SourceOption = { id: string; label: string };

/** Run analysis, optionally on the facts of selected documents/hearings only (default: all). */
export function AnalysisRunControls({
  caseId,
  documents,
  hearings,
  copy,
  disabled,
}: {
  caseId: string;
  documents: SourceOption[];
  hearings: SourceOption[];
  copy: AiCopy;
  disabled: boolean;
}) {
  const [documentIds, setDocumentIds] = useState<string[]>([]);
  const [hearingIds, setHearingIds] = useState<string[]>([]);
  const toggle = (list: string[], id: string) =>
    list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
  const filterable = documents.length > 0 || hearings.length > 0;

  return (
    <>
      {filterable ? (
        <details className="version-history mt-4">
          <summary>{copy.provenance.filterTitle}</summary>
          <p className="text-[9px] text-[color:var(--color-muted)]">{copy.provenance.filterNote}</p>
          {documents.length > 0 ? (
            <fieldset className="source-filter">
              <legend className="field-label">{copy.provenance.filterDocuments}</legend>
              {documents.map((option) => (
                <label key={option.id}>
                  <input
                    type="checkbox"
                    checked={documentIds.includes(option.id)}
                    onChange={() => setDocumentIds((current) => toggle(current, option.id))}
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </fieldset>
          ) : null}
          {hearings.length > 0 ? (
            <fieldset className="source-filter">
              <legend className="field-label">{copy.provenance.filterHearings}</legend>
              {hearings.map((option) => (
                <label key={option.id}>
                  <input
                    type="checkbox"
                    checked={hearingIds.includes(option.id)}
                    onChange={() => setHearingIds((current) => toggle(current, option.id))}
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </fieldset>
          ) : null}
        </details>
      ) : null}
      <div className="mt-4">
        <LongActionButton
          label={copy.runAnalysis}
          runningLabel={copy.runningLabel}
          note={copy.note}
          stillWorkingNote={copy.stillWorkingNote}
          errorLabel={copy.errorLabel}
          errorMessages={{ AI_PROVIDERS_UNAVAILABLE: copy.providersBusy }}
          retryLabel={copy.retryLabel}
          endpoint="/api/analysis/run"
          body={{ caseId, selection: { documentIds, hearingIds } }}
          className="fit"
          layout="row"
          disabled={disabled}
        />
      </div>
    </>
  );
}
