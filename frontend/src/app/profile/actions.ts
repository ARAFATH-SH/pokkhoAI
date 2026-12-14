"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { getOwnProfile, patchOwnProfile, submitVerification } from "@/lib/api/profileV2";
import { changedOnly, sectionPatch, SAVE_SECTIONS } from "@/lib/profile/formPatch";
import { VERIFICATION_ITEMS, isOneOf, type ProfileTab } from "@/lib/profile/options";
import { getSession } from "@/lib/session";

/*
 * Profile mutations. The server checks the lawyer role (never the browser);
 * the backend checks it again, validates, refuses conduct wording and
 * audit-logs every change. Results come back as query parameters.
 */

async function requireLawyer() {
  const session = await getSession();
  if (!session || session.role !== "lawyer") redirect("/lawyer/login");
}

function back(tab: ProfileTab, params: Record<string, string>): never {
  const query = new URLSearchParams({ tab, ...params });
  redirect(`/profile?${query.toString()}#profile-tab`);
}

/** Save one profile tab: only the fields that changed are sent. */
export async function saveProfileSectionAction(formData: FormData) {
  await requireLawyer();
  const section = formData.get("section");
  if (!isOneOf(SAVE_SECTIONS, section)) back("basic", { result: "invalid" });

  const current = await getOwnProfile();
  if (!current) back(section, { result: "NOT_CONFIGURED" });

  // Who may rename the organization is decided by the backend's profile, never by the form.
  const patch = sectionPatch(section, formData, current.can_edit_organization);
  if (!patch) back(section, { result: "invalid" });
  const changed = changedOnly(patch, current as unknown as Record<string, unknown>);
  if (Object.keys(changed).length === 0) back(section, { result: "unchanged" });

  const result = await patchOwnProfile(changed);
  revalidatePath("/profile");
  revalidatePath("/lawyer", "layout");
  if (result.status === "conduct") back(section, { result: "conduct", phrases: result.phrases.slice(0, 500) });
  back(section, { result: result.status === "ok" ? "saved" : result.status });
}

/** Send verification evidence for one item. The status is decided by an admin, never here. */
export async function submitVerificationAction(formData: FormData) {
  await requireLawyer();
  const item = formData.get("item_type");
  if (!isOneOf(VERIFICATION_ITEMS, item)) back("verification", { verify: "error" });
  const files = formData.getAll("files").filter((value): value is File => value instanceof File && value.size > 0);
  const note = formData.get("note");
  const result = await submitVerification(item, files, typeof note === "string" ? note : "");
  revalidatePath("/profile");
  back("verification", { verify: result, item });
}
