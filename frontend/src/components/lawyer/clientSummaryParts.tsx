import type { ClientSummaryVersion } from "@/lib/api/clientSummaries";
import { format, numberFor, type Dictionary, type Language } from "@/lib/i18n";
import { dateLabel } from "@/lib/provenance";
import type { SummaryWarning } from "@/lib/clientSummaryView";

export type SummaryCopy = Dictionary["clientSummary"];

/** The code check failed: the lawyer must check these numbers or words before sharing. */
export function NumberWarning({ warning, label }: { warning: SummaryWarning | null; label?: string }) {
  if (!warning) return null;
  return (
    <div className="summary-warning" role="alert">
      <b>{label ? `${label}: ${warning.title}` : warning.title}</b>
      {warning.lines.length > 0 ? (
        <ul>
          {warning.lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function SummaryHistory({
  versions,
  language,
  copy,
}: {
  versions: ClientSummaryVersion[];
  language: Language;
  copy: SummaryCopy;
}) {
  if (versions.length === 0) return null;
  return (
    <details className="version-history mt-4">
      <summary>{copy.history}</summary>
      <ul className="summary-history">
        {versions.map((version) => (
          <li key={version.id}>
            {format(copy.historyRow, {
              number: numberFor(language, version.version),
              status: copy.status[version.status],
              origin: copy.origin[version.origin],
              date: dateLabel(version.created_at, language),
            })}
            {version.outdated ? ` · ${copy.outdatedShort}` : ""}
          </li>
        ))}
      </ul>
    </details>
  );
}
