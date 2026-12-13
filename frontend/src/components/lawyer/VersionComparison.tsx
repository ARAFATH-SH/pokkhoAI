import type { AiCopy } from "@/components/lawyer/aiParts";
import type { AnalysisComparison, StrategyComparison } from "@/lib/api/lawyerTypes";
import { format, numberFor, type Language } from "@/lib/i18n";

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="mt-1.5">
      <span className="field-label">{title}</span>
      {items.length === 0 ? (
        <p className="text-[10px] text-[color:var(--color-muted)]">—</p>
      ) : (
        <ul className="mt-1 list-disc pl-4 text-[10px] leading-relaxed text-[color:var(--color-text)]">
          {items.map((item, index) => (
            <li key={`${index}-${item}`} className="break-words">
              {item}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Latest version against the previous one: what was added, removed or changed. */
export function VersionComparison({
  kind,
  comparison,
  language,
  copy,
}: {
  kind: "analysis" | "strategy";
  comparison: AnalysisComparison | StrategyComparison;
  language: Language;
  copy: AiCopy;
}) {
  const strength = (value: string | null) =>
    value ? copy.strength[value as keyof typeof copy.strength] : "—";
  const changed =
    "missingAdded" in comparison
      ? comparison.changed.map((item) => `${item.claim}: ${strength(item.before)} → ${strength(item.after)}`)
      : comparison.changed;
  return (
    <details className="version-history mt-3">
      <summary>
        {format(copy.provenance.comparisonTitle, {
          base: numberFor(language, comparison.baseVersion),
          target: numberFor(language, comparison.targetVersion),
        })}
      </summary>
      <p className="text-[9px] font-bold text-[color:var(--color-muted)]">
        {kind === "analysis" ? copy.provenance.analysisChanges : copy.provenance.strategyChanges}
      </p>
      <List title={copy.provenance.added} items={comparison.added} />
      <List title={copy.provenance.removed} items={comparison.removed} />
      <List title={copy.provenance.changed} items={changed} />
      {"missingAdded" in comparison ? (
        <>
          <List title={copy.provenance.missingAdded} items={comparison.missingAdded} />
          <List title={copy.provenance.missingRemoved} items={comparison.missingRemoved} />
        </>
      ) : null}
    </details>
  );
}
