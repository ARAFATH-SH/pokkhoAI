/**
 * Field specs for the repeatable profile lists (mirrors the backend entry
 * models in backend/app/lawyer/professional.py). One spec drives both the
 * editor in the browser and the parser in the server action. Pure, so
 * `node --test` can load it.
 */

import { ACHIEVEMENT_TYPES, CASE_KINDS, DEGREES, WEEK_DAYS } from "./options.ts";

export type FieldKind = "text" | "textarea" | "year" | "select" | "time" | "date" | "url";
export type FieldSpec = {
  name: string;
  kind: FieldKind;
  required?: boolean;
  max?: number;
  options?: readonly string[];
  /** Shown only when another field has this value (e.g. degree_other when degree is "other"). */
  when?: { field: string; value: string };
};
export type ListSpec = { fields: readonly FieldSpec[]; maxItems: number };

export const LIST_SPECS = {
  education: {
    maxItems: 10,
    fields: [
      { name: "degree", kind: "select", options: DEGREES, required: true },
      { name: "degree_other", kind: "text", max: 100, when: { field: "degree", value: "other" } },
      { name: "university", kind: "text", max: 200, required: true },
      { name: "year", kind: "year" },
    ],
  },
  experience: {
    maxItems: 20,
    fields: [
      { name: "organization", kind: "text", max: 200, required: true },
      { name: "role", kind: "text", max: 150, required: true },
      { name: "from_year", kind: "year", required: true },
      { name: "to_year", kind: "year" },
    ],
  },
  memberships: {
    maxItems: 15,
    fields: [
      { name: "name", kind: "text", max: 200, required: true },
      { name: "member_since", kind: "year" },
    ],
  },
  expertise: {
    maxItems: 15,
    fields: [
      { name: "tag", kind: "text", max: 60, required: true },
      { name: "description", kind: "textarea", max: 300 },
    ],
  },
  notable_cases: {
    maxItems: 20,
    fields: [
      { name: "kind", kind: "select", options: CASE_KINDS, required: true },
      { name: "title", kind: "textarea", max: 300, required: true },
      { name: "court", kind: "text", max: 150 },
      { name: "year", kind: "year" },
      { name: "role", kind: "text", max: 100 },
    ],
  },
  achievements: {
    maxItems: 30,
    fields: [
      { name: "type", kind: "select", options: ACHIEVEMENT_TYPES, required: true },
      { name: "title", kind: "text", max: 300, required: true },
      { name: "venue", kind: "text", max: 200 },
      { name: "year", kind: "year" },
      { name: "link", kind: "url", max: 500 },
    ],
  },
  slots: {
    maxItems: 28,
    fields: [
      { name: "day", kind: "select", options: WEEK_DAYS, required: true },
      { name: "start", kind: "time", required: true },
      { name: "end", kind: "time", required: true },
    ],
  },
  unavailable: {
    maxItems: 20,
    fields: [
      { name: "from", kind: "date", required: true },
      { name: "to", kind: "date", required: true },
      { name: "note", kind: "text", max: 200 },
    ],
  },
} as const satisfies Record<string, ListSpec>;

export type ListName = keyof typeof LIST_SPECS;
export type EntryValue = string | number | null;
export type Entry = Record<string, EntryValue>;

function cleanValue(spec: FieldSpec, raw: unknown): EntryValue {
  if (spec.kind === "year") {
    const text = typeof raw === "number" ? String(raw) : typeof raw === "string" ? raw.trim() : "";
    if (text === "") return null;
    const year = Number(text);
    return Number.isInteger(year) ? year : Number.NaN;
  }
  const text = typeof raw === "string" ? raw.normalize("NFC").trim() : typeof raw === "number" ? String(raw) : "";
  return text === "" ? null : text;
}

/** One entry with every field present (null when empty), so it compares equal to the stored entry. */
export function cleanEntry(name: ListName, raw: Record<string, unknown>): Entry {
  const fields: readonly FieldSpec[] = LIST_SPECS[name].fields;
  const entry: Entry = Object.fromEntries(fields.map((spec) => [spec.name, cleanValue(spec, raw[spec.name])]));
  // A conditional field is cleared when its condition no longer holds (e.g. degree changed from "other").
  return Object.fromEntries(
    Object.entries(entry).map(([key, value]) => {
      const spec = fields.find((field) => field.name === key);
      return [key, spec?.when && entry[spec.when.field] !== spec.when.value ? null : value];
    }),
  );
}

export function isEmptyEntry(name: ListName, entry: Entry): boolean {
  // Rows left blank (only defaulted selects filled) are dropped instead of failing validation.
  return LIST_SPECS[name].fields.every((spec: FieldSpec) => spec.kind === "select" || entry[spec.name] === null);
}

/** Problems the editor flags before submit: a required field is empty or a year is not a whole number. */
export function entryProblems(name: ListName, entry: Entry): string[] {
  return LIST_SPECS[name].fields
    .filter((spec: FieldSpec) => {
      if (spec.when && entry[spec.when.field] !== spec.when.value) return false;
      const value = entry[spec.name];
      if (Number.isNaN(value)) return true;
      if (spec.options && value !== null && !spec.options.includes(String(value))) return true;
      return (spec.required || spec.when !== undefined) && value === null;
    })
    .map((spec: FieldSpec) => spec.name);
}

/**
 * Parse the editor's JSON for one list. Blank rows are dropped. Returns null
 * when the JSON is malformed, too long, or a row has a problem (the backend
 * validates again and is the authority).
 */
export function parseEntries(name: ListName, json: string): Entry[] | null {
  let raw: unknown;
  try {
    raw = JSON.parse(json);
  } catch {
    return null;
  }
  if (!Array.isArray(raw)) return null;
  const rows = raw
    .filter((row): row is Record<string, unknown> => row !== null && typeof row === "object" && !Array.isArray(row))
    .map((row) => cleanEntry(name, row))
    .filter((entry) => !isEmptyEntry(name, entry));
  if (rows.length > LIST_SPECS[name].maxItems) return null;
  return rows.some((entry) => entryProblems(name, entry).length > 0) ? null : rows;
}

/** A blank row for the editor: selects start on their first option. */
export function blankEntry(name: ListName): Record<string, string> {
  return Object.fromEntries(
    LIST_SPECS[name].fields.map((spec: FieldSpec) => [spec.name, spec.kind === "select" && spec.options ? spec.options[0] : ""]),
  );
}

/** Stored entries as editor rows (all values as strings). */
export function toRows(entries: readonly object[]): Record<string, string>[] {
  return entries.map((entry) =>
    Object.fromEntries(
      Object.entries(entry).map(([key, value]) => [key, value === null || value === undefined ? "" : String(value)]),
    ),
  );
}
