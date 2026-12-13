import Link from "next/link";
import type { AiCopy } from "@/components/lawyer/aiParts";
import type { Provenance } from "@/lib/api/lawyerTypes";
import { format, numberFor, type Language } from "@/lib/i18n";
import { provenanceParts } from "@/lib/provenance";

/**
 * "Version N · date · based on Hearing #k (date) · X confirmed facts from: docs · model: provider/model",
 * with the outdated, old-mock and selection notices. A strategy also says which analysis it was built from.
 */
export function ProvenanceBlock({
  version,
  createdAt,
  provenance,
  builtFrom,
  language,
  copy,
}: {
  version: number;
  createdAt: string;
  provenance: Provenance;
  /** Strategy only: the analysis version it was built from, and the link that opens it. */
  builtFrom?: { version: number; href: string };
  language: Language;
  copy: AiCopy;
}) {
  const parts = provenanceParts(
    {
      version,
      createdAt,
      hearing: provenance.hearing ? { number: provenance.hearing.number, date: provenance.hearing.date } : null,
      factCount: provenance.factCount,
      documentNames: provenance.documents.map((document) => document.name),
      provider: provenance.provider,
      model: provenance.model,
      builtFromAnalysis: builtFrom?.version,
    },
    copy.provenance,
    language,
  );
  const reasons = provenance.outdatedReasons;
  const stale = reasons.includes("facts_changed") || reasons.includes("hearing_changed");
  const selection = provenance.selection;
  return (
    <div className="provenance mt-3">
      <p className="provenance-line" data-testid="provenance-line">
        {parts.map((part, index) => (
          <span key={index}>
            {index > 0 ? " · " : null}
            {builtFrom && index === 2 ? (
              <Link className="underline underline-offset-2" href={builtFrom.href}>
                {part}
              </Link>
            ) : (
              part
            )}
          </span>
        ))}
      </p>
      {selection ? (
        <p className="provenance-note">
          {format(copy.provenance.selection, {
            documents: numberFor(language, selection.documentIds?.length ?? 0),
            hearings: numberFor(language, selection.hearingIds?.length ?? 0),
          })}
        </p>
      ) : null}
      {provenance.outdated ? (
        <p role="status" className="provenance-warning">
          {stale ? copy.provenance.outdated : copy.provenance.outdatedNewer}
        </p>
      ) : null}
      {provenance.legacyMock ? (
        <p role="status" className="provenance-warning">
          <b>{copy.provenance.oldMock}</b> {copy.provenance.oldMockDetail}
        </p>
      ) : null}
    </div>
  );
}
