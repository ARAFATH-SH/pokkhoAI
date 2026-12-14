/**
 * Build a LawyerProfilePatch from one profile tab's form, then keep only the
 * fields that actually changed. Lists replace the stored list; empty text is
 * sent as null (clears). The backend validates again and is the authority.
 * Pure (FormData is a global in Node and the browser), so `node --test` can load it.
 */

import { parseEntries, type Entry, type ListName } from "./entrySpecs.ts";
import {
  CLIENT_SECTIONS, COURT_PRACTICES, DESIGNATIONS, isOneOf,
} from "./options.ts";

export const PRACTICE_AREA_KEYS = [
  "criminal", "civil", "family", "land", "labour", "commercial", "cheque_ni_act", "other",
] as const;
export const SPOKEN_LANGUAGE_KEYS = ["bn", "en", "other"] as const;

export const SAVE_SECTIONS = ["basic", "professional", "expertise", "availability", "visibility"] as const;
export type SaveSection = (typeof SAVE_SECTIONS)[number];

type Form = { get(name: string): unknown; getAll(name: string): unknown[] };
export type Patch = Record<string, unknown>;

const text = (form: Form, name: string): string | null => {
  const value = form.get(name);
  const trimmed = typeof value === "string" ? value.normalize("NFC").trim() : "";
  return trimmed === "" ? null : trimmed;
};

function choices<T extends string>(form: Form, name: string, allowed: readonly T[]): T[] {
  return [...new Set(form.getAll(name).filter((value): value is T => isOneOf(allowed, value)))];
}

function lines(form: Form, name: string): string[] {
  const value = form.get(name);
  if (typeof value !== "string") return [];
  return [...new Set(value.split(/\r?\n/).map((line) => line.normalize("NFC").trim()).filter(Boolean))];
}

function list(form: Form, name: ListName): Entry[] | null {
  const value = form.get(name);
  return parseEntries(name, typeof value === "string" && value !== "" ? value : "[]");
}

function wholeNumber(value: string | null): number | null {
  if (value === null) return null;
  const number = Number(value);
  return Number.isInteger(number) ? number : Number.NaN;
}

function basic(form: Form, canEditOrganization: boolean): Patch | null {
  const fullName = text(form, "full_name");
  if (!fullName) return null;
  const designation = text(form, "designation");
  return {
    full_name: fullName,
    phone: text(form, "phone"),
    preferred_language: form.get("preferred_language") === "bn" ? "bn" : "en",
    ...(canEditOrganization ? { organization_name: text(form, "organization_name") } : {}),
    designation: isOneOf(DESIGNATIONS, designation) ? designation : null,
    designation_other: designation === "other" ? text(form, "designation_other") : null,
    chamber_name: text(form, "chamber_name"),
    location_district: text(form, "location_district"),
    location_city: text(form, "location_city"),
    languages: choices(form, "languages", SPOKEN_LANGUAGE_KEYS),
    languages_other: text(form, "languages_other"),
    bio_bn: text(form, "bio_bn"),
    bio_en: text(form, "bio_en"),
    public_phone: text(form, "public_phone"),
    public_email: text(form, "public_email"),
  };
}

function professional(form: Form): Patch | null {
  const [education, experience, memberships] = [list(form, "education"), list(form, "experience"), list(form, "memberships")];
  if (!education || !experience || !memberships) return null;
  const enrollment = text(form, "enrollment_date");
  return {
    bar_association: text(form, "bar_association"),
    bar_enrollment_no: text(form, "bar_enrollment_no"),
    enrollment_date: enrollment,
    hcd_enrollment_date: text(form, "hcd_enrollment_date"),
    ad_enrollment_date: text(form, "ad_enrollment_date"),
    // Manual years apply only when there is no enrollment date (the backend computes it otherwise).
    ...(enrollment ? {} : { years_experience: wholeNumber(text(form, "years_experience")) }),
    practice_areas: choices(form, "practice_areas", PRACTICE_AREA_KEYS),
    practice_areas_other: text(form, "practice_areas_other"),
    court_practice: choices(form, "court_practice", COURT_PRACTICES),
    court_practice_other: text(form, "court_practice_other"),
    courts: lines(form, "courts"),
    education,
    experience,
    memberships,
  };
}

function expertise(form: Form): Patch | null {
  const [items, cases, achievements] = [list(form, "expertise"), list(form, "notable_cases"), list(form, "achievements")];
  if (!items || !cases || !achievements) return null;
  return {
    expertise: items,
    specializations_summary: text(form, "specializations_summary"),
    notable_cases: cases,
    achievements,
  };
}

function availability(form: Form): Patch | null {
  const [slots, unavailable] = [list(form, "slots"), list(form, "unavailable")];
  if (!slots || !unavailable) return null;
  return {
    availability: { timezone: "Asia/Dhaka", slots, notes: text(form, "availability_notes"), unavailable },
    office_address: text(form, "office_address"),
    chamber_district: text(form, "chamber_district"),
    chamber_map_url: text(form, "chamber_map_url"),
    chamber_phone: text(form, "chamber_phone"),
  };
}

/** The tab's fields as a patch, or null when the form is malformed (a list row or number is invalid). */
export function sectionPatch(section: SaveSection, form: Form, canEditOrganization: boolean): Patch | null {
  const patch =
    section === "basic" ? basic(form, canEditOrganization)
      : section === "professional" ? professional(form)
        : section === "expertise" ? expertise(form)
          : section === "availability" ? availability(form)
            : { client_visible_fields: choices(form, "client_visible_fields", CLIENT_SECTIONS) };
  if (!patch) return null;
  return Object.values(patch).some((value) => Number.isNaN(value)) ? null : patch;
}

function normalized(value: unknown): unknown {
  if (value === undefined || value === "") return null;
  if (Array.isArray(value)) return value.map(normalized);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => [key, normalized(item)]),
    );
  }
  return value;
}

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(normalized(a)) === JSON.stringify(normalized(b));
}

/** Only the fields whose value differs from the stored profile. */
export function changedOnly(patch: Patch, current: Record<string, unknown>): Patch {
  return Object.fromEntries(Object.entries(patch).filter(([key, value]) => !sameValue(value, current[key])));
}
