import Link from "next/link";
import { Icon } from "@/components/Icon";
import type { PriorityRow } from "@/lib/api/priorities";
import { format, numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy, type ActionCode, type ReasonCode } from "@/lib/prioritiesCopy";
import { hearingWhen, matterHref } from "@/lib/priorityFormat";

const HOT: ReadonlySet<string> = new Set(["deadline_overdue", "documents_failed"]);

function reasonText(reason: PriorityRow["reasons"][number], language: Language): string {
  const label = prioritiesCopy[language].reasons[reason.code as ReasonCode];
  return label(reason.count ?? reason.days ?? null);
}

export function PriorityList({ rows, language }: { rows: PriorityRow[]; language: Language }) {
  const copy = prioritiesCopy[language];
  return (
    <section className="panel priority-panel" aria-labelledby="priority-heading">
      <div className="panel-head">
        <div>
          <h2 id="priority-heading">{copy.priorities}</h2>
          <p>{copy.prioritiesSub}</p>
        </div>
      </div>
      <p className="priority-note">{copy.scoreNote}</p>
      {rows.length === 0 ? (
        <p className="priority-empty">{copy.noCases}</p>
      ) : (
        <ol className="priority-list">
          {rows.map((row) => (
            <li className="priority-row" key={row.case_id}>
              <div className="priority-main">
                <Link className="priority-title" href={matterHref(row.case_id)}>
                  <b>{row.title}</b>
                  <small>
                    {row.reference_no}
                    {row.court ? ` · ${row.court}` : ""}
                    {row.clients.length ? ` · ${row.clients.map((c) => c.name).join(", ")}` : ""}
                  </small>
                </Link>
                <small className="priority-hearing">
                  <Icon name="calendar" size={14} />
                  {row.next_hearing_at
                    ? `${copy.nextHearing}: ${hearingWhen(row.next_hearing_at, language)}`
                    : copy.noHearingSet}
                </small>
                <ul className="reason-chips" aria-label={copy.priorities}>
                  {row.reasons.map((reason) => (
                    <li
                      key={reason.code}
                      className={`reason-chip ${HOT.has(reason.code) || (reason.code === "hearing_soon" && (reason.days ?? 9) <= 1) ? "hot" : ""}`}
                      title={format(copy.points, { points: numberFor(language, reason.points) })}
                    >
                      {reasonText(reason, language)}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="priority-side">
                <span className={`priority-score ${row.urgent ? "urgent" : ""}`}>
                  {row.urgent ? <em>{copy.urgent}</em> : null}
                  {format(copy.points, { points: numberFor(language, row.score) })}
                </span>
                <Link className="outline-button priority-action" href={matterHref(row.case_id, row.next_action_tab)}>
                  {copy.actions[row.next_action as ActionCode]}
                  <Icon name="arrow" size={15} />
                </Link>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
