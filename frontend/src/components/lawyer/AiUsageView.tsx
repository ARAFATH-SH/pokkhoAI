import type { UsageReport, UsageRow } from "@/lib/api/aiUsage";
import { budgetMeter, formatCount } from "@/lib/aiBudget";
import { format, type Dictionary, type Language } from "@/lib/i18n";
import { dateLabel, localizeNumber } from "@/lib/provenance";

type UsageCopy = Dictionary["aiUsage"];
type Budget = NonNullable<UsageReport["budget"]>;

function stateLabel(state: string, copy: UsageCopy): string {
  return state === "warning" || state === "exceeded" || state === "ok" ? copy.state[state] : state;
}

function Meter({ label, used, limit, language, copy }: {
  label: string;
  used: number;
  limit: number;
  language: Language;
  copy: UsageCopy;
}) {
  const meter = budgetMeter(used, limit);
  return (
    <div className="budget-meter">
      <b>{label}</b>
      {meter.unlimited ? (
        <span>{format(copy.usedUnlimited, { used: formatCount(used, language) })}</span>
      ) : (
        <>
          <progress max={100} value={meter.percent} aria-label={label} />
          <span>
            {format(copy.usedOf, {
              used: formatCount(used, language),
              limit: formatCount(limit, language),
              percent: localizeNumber(language, meter.percent),
            })}
          </span>
        </>
      )}
    </div>
  );
}

export function BudgetMeters({ budget, language, copy }: { budget: Budget | null; language: Language; copy: UsageCopy }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{copy.budgetTitle}</h2>
          {budget ? <p>{stateLabel(budget.state, copy)}</p> : null}
        </div>
      </div>
      {budget ? (
        <div className="budget-meters">
          <Meter label={copy.daily} used={budget.daily_used} limit={budget.daily_limit} language={language} copy={copy} />
          <Meter label={copy.monthly} used={budget.monthly_used} limit={budget.monthly_limit} language={language} copy={copy} />
        </div>
      ) : (
        <p className="summary-hint">{copy.noBudget}</p>
      )}
    </section>
  );
}

function featureLabel(feature: string, copy: UsageCopy): string {
  return Object.entries(copy.features).find(([key]) => key === feature)?.[1] ?? feature;
}

export function UsageTable({ rows, days, language, copy }: {
  rows: UsageRow[];
  days: number;
  language: Language;
  copy: UsageCopy;
}) {
  const columns = copy.columns;
  const n = (value: number) => formatCount(value, language);
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{copy.tableTitle}</h2>
          <p>{format(copy.tableSub, { days: localizeNumber(language, days) })}</p>
        </div>
      </div>
      {rows.length === 0 ? (
        <p className="summary-hint">{copy.empty}</p>
      ) : (
        <div className="usage-table-wrap">
          <table className="usage-table">
            <thead>
              <tr>
                <th scope="col">{columns.day}</th>
                <th scope="col">{columns.feature}</th>
                <th scope="col" className="num">{columns.calls}</th>
                <th scope="col" className="num">{columns.failed}</th>
                <th scope="col" className="num">{columns.cacheHits}</th>
                <th scope="col" className="num">{columns.input}</th>
                <th scope="col" className="num">{columns.output}</th>
                <th scope="col" className="num">{columns.saved}</th>
                <th scope="col" className="num">{columns.latency}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={`${row.day}-${row.feature}`}>
                  <td>{dateLabel(row.day, language)}</td>
                  <td>{featureLabel(row.feature, copy)}</td>
                  <td className="num">{n(row.calls)}</td>
                  <td className="num">{n(row.failed)}</td>
                  <td className="num">{n(row.cache_hits)}</td>
                  <td className="num">{n(row.input_tokens)}</td>
                  <td className="num">{n(row.output_tokens)}</td>
                  <td className="num">{n(row.saved_tokens)}</td>
                  <td className="num">{n(row.avg_latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
