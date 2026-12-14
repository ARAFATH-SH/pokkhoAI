/**
 * Which sections of a lawyer's profile a client page renders. The backend
 * returns null for everything the lawyer hides (Rule 8); this also skips
 * empty values so no blank headings appear. Pure, so `node --test` can load it.
 */

export const CLIENT_VIEW_SECTIONS = [
  "badges", "designation", "firm", "location", "languages", "phone", "email", "bar_association", "enrollment",
  "years_experience", "bio", "practice_areas", "court_practice", "expertise", "specializations", "education",
  "experience", "memberships", "notable_cases", "achievements", "availability", "chamber",
] as const;
export type ClientViewSection = (typeof CLIENT_VIEW_SECTIONS)[number];

type Text = string | null | undefined;
type List = readonly unknown[] | null | undefined;

/** The subset of ClientLawyerProfile this module reads. */
export type ClientProfileShape = {
  designation?: Text; firm?: Text; location_district?: Text; location_city?: Text;
  languages?: List; languages_other?: Text; phone?: Text; email?: Text; bar_association?: Text;
  bar_enrollment_no?: Text; enrollment_date?: Text; hcd_enrollment_date?: Text; ad_enrollment_date?: Text;
  years_experience?: number | null; bio_bn?: Text; bio_en?: Text; practice_areas?: List; practice_areas_other?: Text;
  court_practice?: List; court_practice_other?: Text; courts?: List; education?: List; experience?: List;
  memberships?: List; expertise?: List; notable_cases?: List; specializations_summary?: Text; achievements?: List;
  availability?: { slots?: List; notes?: Text; unavailable?: List } | null;
  office_address?: Text; chamber_district?: Text; chamber_map_url?: Text; chamber_phone?: Text;
  badges?: List; verified_lawyer?: boolean;
};

const filled = (value: Text): boolean => typeof value === "string" && value.trim() !== "";
const any = (value: List): boolean => Array.isArray(value) && value.length > 0;

const CHECKS: Record<ClientViewSection, (p: ClientProfileShape) => boolean> = {
  badges: (p) => any(p.badges) || p.verified_lawyer === true,
  designation: (p) => filled(p.designation),
  firm: (p) => filled(p.firm),
  location: (p) => filled(p.location_district) || filled(p.location_city),
  languages: (p) => any(p.languages) || filled(p.languages_other),
  phone: (p) => filled(p.phone),
  email: (p) => filled(p.email),
  bar_association: (p) => filled(p.bar_association),
  enrollment: (p) =>
    filled(p.bar_enrollment_no) || filled(p.enrollment_date) || filled(p.hcd_enrollment_date) || filled(p.ad_enrollment_date),
  years_experience: (p) => typeof p.years_experience === "number",
  bio: (p) => filled(p.bio_bn) || filled(p.bio_en),
  practice_areas: (p) => any(p.practice_areas) || filled(p.practice_areas_other),
  court_practice: (p) => any(p.court_practice) || filled(p.court_practice_other) || any(p.courts),
  expertise: (p) => any(p.expertise),
  specializations: (p) => filled(p.specializations_summary),
  education: (p) => any(p.education),
  experience: (p) => any(p.experience),
  memberships: (p) => any(p.memberships),
  notable_cases: (p) => any(p.notable_cases),
  achievements: (p) => any(p.achievements),
  availability: (p) =>
    p.availability !== null && p.availability !== undefined &&
    (any(p.availability.slots) || filled(p.availability.notes) || any(p.availability.unavailable)),
  chamber: (p) =>
    filled(p.office_address) || filled(p.chamber_district) || filled(p.chamber_map_url) || filled(p.chamber_phone),
};

/** Sections with something to show, in display order. */
export function shownSections(profile: ClientProfileShape): ClientViewSection[] {
  return CLIENT_VIEW_SECTIONS.filter((section) => CHECKS[section](profile));
}

/** The bio in the reader's language, else the other one (flagged so the page can label it). */
export function bioFor(
  profile: { bio_bn?: Text; bio_en?: Text },
  language: "en" | "bn",
): { text: string; language: "en" | "bn" } | null {
  const own = language === "bn" ? profile.bio_bn : profile.bio_en;
  if (filled(own)) return { text: (own as string).trim(), language };
  const other = language === "bn" ? profile.bio_en : profile.bio_bn;
  return filled(other) ? { text: (other as string).trim(), language: language === "bn" ? "en" : "bn" } : null;
}

/** Only http(s) links are rendered as links (the backend checks too). */
export function safeLink(value: Text): string | null {
  return filled(value) && /^https?:\/\/\S+$/i.test((value as string).trim()) ? (value as string).trim() : null;
}
