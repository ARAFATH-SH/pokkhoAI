import "server-only";

import { backend, caseUrl, withDemoFallback, type Api } from "@/lib/api/backendClient";

/*
 * Today / Priorities workspace and in-app notifications. Shapes come straight
 * from the generated OpenAPI types; the backend scores and sorts (no LLM).
 * Without a backend (mock sign-in) the page shows an empty, labelled board.
 */

export type PriorityDashboard = Api["PriorityDashboard"];
export type PriorityRow = Api["PriorityRow"];
export type UpcomingHearing = Api["UpcomingHearing"];
export type DeadlineItem = Api["DeadlineItem"];
export type TaskItem = Api["TaskItem"];
export type TaskGroup = Api["TaskGroup"];
export type NotificationList = Api["NotificationList"];
export type LawyerNotification = Api["NotificationOut"];

export type PriorityFilters = {
  court?: string;
  caseType?: string;
  clientId?: string;
  urgent?: boolean;
  q?: string;
  month?: string;
  taskCaseId?: string;
  taskStatus?: "open" | "done";
  taskDue?: "week" | "overdue";
  showDone?: boolean;
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MONTH = /^\d{4}-\d{2}$/;

/** Only well-formed values reach the backend; anything else is dropped. */
export function priorityQuery(filters: PriorityFilters): string {
  const params = new URLSearchParams();
  const text = (value: string | undefined, max: number) => value?.trim().slice(0, max) || "";
  if (text(filters.court, 200)) params.set("court", text(filters.court, 200));
  if (text(filters.caseType, 100)) params.set("case_type", text(filters.caseType, 100));
  if (filters.clientId && UUID.test(filters.clientId)) params.set("client_id", filters.clientId);
  if (filters.urgent) params.set("urgent", "true");
  if (text(filters.q, 200)) params.set("q", text(filters.q, 200));
  if (filters.month && MONTH.test(filters.month)) params.set("month", filters.month);
  if (filters.taskCaseId && UUID.test(filters.taskCaseId)) params.set("task_case_id", filters.taskCaseId);
  if (filters.taskStatus === "done") params.set("task_status", "done");
  if (filters.taskDue === "week" || filters.taskDue === "overdue") params.set("task_due", filters.taskDue);
  if (filters.showDone) params.set("show_done", "true");
  const query = params.toString();
  return query ? `?${query}` : "";
}

function emptyDashboard(month?: string): PriorityDashboard {
  const today = new Date().toISOString().slice(0, 10);
  return {
    today,
    month: month && MONTH.test(month) ? month : today.slice(0, 7),
    generated_at: new Date().toISOString(),
    priorities: [],
    hearings: [],
    deadlines: [],
    draft_deadlines: [],
    tasks: [],
    task_groups: [],
    filters: { courts: [], case_types: [], clients: [] },
    total_cases: 0,
  };
}

export async function getPriorities(filters: PriorityFilters): Promise<PriorityDashboard> {
  return withDemoFallback(
    () => backend<PriorityDashboard>(`/api/v1/lawyer/priorities${priorityQuery(filters)}`),
    () => emptyDashboard(filters.month),
  );
}

export async function listNotifications(): Promise<NotificationList> {
  return withDemoFallback(
    () => backend<NotificationList>("/api/v1/lawyer/notifications?limit=20"),
    () => ({ unread_count: 0, items: [] }),
  );
}

export async function markNotificationsRead(): Promise<void> {
  await backend<void>("/api/v1/lawyer/notifications/read", { method: "POST" });
}

export async function addTask(caseId: string, title: string, dueDate: string | null, description: string | null) {
  return backend<Api["TaskOut"]>(caseUrl(caseId, "/tasks"), {
    method: "POST",
    json: { title, due_date: dueDate, description },
  });
}

export async function setTaskDone(taskId: string, done: boolean) {
  return backend<Api["TaskOut"]>(`/api/v1/lawyer/tasks/${encodeURIComponent(taskId)}`, {
    method: "PATCH",
    json: { done },
  });
}

export async function addDeadline(caseId: string, title: string, dueDate: string) {
  return backend<Api["DeadlineOut"]>(caseUrl(caseId, "/deadlines"), {
    method: "POST",
    json: { title, due_date: dueDate },
  });
}

export type DeadlineActionName = "confirm" | "dismiss" | "done" | "reopen";

export async function actOnDeadline(deadlineId: string, action: DeadlineActionName) {
  return backend<Api["DeadlineOut"]>(`/api/v1/lawyer/deadlines/${encodeURIComponent(deadlineId)}/actions`, {
    method: "POST",
    json: { action },
  });
}
