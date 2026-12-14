/**
 * Professional-conduct wording check for profile free text, mirroring
 * backend/app/lawyer/professional.py (_CONDUCT). The backend is the authority
 * (422 PROFILE_CONDUCT_WORDING); this only warns the lawyer while typing.
 * Links, phones, emails, times and dates are not free text and are skipped.
 * Pure, no imports, so `node --test` can load it.
 */

// Bangla "য়" may be precomposed (U+09DF) or য + nukta (NFC gives the latter).
const YA = "(?:\\u09DF|\\u09AF\\u09BC)";
const WIN = `জ${YA}`;

const PATTERNS: readonly RegExp[] = [
  /[0-9০-৯]+(?:[.,][0-9০-৯]+)?\s*(?:%|٪|percent\b|per\s*cent\b|শতাংশ|পার্সেন্ট)/giu,
  /%|٪/gu,
  /\b(?:guarantee[sd]?|guaranteeing|assured\s+(?:result|outcome|success|win)s?|win(?:ning)?\s*rate|success\s*rate|never\s+lost|always\s+win\w*|sure\s+win|certain\s+(?:win|victory|success))\b/giu,
  new RegExp(
    `গ্যারান্টি|গ্যারান্টেড|নিশ্চিত\\s*(?:${WIN}|ফল|সাফল্য)|${WIN}ের\\s*হার|সাফল্যের\\s*হার|শতভাগ|কখনো\\s*হারিনি|সবসম${YA}\\s*জিতি`,
    "gu",
  ),
];

/** Field names that are not free text (links, phones, emails, times, dates). */
export const NOT_TEXT_FIELDS: ReadonlySet<string> = new Set([
  "link", "chamber_map_url", "public_email", "public_phone", "chamber_phone", "phone", "start", "end",
  "from", "to", "timezone",
]);

function textFindings(text: string): string[] {
  const normalized = text.normalize("NFC");
  return PATTERNS.flatMap((pattern) => [...normalized.matchAll(pattern)].map((match) => match[0].trim()));
}

function findings(value: unknown, key: string | null): string[] {
  if (key !== null && NOT_TEXT_FIELDS.has(key)) return [];
  if (typeof value === "string") return textFindings(value);
  if (Array.isArray(value)) return value.flatMap((item) => findings(item, key));
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([name, item]) => findings(item, name));
  }
  return [];
}

/**
 * Phrases that claim a success rate, a percentage or a guaranteed result,
 * deduplicated. A bare "%" is dropped when a longer phrase already contains it.
 */
export function conductFindings(value: unknown, key: string | null = null): string[] {
  const hits = [...new Set(findings(value, key))];
  return hits.filter((hit) => !((hit === "%" || hit === "٪") && hits.some((other) => other !== hit && other.includes(hit))));
}

/** The backend's comma-separated `params.phrases`, as a clean list. */
export function phrasesFrom(param: string | null | undefined): string[] {
  return (param ?? "").split(",").map((phrase) => phrase.trim()).filter(Boolean).slice(0, 10);
}
