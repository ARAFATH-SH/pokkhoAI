import "server-only";

import {
  BackendError,
  BackendUnavailable,
  backend,
  backendRequest,
  sessionToken,
  type Api,
} from "@/lib/api/backendClient";

/*
 * Admin review of lawyer verification submissions. The backend checks for an
 * active admin on every call (and again in the database) and refuses a review
 * of the admin's own submission. Evidence is proxied through an admin-only
 * route handler; backend URLs and cookies never reach the browser.
 */

export type QueueItem = Api["QueueItem"];
export type EvidenceFile = Api["EvidenceFile"];
export const QUEUE_FILTERS = ["pending", "verified", "rejected", "all"] as const;
export type QueueFilter = (typeof QUEUE_FILTERS)[number];

const BASE = "/api/v1/admin/lawyer-verifications";

export function queueFilterFrom(value: unknown): QueueFilter {
  return (QUEUE_FILTERS as readonly unknown[]).includes(value) ? (value as QueueFilter) : "pending";
}

/** The queue, or null when it cannot be loaded (no backend or an error). */
export async function listQueue(filter: QueueFilter): Promise<QueueItem[] | null> {
  try {
    return await backend<QueueItem[]>(`${BASE}?status=${filter}`);
  } catch (error) {
    // A redirect (expired session) must propagate; only backend failures become null.
    if (error instanceof BackendError || error instanceof BackendUnavailable) return null;
    throw error;
  }
}

export async function submissionFiles(verificationId: string): Promise<EvidenceFile[] | null> {
  try {
    return await backend<EvidenceFile[]>(`${BASE}/${encodeURIComponent(verificationId)}/files`);
  } catch (error) {
    // A redirect (expired session) must propagate; only backend failures become null.
    if (error instanceof BackendError || error instanceof BackendUnavailable) return null;
    throw error;
  }
}

export type ReviewResult = "reviewed" | "note_required" | "conflict" | "forbidden" | "not_found" | "invalid" | "error";

export async function reviewSubmission(
  verificationId: string,
  decision: "verified" | "rejected" | "revoked",
  note: string,
): Promise<ReviewResult> {
  const trimmed = note.normalize("NFC").trim();
  if (decision !== "verified" && !trimmed) return "note_required";
  if (trimmed.length > 500) return "invalid";
  try {
    await backend<Api["ReviewResult"]>(`${BASE}/${encodeURIComponent(verificationId)}/review`, {
      method: "POST",
      json: { decision, note: trimmed || null } satisfies Api["Review"],
    });
    return "reviewed";
  } catch (error) {
    if (error instanceof BackendUnavailable) return "error";
    if (!(error instanceof BackendError)) throw error;
    if (error.status === 409) return "conflict";
    if (error.status === 403) return "forbidden";
    if (error.status === 404) return "not_found";
    return error.status === 422 ? "invalid" : "error";
  }
}

/** An evidence file for review; null when not found or not allowed. */
export async function adminEvidenceFile(verificationId: string, fileId: string): Promise<Response | null> {
  const token = await sessionToken();
  if (!token) return null;
  const response = await backendRequest(
    `${BASE}/${encodeURIComponent(verificationId)}/files/${encodeURIComponent(fileId)}`,
    { token },
  );
  if (!response.ok) return null;
  return response;
}
