import "server-only";

import {
  BackendError,
  backend,
  backendRequest,
  sessionToken,
  withDemoFallback,
  type Api,
} from "@/lib/api/backendClient";
import { checkEvidence } from "@/lib/profile/verification";
import type { VerificationItemType } from "@/lib/profile/options";
import type { Patch } from "@/lib/profile/formPatch";

/*
 * The signed-in lawyer's own profile (v2) and verification submissions. The
 * backend checks the role on every call and is the authority for validation,
 * conduct wording and verification status (the lawyer can never set one).
 * Demo mode (no backend) returns null / NOT_CONFIGURED, never invented data.
 */

export type OwnProfile = Api["LawyerProfileResponse"];
export type VerificationOverview = Api["VerificationOverview"];

const PROFILE_URL = "/api/v1/lawyer/profile";
const VERIFICATIONS_URL = "/api/v1/lawyer/profile/verifications";

export async function getOwnProfile(): Promise<OwnProfile | null> {
  return withDemoFallback<OwnProfile | null>(() => backend<OwnProfile>(PROFILE_URL), () => null);
}

export type PatchResult =
  | { status: "ok" }
  | { status: "conduct"; phrases: string }
  | { status: "invalid" | "error" | "NOT_CONFIGURED" };

/** PATCH only the changed fields (lists replace the stored list; null clears). Audit-logged by the backend. */
export async function patchOwnProfile(patch: Patch): Promise<PatchResult> {
  return withDemoFallback<PatchResult>(
    async () => {
      try {
        await backend<OwnProfile>(PROFILE_URL, { method: "PATCH", json: patch as Api["LawyerProfilePatch"] });
        return { status: "ok" };
      } catch (error) {
        if (!(error instanceof BackendError)) throw error;
        if (error.code === "PROFILE_CONDUCT_WORDING") return { status: "conduct", phrases: error.params?.phrases ?? "" };
        return { status: error.status === 422 || error.status === 400 ? "invalid" : "error" };
      }
    },
    () => ({ status: "NOT_CONFIGURED" }),
  );
}

export async function getVerificationOverview(): Promise<VerificationOverview | null> {
  return withDemoFallback<VerificationOverview | null>(
    async () => {
      try {
        return await backend<VerificationOverview>(VERIFICATIONS_URL);
      } catch (error) {
        if (error instanceof BackendError) return null;
        throw error;
      }
    },
    () => null,
  );
}

export type SubmitResult =
  | "submitted" | "pending" | "too_large" | "wrong_type" | "count" | "invalid" | "rate_limited" | "error"
  | "NOT_CONFIGURED";

function submitError(status: number): SubmitResult {
  if (status === 409) return "pending";
  if (status === 413) return "too_large";
  if (status === 415) return "wrong_type";
  if (status === 422) return "invalid";
  if (status === 429) return "rate_limited";
  return status === 503 ? "NOT_CONFIGURED" : "error";
}

/** Send 1-5 evidence files for one item; the backend checks the real file type from the bytes. */
export async function submitVerification(
  itemType: VerificationItemType,
  files: File[],
  note: string,
): Promise<SubmitResult> {
  const check = checkEvidence(files);
  if (check !== "ok") return check;
  const form = new FormData();
  for (const file of files) form.append("files", file, file.name || "evidence");
  const trimmed = note.normalize("NFC").trim().slice(0, 500);
  if (trimmed) form.append("note", trimmed);
  return withDemoFallback<SubmitResult>(
    async () => {
      try {
        await backend(`${VERIFICATIONS_URL}/${encodeURIComponent(itemType)}`, { method: "POST", form });
        return "submitted";
      } catch (error) {
        if (!(error instanceof BackendError)) throw error;
        return submitError(error.status);
      }
    },
    () => "NOT_CONFIGURED",
  );
}

/** One of the lawyer's own evidence files; null when it is not theirs or not found. */
export async function ownEvidenceFile(fileId: string): Promise<Response | null | "NOT_CONFIGURED"> {
  const token = await sessionToken();
  if (!token) return "NOT_CONFIGURED";
  const response = await backendRequest(`${VERIFICATIONS_URL}/files/${encodeURIComponent(fileId)}`, { token });
  if (response.status === 404 || response.status === 403 || response.status === 401) return null;
  if (!response.ok) throw new Error(`Backend returned ${response.status}.`);
  return response;
}
