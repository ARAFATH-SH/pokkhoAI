import Link from "next/link";
import {
  addDeadlineAction,
  deadlineAction,
} from "@/app/lawyer/(lawyer)/today/actions";
import type { DeadlineItem, PriorityRow } from "@/lib/api/priorities";
import { numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";
import { dayLabel, daysRemainingLabel, matterHref } from "@/lib/priorityFormat";

export type CaseOption = Pick<PriorityRow, "case_id" | "reference_no" | "title">;

/** "<case title> (<code>)": the title first, the code to tell similar titles apart. */
export function caseOptionLabel(c: CaseOption): string {
  return `${c.title} (${c.reference_no})`;
}

export function CaseSelect({ cases, label, name = "caseId", allLabel, value }: {
  cases: CaseOption[]; label: string; name?: string; allLabel?: string; value?: string;
}) {
  return (
    <label>
      <span>{label}</span>
      <select name={name} required={!allLabel} defaultValue={value ?? ""}>
        {allLabel ? <option value="">{allLabel}</option> : null}
        {cases.map((c) => <option key={c.case_id} value={c.case_id}>{caseOptionLabel(c)}</option>)}
      </select>
    </label>
  );
}

function DeadlineButton({ id, action, label }: { id: string; action: string; label: string }) {
  return (
    <form action={deadlineAction}>
      <input type="hidden" name="deadlineId" value={id} />
      <input type="hidden" name="action" value={action} />
      <button type="submit" className="ghost-button small">{label}</button>
    </form>
  );
}

/** The case title as the link, its code as small secondary text. */
export function CaseLine({ item }: { item: { case_id: string; reference_no: string; title: string } }) {
  return (
    <Link href={matterHref(item.case_id)}>
      {item.title} <span className="case-code">{item.reference_no}</span>
    </Link>
  );
}

export function DeadlinesPanel({ deadlines, drafts, cases, language }: {
  deadlines: DeadlineItem[]; drafts: DeadlineItem[]; cases: CaseOption[]; language: Language;
}) {
  const copy = prioritiesCopy[language];
  return (
    <section className="panel" aria-labelledby="deadlines-heading">
      <div className="panel-head">
        <div>
          <h2 id="deadlines-heading">{copy.deadlines}</h2>
          <p>{copy.deadlinesSub}</p>
        </div>
      </div>
      {deadlines.length === 0 ? <p className="priority-empty">{copy.noDeadlines}</p> : (
        <ul className="work-list">
          {deadlines.map((d) => (
            <li key={`${d.kind}-${d.id}`} className={d.overdue ? "overdue" : ""}>
              <div>
                <b>{d.title}</b>
                <small><CaseLine item={d} /> · {dayLabel(d.due_date, language)}</small>
              </div>
              <span className={`days-left ${d.overdue ? "overdue" : d.days_remaining <= 3 ? "soon" : ""}`}>
                {daysRemainingLabel(d.days_remaining, language)}
              </span>
              {d.kind === "deadline" ? <DeadlineButton id={d.id} action="done" label={copy.markDone} /> : null}
            </li>
          ))}
        </ul>
      )}
      {drafts.length ? (
        <div className="draft-deadlines">
          <h3>{copy.drafts} <span className="draft-badge">{numberFor(language, drafts.length)}</span></h3>
          <p>{copy.draftsSub}</p>
          <ul className="work-list">
            {drafts.map((d) => (
              <li key={d.id}>
                <div>
                  <b>{d.source === "order_text_suggestion" ? copy.draftTitle : d.title}</b>
                  <small><CaseLine item={d} /> · {dayLabel(d.due_date, language)}</small>
                </div>
                <DeadlineButton id={d.id} action="confirm" label={copy.confirm} />
                <DeadlineButton id={d.id} action="dismiss" label={copy.dismiss} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {cases.length ? (
        <form action={addDeadlineAction} className="inline-add">
          <CaseSelect cases={cases} label={copy.case} />
          <label><span>{copy.deadlineTitle}</span><input name="title" required maxLength={300} /></label>
          <label><span>{copy.dueDate}</span><input name="dueDate" type="date" required /></label>
          <button type="submit" className="outline-button">{copy.addDeadline}</button>
        </form>
      ) : null}
    </section>
  );
}
