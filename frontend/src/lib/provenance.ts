// The provenance header of an analysis or strategy version, as plain functions (no alias imports,
// so `node --test` loads this file directly; see tests/provenance.test.mjs).

export type ProvenanceLanguage = "en" | "bn";

export type ProvenanceCopy = {
  version: string; // "Version {number}"
  based: string; // "based on Hearing #{number} ({date})"
  basedNoDate: string; // "based on Hearing #{number}"
  noHearing: string;
  facts: string; // "{count} confirmed facts from: {documents}"
  factsNoDocuments: string; // "{count} confirmed facts"
  model: string; // "model: {model}"
  noModel: string;
  builtFrom: string; // "Built from Analysis v{number}"
};

export type ProvenanceInput = {
  version: number;
  createdAt: string;
  hearing: { number: number; date: string | null } | null;
  factCount: number;
  documentNames: string[];
  provider: string;
  model: string | null;
  /** Strategy only: the analysis version it was built from. */
  builtFromAnalysis?: number;
};

const DHAKA = "Asia/Dhaka";
const BN_DIGITS = ["০", "১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯"];

export function localizeNumber(language: ProvenanceLanguage, value: number | string): string {
  const text = String(value);
  return language === "en" ? text : text.replace(/\d/g, (digit) => BN_DIGITS[Number(digit)]);
}

function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => String(values[key] ?? ""));
}

/** "14 Dec 2026, 09:30" / "১৪ ডিসেম্বর ২০২৬, ০৯:৩০" in Dhaka time. */
export function dateTimeLabel(iso: string, language: ProvenanceLanguage): string {
  return new Intl.DateTimeFormat(language === "bn" ? "bn-BD" : "en-GB", {
    timeZone: DHAKA,
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
}

export function dateLabel(value: string, language: ProvenanceLanguage): string {
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00+06:00`) : new Date(value);
  return new Intl.DateTimeFormat(language === "bn" ? "bn-BD" : "en-GB", {
    timeZone: DHAKA,
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

/**
 * "Version 4 · 14 Dec 2026, 09:30 · based on Hearing #2 (3 Dec 2026) · 7 confirmed facts from: a.pdf, b.pdf
 * · model: groq/openai/gpt-oss-120b". A strategy adds "Built from Analysis v3" after the version.
 */
export function provenanceParts(
  input: ProvenanceInput,
  copy: ProvenanceCopy,
  language: ProvenanceLanguage,
): string[] {
  const n = (value: number) => localizeNumber(language, value);
  const parts = [fill(copy.version, { number: n(input.version) }), dateTimeLabel(input.createdAt, language)];
  if (input.builtFromAnalysis !== undefined) {
    parts.push(fill(copy.builtFrom, { number: n(input.builtFromAnalysis) }));
  }
  parts.push(
    input.hearing
      ? input.hearing.date
        ? fill(copy.based, { number: n(input.hearing.number), date: dateLabel(input.hearing.date, language) })
        : fill(copy.basedNoDate, { number: n(input.hearing.number) })
      : copy.noHearing,
  );
  parts.push(
    input.documentNames.length > 0
      ? fill(copy.facts, { count: n(input.factCount), documents: input.documentNames.join(", ") })
      : fill(copy.factsNoDocuments, { count: n(input.factCount) }),
  );
  parts.push(
    input.provider === "none"
      ? copy.noModel
      : fill(copy.model, { model: input.model ? `${input.provider}/${input.model}` : input.provider }),
  );
  return parts;
}

export function provenanceHeader(input: ProvenanceInput, copy: ProvenanceCopy, language: ProvenanceLanguage): string {
  return provenanceParts(input, copy, language).join(" · ");
}
