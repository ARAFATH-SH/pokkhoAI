"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { queueFilterFrom, reviewSubmission } from "@/lib/api/adminVerifications";
import { getSession, signInWithBackend, type LoginState } from "@/lib/session";

/*
 * Admin portal actions. The server checks the admin role from the backend
 * session (never the browser); the backend checks it again on every call.
 */

/** Sign in as a platform admin. Any other account is refused and its new session is ended. */
export async function adminLogin(_state: LoginState, formData: FormData): Promise<LoginState> {
  const email = String(formData.get("email") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  if (!email || !password) return { status: "INVALID" };
  const result = await signInWithBackend(email, password, "admin");
  if (result && "role" in result) redirect("/admin/verifications");
  return result;
}

/** Verify or reject a pending submission, or revoke a verified one; a note is required except to verify. */
export async function reviewVerificationAction(formData: FormData) {
  const session = await getSession();
  if (!session || session.role !== "admin") redirect("/admin/login");
  const id = String(formData.get("verification_id") ?? "");
  const decision = formData.get("decision");
  const filter = queueFilterFrom(formData.get("status"));
  const query = new URLSearchParams({ status: filter });
  if (!id || (decision !== "verified" && decision !== "rejected" && decision !== "revoked")) {
    query.set("result", "invalid");
    redirect(`/admin/verifications?${query.toString()}`);
  }
  const result = await reviewSubmission(id, decision, String(formData.get("note") ?? ""));
  revalidatePath("/admin/verifications");
  query.set("result", result);
  if (result !== "reviewed") query.set("show", id);
  redirect(`/admin/verifications?${query.toString()}#review-${id}`);
}
