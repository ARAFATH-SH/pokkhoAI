import type { Metadata } from "next";
import { connection } from "next/server";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { HearingsPanel } from "@/components/lawyer/priorities/HearingsPanel";
import { PriorityFiltersBar } from "@/components/lawyer/priorities/PriorityFiltersBar";
import { PriorityList } from "@/components/lawyer/priorities/PriorityList";
import { TasksPanel, type TaskView } from "@/components/lawyer/priorities/TasksPanel";
import { DeadlinesPanel } from "@/components/lawyer/priorities/WorkPanels";
import { usedDemoData } from "@/lib/api/backendClient";
import { getPriorities, type PriorityFilters } from "@/lib/api/priorities";
import { dictionaries } from "@/lib/i18n";
import { dhakaDateLabel } from "@/lib/dhakaDate";
import { getLanguage } from "@/lib/language";
import { prioritiesCopy } from "@/lib/prioritiesCopy";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return { title: prioritiesCopy[language].title };
}

type Search = { court?: string; caseType?: string; clientId?: string; urgent?: string; q?: string; month?: string;
  taskCase?: string; taskStatus?: string; taskDue?: string; showDone?: string; error?: string };

export default async function LawyerTodayPage({ searchParams }: { searchParams: Promise<Search> }) {
  await connection(); // per request: "today" is never a build-time value
  const params = await searchParams;
  const language = await getLanguage();
  const copy = prioritiesCopy[language];
  const filters: PriorityFilters = {
    court: params.court, caseType: params.caseType, clientId: params.clientId,
    urgent: Boolean(params.urgent), q: params.q, month: params.month,
  };
  const view: TaskView = {
    caseId: params.taskCase || undefined,
    status: params.taskStatus === "done" ? "done" : "open",
    due: params.taskDue === "week" || params.taskDue === "overdue" ? params.taskDue : undefined,
    showDone: Boolean(params.showDone),
  };
  const data = await getPriorities({
    ...filters, taskCaseId: view.caseId, taskStatus: view.status, taskDue: view.due, showDone: view.showDone,
  });
  const cases = data.priorities.map(({ case_id, reference_no, title }) => ({ case_id, reference_no, title }));
  // Page filters (not the backend's names) so month links keep them.
  const query = new URLSearchParams(
    Object.entries({ court: params.court, caseType: params.caseType, clientId: params.clientId,
      urgent: params.urgent, q: params.q })
      .filter((entry): entry is [string, string] => typeof entry[1] === "string" && entry[1] !== "")
      .map(([key, value]) => [key, value.slice(0, 200)]),
  ).toString();
  const keep = Object.fromEntries([...new URLSearchParams(query).entries(), ["month", data.month]]);

  return (
    <>
      <PageHeading eyebrow={dhakaDateLabel(new Date(), language)} title={copy.title} subtitle={copy.subtitle} />
      {usedDemoData() ? <p className="mock-note">{dictionaries[language].common.mockData}</p> : null}
      {params.error ? <p className="form-error" role="alert">{copy.actionFailed}</p> : null}
      <PriorityFiltersBar options={data.filters} current={filters} month={data.month} language={language} />
      <section className="today-grid">
        <PriorityList rows={data.priorities} language={language} />
        <div className="today-side">
          <HearingsPanel hearings={data.hearings} month={data.month} today={data.today} language={language}
            query={query} />
        </div>
      </section>
      <section className="today-grid even">
        <DeadlinesPanel deadlines={data.deadlines} drafts={data.draft_deadlines} cases={cases} language={language} />
        <TasksPanel groups={data.task_groups} cases={cases} view={view} keep={keep} language={language} />
      </section>
    </>
  );
}
