import Link from "next/link";
import {
  addDeadlineAction,
  addTaskAction,
  deadlineAction,
  toggleTaskAction,
} from "@/app/lawyer/(lawyer)/today/actions";
import type { DeadlineItem, PriorityRow, TaskItem } from "@/lib/api/priorities";
import { numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";
import { dayLabel, daysRemainingLabel, matterHref } from "@/lib/priorityFormat";

type CaseOption = Pick<PriorityRow, "case_id" | "reference_no" | "title">;

function CaseSelect({ cases, label }: { cases: CaseOption[]; label: string }) {
  return (
    <label>
      <span>{label}</span>
      <select name="caseId" required>
        {cases.map((c) => (
          <option key={c.case_id} value={c.case_id}>{`${c.reference_no} · ${c.title}`}</option>
        ))}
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

function CaseLine({ item }: { item: { case_id: string; reference_no: string; title: string } }) {
  return <Link href={matterHref(item.case_id)}>{`${item.reference_no} · ${item.title}`}</Link>;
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

export function TasksPanel({ tasks, cases, language }: { tasks: TaskItem[]; cases: CaseOption[]; language: Language }) {
  const copy = prioritiesCopy[language];
  const open = tasks.filter((t) => t.status === "open");
  return (
    <section className="panel" aria-labelledby="tasks-heading">
      <div className="panel-head">
        <div>
          <h2 id="tasks-heading">{copy.tasks}</h2>
          <p>{copy.tasksSub}</p>
        </div>
      </div>
      {open.length === 0 ? <p className="priority-empty">{copy.noTasks}</p> : null}
      <ul className="work-list">
        {tasks.map((t) => (
          <li key={t.id} className={`${t.overdue ? "overdue" : ""} ${t.status === "done" ? "done" : ""}`}>
            <div>
              <b>{t.title}</b>
              <small>
                <CaseLine item={t} />
                {t.due_date ? ` · ${dayLabel(t.due_date, language)}` : ""}
                {` · ${t.source === "reassessment" ? copy.fromReassessment : copy.manual}`}
              </small>
            </div>
            <form action={toggleTaskAction}>
              <input type="hidden" name="taskId" value={t.id} />
              <input type="hidden" name="done" value={t.status === "open" ? "true" : "false"} />
              <button type="submit" className="ghost-button small">
                {t.status === "open" ? copy.markDone : copy.undo}
              </button>
            </form>
          </li>
        ))}
      </ul>
      {cases.length ? (
        <form action={addTaskAction} className="inline-add">
          <CaseSelect cases={cases} label={copy.case} />
          <label><span>{copy.taskTitle}</span><input name="title" required maxLength={500} /></label>
          <label><span>{copy.dueDate}</span><input name="dueDate" type="date" /></label>
          <button type="submit" className="outline-button">{copy.addTask}</button>
        </form>
      ) : null}
    </section>
  );
}
