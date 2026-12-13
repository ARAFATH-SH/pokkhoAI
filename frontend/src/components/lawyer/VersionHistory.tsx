import Link from "next/link";
import type { AiCopy } from "@/components/lawyer/aiParts";
import type { VersionSummary } from "@/lib/api/lawyerTypes";
import { format, numberFor, type Language } from "@/lib/i18n";
import { dateTimeLabel } from "@/lib/provenance";

/** Older versions open read-only through links; the latest is the default view. */
export function VersionHistory({
  versions,
  viewing,
  latest,
  hrefFor,
  language,
  copy,
}: {
  versions: VersionSummary[];
  viewing: number;
  latest: number;
  hrefFor: (version: number) => string;
  language: Language;
  copy: AiCopy;
}) {
  if (versions.length === 0) return null;
  return (
    <>
      {viewing !== latest ? (
        <p role="status" className="provenance-warning">
          {format(copy.provenance.viewingOld, { number: numberFor(language, viewing) })}{" "}
          <Link className="underline underline-offset-2" href={hrefFor(latest)}>
            {format(copy.provenance.backToLatest, { number: numberFor(language, latest) })}
          </Link>
        </p>
      ) : null}
      {versions.length > 1 ? (
        <details className="version-history mt-3">
          <summary>{copy.provenance.history}</summary>
          <ul>
            {versions.map((item) => (
              <li key={item.id} aria-current={item.version === viewing ? "true" : undefined}>
                <Link href={hrefFor(item.version)}>
                  {format(copy.provenance.historyItem, { number: numberFor(language, item.version) })}
                </Link>
                <span>
                  {" · "}
                  {dateTimeLabel(item.createdAt, language)}
                  {item.version === latest ? ` · ${copy.provenance.current}` : ""}
                  {item.outdated ? ` · ${copy.provenance.outdatedShort}` : ""}
                  {item.legacyMock ? ` · ${copy.provenance.oldMock}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </>
  );
}
