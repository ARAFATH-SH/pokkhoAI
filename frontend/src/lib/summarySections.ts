// Structured client-summary sections: headings, dates and which sections are shown (no alias imports, so
// `node --test` loads this file directly; see tests/summarySections.test.mjs). Mirrors
// backend/app/client_summaries/sections.py. Empty sections are hidden; there is never placeholder text.

export type SummaryLanguage = "en" | "bn";

export type HearingPart = { date?: string | null; summary?: string };

export type SummarySectionsData = {
  case_overview?: string;
  current_status?: string;
  last_hearing?: HearingPart;
  next_hearing?: HearingPart;
  client_actions?: string[];
  next_steps?: string[];
  law_mention?: string;
  notes?: string;
};

export const SECTION_ORDER = [
  "case_overview",
  "current_status",
  "last_hearing",
  "next_hearing",
  "client_actions",
  "next_steps",
  "law_mention",
  "notes",
] as const;

export type SectionKey = (typeof SECTION_ORDER)[number];
export type TextKey = "case_overview" | "current_status" | "law_mention" | "notes";
export type ListKey = "client_actions" | "next_steps";
export type HearingKey = "last_hearing" | "next_hearing";

export const SECTION_HEADINGS: Record<SummaryLanguage, Record<SectionKey, string>> = {
  bn: {
    case_overview: "মামলার বিষয়",
    current_status: "বর্তমান অবস্থা",
    last_hearing: "শেষ শুনানি",
    next_hearing: "পরবর্তী শুনানি",
    client_actions: "আপনাকে যা করতে হবে",
    next_steps: "পরবর্তী ধাপ",
    law_mention: "প্রযোজ্য আইন",
    notes: "অন্যান্য তথ্য",
  },
  en: {
    case_overview: "About the case",
    current_status: "Where the case stands",
    last_hearing: "Last hearing",
    next_hearing: "Next hearing",
    client_actions: "What you need to do",
    next_steps: "Next steps",
    law_mention: "Law that applies",
    notes: "Notes",
  },
};

/** The disclaimer, once per summary, in the summary's language (same text as the backend). */
export const SUMMARY_DISCLAIMER: Record<SummaryLanguage, string> = {
  bn: "এটি আপনার আইনজীবীর পক্ষ থেকে সহজ ভাষায় একটি হালনাগাদ, আইনি পরামর্শ নয়। কোনো প্রশ্ন থাকলে আপনার আইনজীবীর সাথে কথা বলুন।",
  en: "This is a plain-language update from your lawyer, not legal advice. Please talk to your lawyer if you have any questions.",
};

const MONTHS: Record<SummaryLanguage, readonly string[]> = {
  bn: ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"],
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
};

const BANGLA_DIGITS = "০১২৩৪৫৬৭৮৯";

function banglaDigits(value: string): string {
  return value.replace(/[0-9]/g, (digit) => BANGLA_DIGITS[Number(digit)]);
}

/** "2026-12-22" -> "২২ ডিসেম্বর ২০২৬" (bn) / "22 December 2026" (en); "" when missing or invalid. */
export function formatSummaryDate(iso: string | null | undefined, language: SummaryLanguage): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? "");
  if (!match) return "";
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  if (month < 1 || month > 12 || day < 1 || day > 31) return "";
  const text = `${day} ${MONTHS[language][month - 1]} ${year}`;
  return language === "bn" ? banglaDigits(text) : text;
}

export type VisibleSection = {
  key: SectionKey;
  heading: string;
  kind: "text" | "list" | "hearing";
  /** Text: one paragraph. List: one item per entry. Hearing: the formatted date (or ""), then the summary. */
  lines: string[];
};

const clean = (value: unknown) => (typeof value === "string" ? value.trim() : "");

/** The non-empty sections, in order, with headings in the summary's language. */
export function visibleSections(data: SummarySectionsData, language: SummaryLanguage): VisibleSection[] {
  const shown: VisibleSection[] = [];
  for (const key of SECTION_ORDER) {
    const heading = SECTION_HEADINGS[language][key];
    if (key === "last_hearing" || key === "next_hearing") {
      const part = data[key];
      const date = formatSummaryDate(part?.date, language);
      const summary = clean(part?.summary);
      if (date || summary) shown.push({ key, heading, kind: "hearing", lines: [date, summary] });
    } else if (key === "client_actions" || key === "next_steps") {
      const items = (data[key] ?? []).map(clean).filter(Boolean);
      if (items.length > 0) shown.push({ key, heading, kind: "list", lines: items });
    } else {
      const text = clean(data[key]);
      if (text) shown.push({ key, heading, kind: "text", lines: [text] });
    }
  }
  return shown;
}

