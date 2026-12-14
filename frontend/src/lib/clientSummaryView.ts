// Pure helpers for the lawyer's client-summary panel (no alias imports, so `node --test` loads this
// file directly; see tests/clientSummaryView.test.mjs).
import { dateLabel, localizeNumber, type ProvenanceLanguage } from "./provenance.ts";

export type NumberCheckInput = {
  ok?: boolean | null;
  unmatched_numbers?: string[];
  forbidden?: string[];
} | null | undefined;

export type NumberCheckCopy = {
  numberWarning: string; // "Check these numbers before sharing"
  unmatchedNumbers: string; // "Not found in the case record: {items}"
  forbiddenWords: string; // "Prediction or percentage wording: {items}"
};

export type SummaryWarning = { title: string; lines: string[] };

function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => values[key] ?? "");
}

/** The warning shown when the code check failed (ok === false); null when it passed or never ran. */
export function numberCheckWarning(check: NumberCheckInput, copy: NumberCheckCopy): SummaryWarning | null {
  if (!check || check.ok !== false) return null;
  const unmatched = (check.unmatched_numbers ?? []).filter((item) => item.trim().length > 0);
  const forbidden = (check.forbidden ?? []).filter((item) => item.trim().length > 0);
  const lines = [
    unmatched.length > 0 ? fill(copy.unmatchedNumbers, { items: unmatched.join(", ") }) : null,
    forbidden.length > 0 ? fill(copy.forbiddenWords, { items: forbidden.join(", ") }) : null,
  ].filter((line): line is string => line !== null);
  return { title: copy.numberWarning, lines };
}

export type SummaryProvenanceCopy = {
  fromBoth: string; // "From Analysis v{analysis} · Strategy v{strategy}"
  fromAnalysis: string; // "From Analysis v{analysis}"
};

/** "From Analysis v3 · Strategy v2" (Bangla digits in Bangla); empty when the analysis version is unknown. */
export function summaryProvenance(
  analysisVersion: number | null,
  strategyVersion: number | null,
  copy: SummaryProvenanceCopy,
  language: ProvenanceLanguage,
): string {
  if (analysisVersion === null) return "";
  const analysis = localizeNumber(language, analysisVersion);
  return strategyVersion === null
    ? fill(copy.fromAnalysis, { analysis })
    : fill(copy.fromBoth, { analysis, strategy: localizeNumber(language, strategyVersion) });
}

/** The English number check arrives as loose JSON; keep only the fields of the known shape. */
export function englishCheck(value: unknown): NumberCheckInput {
  if (!value || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  const strings = (list: unknown) =>
    Array.isArray(list) ? list.filter((item): item is string => typeof item === "string") : [];
  return {
    ok: typeof raw.ok === "boolean" ? raw.ok : null,
    unmatched_numbers: strings(raw.unmatched_numbers),
    forbidden: strings(raw.forbidden),
  };
}

export type ActionReply = { status?: string; code?: string } | null;

/** The message for a failed summary action: a known code's message, NOT_CONFIGURED, or the fallback. */
export function replyMessage(
  reply: ActionReply,
  messages: Record<string, string>,
  notConfigured: string,
  fallback: string,
): string {
  if (reply?.status === "NOT_CONFIGURED") return notConfigured;
  return (reply?.code && messages[reply.code]) || fallback;
}

/** The newest version the client can currently see, if any (versions come newest first). */
export function lastShared<T extends { status: "draft" | "shared" }>(versions: readonly T[]): T | null {
  return versions.find((version) => version.status === "shared") ?? null;
}

/** English can be shared only after it was generated for this version. */
export function hasEnglish(summary: { title_en: string | null; body_en: string | null }): boolean {
  return Boolean(summary.title_en?.trim() && summary.body_en?.trim());
}

/** "Shared with client on 14 Dec 2026" (Dhaka date); null while the version is a draft. */
export function sharedLabel(
  summary: { status: "draft" | "shared"; approved_at: string | null },
  template: string,
  language: ProvenanceLanguage,
): string | null {
  if (summary.status !== "shared" || !summary.approved_at) return null;
  return fill(template, { date: dateLabel(summary.approved_at, language) });
}

export type OutdatedReason =
  | "facts_changed"
  | "documents_changed"
  | "hearing_changed"
  | "analysis_newer"
  | "strategy_newer";

export type OutdatedCopy = {
  outdatedTitle: string; // "Facts changed since this summary — re-run analysis and strategy, then regenerate"
  outdatedReasons: Record<OutdatedReason, string>;
};

/** The staleness warning: null when the summary still matches the case. */
export function outdatedWarning(
  summary: { outdated?: boolean; outdated_reasons?: readonly string[] },
  copy: OutdatedCopy,
): SummaryWarning | null {
  if (!summary.outdated) return null;
  const lines = (summary.outdated_reasons ?? [])
    .map((reason) => copy.outdatedReasons[reason as OutdatedReason])
    .filter((line): line is string => Boolean(line));
  return { title: copy.outdatedTitle, lines };
}

/** Approve & share is blocked while editing, and for an outdated summary until the lawyer confirms. */
export function canApprove(state: {
  disabled: boolean;
  dirty: boolean;
  busy: boolean;
  outdated: boolean;
  confirmOutdated: boolean;
}): boolean {
  return !state.disabled && !state.dirty && !state.busy && (!state.outdated || state.confirmOutdated);
}
