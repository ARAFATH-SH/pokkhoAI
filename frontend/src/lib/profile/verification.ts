/**
 * Verification status and badge logic for the lawyer profile. The backend
 * decides every status (an admin reviews; the lawyer can never set one); this
 * only decides what to show. Pure, so `node --test` can load it.
 */

import { VERIFICATION_ITEMS, type VerificationItemType, type VerificationStatus } from "./options.ts";

export type VerificationItemView = {
  item_type: VerificationItemType;
  status: VerificationStatus;
  expires_at: string | null;
};

/** The lawyer may (re)submit evidence only when nothing is waiting and nothing valid is on file. */
export function canSubmit(status: VerificationStatus): boolean {
  return status === "not_submitted" || status === "rejected" || status === "expired";
}

/** A badge is earned only by a verified item whose re-verification date has not passed. */
export function hasBadge(item: VerificationItemView, now: Date): boolean {
  if (item.status !== "verified") return false;
  if (!item.expires_at) return true;
  const expires = new Date(item.expires_at);
  return Number.isNaN(expires.getTime()) || expires.getTime() > now.getTime();
}

/** "Verified lawyer" needs both the Bar Council enrollment and identity badges. */
export function verifiedLawyerFrom(badges: readonly string[]): boolean {
  return badges.includes("bar_enrollment") && badges.includes("identity");
}

/**
 * Badges to show, in a fixed order. `badges` is the backend's list; each one
 * must also be backed by a verified, unexpired item when items are known.
 * "Verified lawyer" needs the backend flag AND both required badges.
 */
export function shownBadges(
  overview: { badges: readonly string[]; verified_lawyer: boolean; items?: readonly VerificationItemView[] },
  now: Date,
): { badges: VerificationItemType[]; verifiedLawyer: boolean } {
  const items = overview.items;
  const badges = VERIFICATION_ITEMS.filter((type) => {
    if (!overview.badges.includes(type)) return false;
    if (!items) return true;
    const item = items.find((entry) => entry.item_type === type);
    return item !== undefined && hasBadge(item, now);
  });
  return { badges, verifiedLawyer: overview.verified_lawyer && verifiedLawyerFrom(badges) };
}

export type StatusTone = "good" | "waiting" | "problem" | "none";

export function statusTone(status: VerificationStatus): StatusTone {
  if (status === "verified") return "good";
  if (status === "pending") return "waiting";
  if (status === "rejected" || status === "expired") return "problem";
  return "none";
}

/** Evidence rules (backend/app/lawyer/verification.py): 1-5 PDF/PNG/JPEG files, each at most 10 MB. */
export const EVIDENCE_MAX_FILES = 5;
export const EVIDENCE_MAX_BYTES = 10 * 1024 * 1024;
export const EVIDENCE_TYPES: ReadonlySet<string> = new Set(["application/pdf", "image/png", "image/jpeg"]);

export type EvidenceCheck = "ok" | "count" | "too_large" | "wrong_type";

export function checkEvidence(files: readonly { size: number; type: string }[]): EvidenceCheck {
  const real = files.filter((file) => file.size > 0);
  if (real.length < 1 || files.length > EVIDENCE_MAX_FILES || real.length !== files.length) return "count";
  if (files.some((file) => file.size > EVIDENCE_MAX_BYTES)) return "too_large";
  if (files.some((file) => file.type !== "" && !EVIDENCE_TYPES.has(file.type))) return "wrong_type";
  return "ok";
}