/** Loose JSON from the API -> sections, or null for an update written as one text (the old format). */
export function parseSections(value: unknown): SummarySectionsData | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const raw = value as Record<string, unknown>;
  const text = (key: string) => clean(raw[key]);
  const list = (key: string) =>
    Array.isArray(raw[key]) ? (raw[key] as unknown[]).filter((item): item is string => typeof item === "string") : [];
  const hearing = (key: string): HearingPart => {
    const part = raw[key];
    if (!part || typeof part !== "object") return { date: null, summary: "" };
    const record = part as Record<string, unknown>;
    return { date: typeof record.date === "string" ? record.date : null, summary: clean(record.summary) };
  };
  return {
    case_overview: text("case_overview"),
    current_status: text("current_status"),
    last_hearing: hearing("last_hearing"),
    next_hearing: hearing("next_hearing"),
    client_actions: list("client_actions"),
    next_steps: list("next_steps"),
    law_mention: text("law_mention"),
    notes: text("notes"),
  };
}

export type StructuredUpdate = {
  language: SummaryLanguage;
  sections?: unknown;
  alt_body?: string | null;
  alt_language?: SummaryLanguage | null;
  alt_sections?: unknown;
};

/**
 * The sections the client reads, chosen like the text in clientUpdateLanguage.ts: the approved alternative
 * language when it matches the client's language, otherwise the update as written. null: the update is one
 * text (old format), show it as written.
 */
export function chooseSections(
  update: StructuredUpdate,
  language: SummaryLanguage,
): { language: SummaryLanguage; sections: SummarySectionsData } | null {
  if (update.alt_body?.trim() && update.alt_language === language) {
    const alt = parseSections(update.alt_sections);
    return alt ? { language, sections: alt } : null;
  }
  const sections = parseSections(update.sections);
  return sections ? { language: update.language, sections } : null;
}

/** An old-format body already ends with a disclaimer; do not show a second one. */
export function hasDisclaimer(body: string): boolean {
  return Object.values(SUMMARY_DISCLAIMER).some((text) => body.includes(text));
}

// Things a client cannot be asked to do (research or collect laws); mirrors the backend check.
// "আইনজীবী" (lawyer) is fine, so "আইন" only counts when it does not start that word.
const NOT_FOR_CLIENT =
  /আইন(?!জীবী)|ধারা|বিধি|প্রবিধান|অধ্যাদেশ|গবেষণা|রায়\s*খুঁজ|নজির|\b(?:research|laws?|legal provisions?|regulations?|statutes?|sections?|ordinances?|case law|precedents?)\b/i;

/** Client actions the backend will refuse: they ask the client to research or collect laws. */
export function researchActions(items: readonly string[]): string[] {
  return items.map((item) => item.trim()).filter((item) => item && NOT_FOR_CLIENT.test(item));
}

/** One list item per line in the editor; blank lines dropped. */
export function linesToItems(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** The editor's state: each section's text; list sections hold one item per line, hearings their summary. */
export type SectionDraft = Record<SectionKey, string>;

export function toDraft(data: SummarySectionsData): SectionDraft {
  return {
    case_overview: data.case_overview ?? "",
    current_status: data.current_status ?? "",
    last_hearing: data.last_hearing?.summary ?? "",
    next_hearing: data.next_hearing?.summary ?? "",
    client_actions: (data.client_actions ?? []).join("\n"),
    next_steps: (data.next_steps ?? []).join("\n"),
    law_mention: data.law_mention ?? "",
    notes: data.notes ?? "",
  };
}

/** The edited sections to save; hearing dates stay those of the record (the backend keeps them too). */
export function fromDraft(draft: SectionDraft, original: SummarySectionsData): SummarySectionsData {
  return {
    case_overview: draft.case_overview.trim(),
    current_status: draft.current_status.trim(),
    last_hearing: { date: original.last_hearing?.date ?? null, summary: draft.last_hearing.trim() },
    next_hearing: { date: original.next_hearing?.date ?? null, summary: draft.next_hearing.trim() },
    client_actions: linesToItems(draft.client_actions),
    next_steps: linesToItems(draft.next_steps),
    law_mention: draft.law_mention.trim(),
    notes: draft.notes.trim(),
  };
}

/** Nothing left to show the client. */
export function isEmptySummary(data: SummarySectionsData, language: SummaryLanguage = "bn"): boolean {
  return visibleSections(data, language).length === 0;
}
