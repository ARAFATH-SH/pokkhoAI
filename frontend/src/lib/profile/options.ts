/**
 * Option lists for the lawyer profile (mirrors the backend enums in
 * backend/app/lawyer/profile_schemas.py and professional.py). Pure, no
 * imports, so `node --test` can load it. There is deliberately no win rate,
 * success percentage or guaranteed-result option anywhere (AGENTS.md rule 4).
 */

export const DESIGNATIONS = ["advocate", "senior_advocate", "barrister", "other"] as const;
export const COURT_PRACTICES = [
  "appellate_division", "high_court_division", "district_sessions", "metropolitan", "tribunal", "other",
] as const;
export const DEGREES = ["llb", "llm", "other"] as const;
export const CASE_KINDS = ["reported", "anonymized"] as const;
export const ACHIEVEMENT_TYPES = ["award", "publication", "research", "contribution"] as const;
/** The Bangladesh working week starts on Saturday. */
export const WEEK_DAYS = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"] as const;

/** Sections a lawyer can show to clients ("Show to my clients"). The name is always shown. */
export const CLIENT_SECTIONS = [
  "photo", "designation", "firm", "location", "languages", "phone", "email", "bar_association",
  "bar_enrollment_no", "years_experience", "bio", "practice_areas", "courts", "education", "experience",
  "memberships", "expertise", "notable_cases", "specializations", "achievements", "availability",
  "office_address", "verified_badges",
] as const;
export const DEFAULT_CLIENT_SECTIONS: readonly ClientSection[] = [
  "photo", "designation", "firm", "practice_areas", "courts", "languages", "availability", "verified_badges", "phone",
];

export const VERIFICATION_ITEMS = ["bar_enrollment", "identity", "credentials", "chamber"] as const;
export const VERIFICATION_STATUSES = ["not_submitted", "pending", "verified", "rejected", "expired"] as const;

/** Completeness items, in the backend's order (backend/app/lawyer/professional.py). */
export const COMPLETENESS_ITEMS = [
  "photo", "designation", "bar_association", "bar_enrollment", "experience_years", "chamber", "location",
  "languages", "bio", "practice_areas", "court_practice", "education", "availability", "chamber_address",
  "bar_enrollment_verified", "identity_verified",
] as const;

export const PROFILE_TABS = ["basic", "professional", "expertise", "availability", "verification", "visibility"] as const;

export type Designation = (typeof DESIGNATIONS)[number];
export type CourtPractice = (typeof COURT_PRACTICES)[number];
export type Degree = (typeof DEGREES)[number];
export type CaseKind = (typeof CASE_KINDS)[number];
export type AchievementType = (typeof ACHIEVEMENT_TYPES)[number];
export type WeekDay = (typeof WEEK_DAYS)[number];
export type ClientSection = (typeof CLIENT_SECTIONS)[number];
export type VerificationItemType = (typeof VERIFICATION_ITEMS)[number];
export type VerificationStatus = (typeof VERIFICATION_STATUSES)[number];
export type CompletenessItem = (typeof COMPLETENESS_ITEMS)[number];
export type ProfileTab = (typeof PROFILE_TABS)[number];

export function isOneOf<T extends string>(options: readonly T[], value: unknown): value is T {
  return typeof value === "string" && (options as readonly string[]).includes(value);
}

/** Known completeness keys only, in display order (unknown keys from a newer backend are skipped). */
export function knownMissing(missing: readonly string[]): CompletenessItem[] {
  return COMPLETENESS_ITEMS.filter((item) => missing.includes(item));
}

export function tabFrom(value: unknown): ProfileTab {
  return isOneOf(PROFILE_TABS, value) ? value : "basic";
}
