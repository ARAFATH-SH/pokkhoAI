import type { ReactNode } from "react";
import type { SectionProps } from "@/components/client/lawyer/types";
import { formatDay } from "@/lib/profile/availability";
import { dictionaries, format, numberFor } from "@/lib/i18n";

export const FACT_SECTIONS = [
  "firm", "location", "languages", "phone", "email", "bar_association", "enrollment", "years_experience",
] as const;

/** Short facts as label/value rows; only sections the lawyer shows and filled in (designation is in the header). */
export function ClientLawyerFacts({ profile, shown, language }: SectionProps) {
  const copy = dictionaries[language].profileV2;
  const view = dictionaries[language].clientLawyer;
  const legacy = dictionaries[language].lawyerProfile;
  const rows: [string, ReactNode][] = [];
  const add = (label: string, value: ReactNode) => {
    if (value !== null && value !== undefined && value !== "") rows.push([label, value]);
  };
  const day = (value: string | null) => (value ? formatDay(value, language) : null);

  if (shown.has("firm")) add(copy.chamberName, profile.firm);
  if (shown.has("location")) add(view.location, [profile.location_city, profile.location_district].filter(Boolean).join(", "));
  if (shown.has("languages")) {
    const names = (profile.languages ?? []).filter((code) => code !== "other").map((code) => legacy.languageOptions[code]);
    add(copy.languages, [...names, profile.languages_other].filter(Boolean).join(", "));
  }
  if (shown.has("phone") && profile.phone) {
    add(copy.publicPhone, <a href={`tel:${profile.phone.replace(/[^0-9+]/g, "")}`}>{profile.phone}</a>);
  }
  if (shown.has("email") && profile.email) add(copy.publicEmail, <a href={`mailto:${profile.email}`}>{profile.email}</a>);
  if (shown.has("bar_association")) add(copy.barAssociation, profile.bar_association);
  if (shown.has("enrollment")) {
    if (profile.bar_enrollment_no) add(copy.barEnrollmentNo, profile.bar_enrollment_no);
    if (profile.enrollment_date) add(copy.enrollmentDate, day(profile.enrollment_date));
    if (profile.hcd_enrollment_date) add(copy.hcdDate, day(profile.hcd_enrollment_date));
    if (profile.ad_enrollment_date) add(copy.adDate, day(profile.ad_enrollment_date));
  }
  if (shown.has("years_experience") && profile.years_experience !== null) {
    add(view.experienceYears, format(view.yearsValue, { count: numberFor(language, profile.years_experience) }));
  }
  if (rows.length === 0) return null;
  return (
    <dl className="profile-list">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
