import Link from "next/link";
import { addTaskAction, toggleTaskAction } from "@/app/lawyer/(lawyer)/today/actions";
import { CaseSelect, type CaseOption } from "@/components/lawyer/priorities/WorkPanels";
import type { TaskGroup, TaskItem } from "@/lib/api/priorities";
import { format, numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";
import { dayLabel, dhakaDay, matterHref } from "@/lib/priorityFormat";

export type TaskView = { caseId?: string; status?: "open" | "done"; due?: "week" | "overdue"; showDone?: boolean };

function TaskRow({ task, language }: { task: TaskItem; language: Language }) {
  const copy = prioritiesCopy[language];
  const source = task.source === "reassessment"
    ? [
        task.reassessment_number ? format(copy.sourceReassessment, { number: numberFor(language, task.reassessment_number) })
          : copy.fromReassessment,
        task.hearing_at ? format(copy.hearingOn, { date: dayLabel(dhakaDay(task.hearing_at), language) }) : null,
      ].filter(Boolean).join(" · ")
    : copy.manual;
  return (
    <li className={`${task.overdue ? "overdue" : ""} ${task.status === "done" ? "done" : ""}`}>
      <div>
        <b>{task.title}</b>
        {task.description ? <p className="task-description">{task.description}</p> : null}
        <small>
          {task.due_date ? `${format(copy.due, { date: dayLabel(task.due_date, language) })} · ` : ""}
          {source}
        </small>
      </div>
      <form action={toggleTaskAction}>
        <input type="hidden" name="taskId" value={task.id} />
        <input type="hidden" name="done" value={task.status === "open" ? "true" : "false"} />
        <button type="submit" className="ghost-button small">
          {task.status === "open" ? copy.markDone : copy.undo}
        </button>
      </form>
    </li>
  );
}

function AddTaskForm({ caseId, language }: { caseId: string; language: Language }) {
  const copy = prioritiesCopy[language];
  return (
    <form action={addTaskAction} className="inline-add">
      <input type="hidden" name="caseId" value={caseId} />
      <label><span>{copy.taskTitle}</span><input name="title" required maxLength={500} /></label>
      <label><span>{copy.taskDescription}</span><input name="description" maxLength={2000} /></label>
      <label><span>{copy.dueDate}</span><input name="dueDate" type="date" /></label>
      <button type="submit" className="outline-button">{copy.addTask}</button>
    </form>
  );
}

function Group({ group, language }: { group: TaskGroup; language: Language }) {
  const copy = prioritiesCopy[language];
  const open = group.tasks.filter((t) => t.status === "open");
  const done = group.tasks.filter((t) => t.status === "done");
  const clients = group.clients.map((c) => c.name).join(", ");
  return (
    <details className={`task-group ${group.urgent ? "urgent" : ""}`} open>
      <summary>
        <span className="task-group-title">
          <b>{group.title}</b>
          <small>
            <span className="case-code">{group.reference_no}</span>
            {clients ? ` · ${clients}` : ""}
            {` · ${copy.nextHearingIn(group.days_to_hearing ?? null)}`}
          </small>
        </span>
        {group.urgent ? <em className="urgent-tag">{copy.urgent}</em> : null}
        <span className="count-chip">{format(copy.openCount, { count: numberFor(language, group.open_count) })}</span>
      </summary>
      {open.length ? <ul className="work-list">{open.map((t) => <TaskRow key={t.id} task={t} language={language} />)}</ul> : null}
      {done.length ? (
        <details className="done-tasks">
          <summary>{format(copy.doneSection, { count: numberFor(language, done.length) })}</summary>
          <ul className="work-list">{done.map((t) => <TaskRow key={t.id} task={t} language={language} />)}</ul>
        </details>
      ) : null}
      <details className="add-in-group">
        <summary>{copy.addTaskHere}</summary>
        <AddTaskForm caseId={group.case_id} language={language} />
      </details>
      <Link className="text-link" href={matterHref(group.case_id)}>{copy.actions.open_matter}</Link>
    </details>
  );
}

/** Filters are a GET form; `keep` carries the page's other filters so they are not lost. */
function TaskFilterForm({ cases, view, keep, language }: {
  cases: CaseOption[]; view: TaskView; keep: Record<string, string>; language: Language;
}) {
  const copy = prioritiesCopy[language];
  return (
    <form className="task-filters" method="get" action="/lawyer/today" aria-label={copy.taskFilters}>
      {Object.entries(keep).map(([key, value]) => <input key={key} type="hidden" name={key} value={value} />)}
      <CaseSelect cases={cases} label={copy.case} name="taskCase" allLabel={copy.allCases} value={view.caseId} />
      <label>
        <span>{copy.taskStatus}</span>
        <select name="taskStatus" defaultValue={view.status ?? "open"}>
          <option value="open">{copy.statusOpen}</option>
          <option value="done">{copy.statusDone}</option>
        </select>
      </label>
      <label>
        <span>{copy.dueDate}</span>
        <select name="taskDue" defaultValue={view.due ?? ""}>
          <option value="">{copy.dueAny}</option>
          <option value="week">{copy.dueWeek}</option>
          <option value="overdue">{copy.dueOverdue}</option>
        </select>
      </label>
      <label className="urgent-toggle">
        <input type="checkbox" name="showDone" value="1" defaultChecked={view.showDone} />
        {copy.showDone}
      </label>
      <button type="submit" className="outline-button">{copy.apply}</button>
    </form>
  );
}

export function TasksPanel({ groups, cases, view, keep, language }: {
  groups: TaskGroup[]; cases: CaseOption[]; view: TaskView; keep: Record<string, string>; language: Language;
}) {
  const copy = prioritiesCopy[language];
  return (
    <section className="panel" aria-labelledby="tasks-heading">
      <div className="panel-head">
        <div>
          <h2 id="tasks-heading">{copy.tasks}</h2>
          <p>{copy.tasksSub}</p>
        </div>
      </div>
      <TaskFilterForm cases={cases} view={view} keep={keep} language={language} />
      {groups.length === 0 ? <p className="priority-empty">{copy.noTaskGroups}</p> : (
        <div className="task-groups">{groups.map((g) => <Group key={g.case_id} group={g} language={language} />)}</div>
      )}
      {cases.length ? (
        <form action={addTaskAction} className="inline-add">
          <CaseSelect cases={cases} label={copy.case} />
          <label><span>{copy.taskTitle}</span><input name="title" required maxLength={500} /></label>
          <label><span>{copy.taskDescription}</span><input name="description" maxLength={2000} /></label>
          <label><span>{copy.dueDate}</span><input name="dueDate" type="date" /></label>
          <button type="submit" className="outline-button">{copy.addTask}</button>
        </form>
      ) : null}
    </section>
  );
}
