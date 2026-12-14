"use client";

import { useState } from "react";
import type { AiCopy } from "@/components/lawyer/aiParts";
import { LongActionButton } from "@/components/ui/LongActionButton";

export type SourceOption = { id: string; label: string };

/** The run route answers {status: "ok", detail: "unchanged"} when no new version was made. */
function isUnchanged(data: unknown): boolean {
  return Boolean(data && typeof data === "object" && (data as { detail?: unknown }).detail === "unchanged");
}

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
  const [unchanged, setUnchanged] = useState(false);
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
          errorMessages={{
            AI_PROVIDERS_UNAVAILABLE: copy.providersBusy,
            AI_TOKEN_BUDGET_EXCEEDED: copy.budgetExceeded,
          }}
          retryLabel={copy.retryLabel}
          endpoint="/api/analysis/run"
          body={{ caseId, selection: { documentIds, hearingIds } }}
          className="fit"
          layout="row"
          disabled={disabled}
          onDone={(data) => setUnchanged(isUnchanged(data))}
        />
      </div>
      {unchanged ? (
        <p className="success-note mt-3" role="status">
          {copy.analysisUnchanged}
        </p>
      ) : null}
    </>
  );
}
