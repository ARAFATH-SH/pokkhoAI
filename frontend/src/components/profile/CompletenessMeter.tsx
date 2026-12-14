import { knownMissing } from "@/lib/profile/options";
import { dictionaries, format, numberFor, type Language } from "@/lib/i18n";

/** How complete the profile is, with what is still missing. For the lawyer only; clients never see it. */
export function CompletenessMeter({
  percent,
  missing,
  language,
}: {
  percent: number;
  missing: readonly string[];
  language: Language;
}) {
  const copy = dictionaries[language].profileV2;
  const value = Math.max(0, Math.min(100, Math.round(percent)));
  const items = knownMissing(missing);
  return (
    <section className="panel completeness" aria-labelledby="completeness-title">
      <div className="panel-head">
        <div>
          <h2 id="completeness-title">{copy.completenessTitle}</h2>
          <p>{copy.completenessHint}</p>
        </div>
        <span className="count-chip">{format(copy.completenessValue, { percent: numberFor(language, value) })}</span>
      </div>
      <div
        className="completeness-bar"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-label={copy.completenessTitle}
      >
        <span style={{ width: `${value}%` }} />
      </div>
      {items.length ? (
        <div className="completeness-missing">
          <span className="field-label">{copy.missingTitle}</span>
          <ul>
            {items.map((item) => <li key={item}>{copy.missing[item]}</li>)}
          </ul>
        </div>
      ) : (
        <p className="field-hint">{copy.completeAll}</p>
      )}
    </section>
  );
}
