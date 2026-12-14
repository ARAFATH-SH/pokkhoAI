import "server-only";

import {
  BackendError,
  backend,
  caseUrl,
  withDemoFallback,
  type Api,
} from "@/lib/api/backendClient";
import {
  isEmptySummary,
  researchActions,
  type SummarySectionsData,
} from "@/lib/summarySections";

/*
 * The lawyer's client summaries (Bangla drafts built from the latest analysis,
 * strategy and hearing). Every call runs as the signed-in lawyer; the backend
 * checks case membership and can_run_ai. Drafts never reach the client until
 * the lawyer approves one (Rule 8).
 */

export type ClientSummaryVersion = Api["ClientSummaryOut"];

/**
 * ok: the backend accepted the call. error: `code` is the backend problem code
 * (AI_PROVIDERS_UNAVAILABLE, AI_TOKEN_BUDGET_EXCEEDED) or HTTP_<status> when it
 * sent none. NOT_CONFIGURED: demo mode or no AI provider (plain 503).
 */
export type SummaryResult =
  | { status: "ok" }
  | { status: "error"; code: string }
  | { status: "NOT_CONFIGURED" };

const MAX_TITLE = 300;
const MAX_BODY = 20_000;

function summariesUrl(caseId: string, suffix = "") {
  return caseUrl(caseId, `/client-summaries${suffix}`);
}

function summaryUrl(caseId: string, summaryId: string, action: string) {
  return summariesUrl(caseId, `/${encodeURIComponent(summaryId)}/${action}`);
}

/** All versions, newest first; [] in demo mode (no client summaries without the backend). */
export async function listClientSummaries(caseId: string): Promise<ClientSummaryVersion[]> {
  return withDemoFallback(
    async () => {
      try {
        return await backend<ClientSummaryVersion[]>(summariesUrl(caseId));
      } catch (error) {
        // A missing case or permission must not break the whole matter page.
        if (error instanceof BackendError) return [];
        throw error;
      }
    },
    () => [],
  );
}

async function summaryCall(call: () => Promise<unknown>): Promise<SummaryResult> {
  return withDemoFallback<SummaryResult>(
    async () => {
      try {
        await call();
        return { status: "ok" };
      } catch (error) {
        if (!(error instanceof BackendError)) throw error;
        if (error.code) return { status: "error", code: error.code };
        if (error.status === 503) return { status: "NOT_CONFIGURED" };
        return { status: "error", code: `HTTP_${error.status}` };
      }
    },
    () => ({ status: "NOT_CONFIGURED" }),
  );
}

export async function createClientSummary(caseId: string): Promise<SummaryResult> {
  return summaryCall(() => backend(summariesUrl(caseId), { method: "POST", json: {} }));
}

/** sectionsBn for a structured summary; bodyBn only for a summary in the old single-text format. */
export type SummaryEditInput =
  | { baseVersion: number; titleBn: string; sectionsBn: SummarySectionsData }
  | { baseVersion: number; titleBn: string; bodyBn: string };

const MAX_SECTION = 1_200;
const MAX_ITEMS = 8;

function normalizedSections(data: SummarySectionsData): SummarySectionsData | null {
  const text = (value: string | undefined) => (value ?? "").normalize("NFC").trim();
  const list = (values: string[] | undefined) => (values ?? []).map(text).filter(Boolean);
  const sections: SummarySectionsData = {
    case_overview: text(data.case_overview),
    current_status: text(data.current_status),
    last_hearing: { date: data.last_hearing?.date ?? null, summary: text(data.last_hearing?.summary) },
    next_hearing: { date: data.next_hearing?.date ?? null, summary: text(data.next_hearing?.summary) },
    client_actions: list(data.client_actions),
    next_steps: list(data.next_steps),
    law_mention: text(data.law_mention),
    notes: text(data.notes),
  };
  const texts = [sections.case_overview, sections.current_status, sections.last_hearing?.summary,
    sections.next_hearing?.summary, sections.law_mention, sections.notes,
    ...(sections.client_actions ?? []), ...(sections.next_steps ?? [])];
  const fits = texts.every((value) => (value ?? "").length <= MAX_SECTION) &&
    (sections.client_actions ?? []).length <= MAX_ITEMS && (sections.next_steps ?? []).length <= MAX_ITEMS;
  return fits && !isEmptySummary(sections) && researchActions(sections.client_actions ?? []).length === 0
    ? sections
    : null;
}

/** The lawyer's edit, saved as a new version of the latest one (409 when it is no longer the latest). */
export async function editClientSummary(
  caseId: string,
  summaryId: string,
  input: SummaryEditInput,
): Promise<SummaryResult> {
  const titleBn = input.titleBn.normalize("NFC").trim();
  const validBase = Number.isInteger(input.baseVersion) && input.baseVersion >= 1;
  if (!validBase || titleBn.length === 0 || titleBn.length > MAX_TITLE) return { status: "error", code: "INVALID_INPUT" };
  let json: Api["SummaryEdit"];
  if ("sectionsBn" in input) {
    const sections = normalizedSections(input.sectionsBn);
    if (!sections) return { status: "error", code: "INVALID_INPUT" };
    json = { base_version: input.baseVersion, title_bn: titleBn, sections_bn: sections as Api["SummarySections"] };
  } else {
    const bodyBn = input.bodyBn.normalize("NFC").trim();
    if (bodyBn.length === 0 || bodyBn.length > MAX_BODY) return { status: "error", code: "INVALID_INPUT" };
    json = { base_version: input.baseVersion, title_bn: titleBn, body_bn: bodyBn };
  }
  return summaryCall(() => backend(summaryUrl(caseId, summaryId, "versions"), { method: "POST", json }));
}

/** Generate the English reference text for one version (once; cached by the backend). */
export async function generateSummaryEnglish(caseId: string, summaryId: string): Promise<SummaryResult> {
  return summaryCall(() => backend(summaryUrl(caseId, summaryId, "english"), { method: "POST", json: {} }));
}

/** Publish a version to the client; the previously shared one is withdrawn by the backend. */
export async function approveClientSummary(
  caseId: string,
  summaryId: string,
  shareEnglish: boolean,
  confirmOutdated = false,
): Promise<SummaryResult> {
  return summaryCall(() =>
    backend(summaryUrl(caseId, summaryId, "approve"), {
      method: "POST",
      json: { share_english: shareEnglish, confirm_outdated: confirmOutdated } satisfies Api["SummaryApprove"],
    }),
  );
}
