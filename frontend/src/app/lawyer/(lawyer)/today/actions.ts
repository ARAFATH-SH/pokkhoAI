"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import {
  actOnDeadline,
  addDeadline,
  addTask,
  markNotificationsRead,
  setTaskDone,
  type DeadlineActionName,
} from "@/lib/api/priorities";
import { getSession } from "@/lib/session";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const DEADLINE_ACTIONS: readonly DeadlineActionName[] = ["confirm", "dismiss", "done", "reopen"];
const TODAY = "/lawyer/today";

function field(form: FormData, name: string, max: number): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim().slice(0, max) : "";
}

function id(form: FormData, name: string): string | null {
  const value = field(form, name, 36);
  return UUID.test(value) ? value : null;
}

async function requireLawyer() {
  const session = await getSession();
  if (!session || session.role !== "lawyer") redirect("/lawyer/login");
}

/** Runs the change; on failure returns to the page with an error flag (never the backend's text). */
async function run(change: () => Promise<unknown>) {
  await requireLawyer();
  let failed = false;
  try {
    await change();
  } catch {
    failed = true;
  }
  revalidatePath(TODAY);
  if (failed) redirect(`${TODAY}?error=1`);
}

export async function toggleTaskAction(form: FormData) {
  const taskId = id(form, "taskId");
  const done = field(form, "done", 5) === "true";
  if (!taskId) return;
  await run(() => setTaskDone(taskId, done));
}

export async function addTaskAction(form: FormData) {
  const caseId = id(form, "caseId");
  const title = field(form, "title", 500);
  const due = field(form, "dueDate", 10);
  const description = field(form, "description", 2000);
  if (!caseId || !title || (due && !DAY.test(due))) redirect(`${TODAY}?error=1`);
  await run(() => addTask(caseId, title, due || null, description || null));
}

export async function addDeadlineAction(form: FormData) {
  const caseId = id(form, "caseId");
  const title = field(form, "title", 300);
  const due = field(form, "dueDate", 10);
  if (!caseId || !title || !DAY.test(due)) redirect(`${TODAY}?error=1`);
  await run(() => addDeadline(caseId, title, due));
}

export async function deadlineAction(form: FormData) {
  const deadlineId = id(form, "deadlineId");
  const action = field(form, "action", 10) as DeadlineActionName;
  if (!deadlineId || !DEADLINE_ACTIONS.includes(action)) return;
  await run(() => actOnDeadline(deadlineId, action));
}

export async function markAllNotificationsRead() {
  await requireLawyer();
  try {
    await markNotificationsRead();
  } catch {
    // Unread markers stay; the bell shows them again on the next page load.
  }
  revalidatePath("/lawyer", "layout");
}
