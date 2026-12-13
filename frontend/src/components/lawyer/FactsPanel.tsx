import { addFactAction, extractFactsAction } from "@/app/lawyer/actions";
import { Icon } from "@/components/Icon";
import { FactsByDocumentView } from "@/components/lawyer/FactsByDocumentView";
import { inputClass, type AiCopy } from "@/components/lawyer/aiParts";
import type { FactCategory, FactsByDocument } from "@/lib/api/lawyerTypes";
import { numberFor, type Language } from "@/lib/i18n";

const CATEGORIES: FactCategory[] = [
  "act_or_omission",
  "party",
  "date",
  "place",
  "document",
  "relief_sought",
  "other",
];

export function FactsPanel({
  caseId,
  groups,
  hearingByDocument,
  language,
  copy,
  locked,
  quoteErrorFactId = null,
}: {
  caseId: string;
  groups: FactsByDocument;
  hearingByDocument: Record<string, string>;
  language: Language;
  copy: AiCopy;
  locked: boolean;
  quoteErrorFactId?: string | null;
}) {
  const visibleCount =
    groups.documents.reduce((sum, group) => sum + group.counts.total - group.counts.rejected, 0) +
    groups.manual.counts.total -
    groups.manual.counts.rejected;
  const extractable = groups.documents.some(
    (group) => group.document.ready && (group.extraction.state === "none" || group.extraction.state === "outdated"),
  );
  return (
    <div className="panel col-span-full">
      <div className="panel-head">
        <div>
          <h2>{copy.factsTitle}</h2>
          <p>{copy.factsSub}</p>
        </div>
        <span className="count-chip">{numberFor(language, visibleCount)}</span>
      </div>

      {groups.documents.length === 0 && groups.manual.counts.total === 0 ? (
        <p className="mt-4 text-[10px] text-[color:var(--color-muted)]">{copy.factsEmpty}</p>
      ) : null}
      <FactsByDocumentView
        caseId={caseId}
        groups={groups}
        hearingByDocument={hearingByDocument}
        language={language}
        copy={copy}
        locked={locked}
        quoteErrorFactId={quoteErrorFactId}
      />

      {!locked ? (
        <div className="mt-5 grid gap-4 border-t border-[color:var(--color-border)] pt-4">
          <form action={addFactAction}>
            <input type="hidden" name="caseId" value={caseId} />
            <h3 className="m-0 flex items-center gap-2 text-[12px] font-bold text-[color:var(--color-ink)]">
              <Icon name="plus" size={15} />
              {copy.addFact}
            </h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-[200px_1fr]">
              <label className="block" htmlFor="fact-category">
                <span className="field-label">{copy.factCategory}</span>
                <select
                  id="fact-category"
                  name="category"
                  defaultValue="act_or_omission"
                  className={`${inputClass} h-11`}
                >
                  {CATEGORIES.map((category) => (
                    <option key={category} value={category}>
                      {copy.categories[category]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block" htmlFor="fact-statement">
                <span className="field-label">{copy.factStatement}</span>
                <textarea
                  id="fact-statement"
                  name="statement"
                  required
                  maxLength={4000}
                  rows={2}
                  placeholder={copy.factPlaceholder}
                  className={`${inputClass} min-h-[70px] py-2`}
                />
              </label>
            </div>
            <div className="mt-3 flex justify-end">
              <button className="primary-button fit" type="submit">
                {copy.saveFact}
              </button>
            </div>
          </form>
          <form action={extractFactsAction} className="flex justify-end">
            <input type="hidden" name="caseId" value={caseId} />
            <button className="outline-button small" type="submit" disabled={!extractable}>
              {copy.byDocument.extractAllRemaining}
            </button>
          </form>
        </div>
      ) : null}
    </div>
  );
}
