import "server-only";

import {
  backend,
  backendOrNull,
  backendRequest,
  sessionToken,
  withDemoFallback,
  type Api,
} from "@/lib/api/backendClient";
import type { ShownDetails } from "@/lib/api/lawyerTypes";
import {
  clientCase,
  clientProfile,
  storedSummaries,
} from "@/lib/mock/client";
import { chooseUpdateText, type UpdateLanguage } from "@/lib/clientUpdateLanguage";
import { dictionaries } from "@/lib/i18n";
import { getSession } from "@/lib/session";

/*
 * Client portal data. The client reads only client-visible data (Rule 8):
 * published updates, shared documents and the confirmed next hearing, through
 * /api/v1/client/... . When the backend is unreachable the demo data is shown
 * with a demo-data label.
 */

export type Localized = { en: string; bn: string };
export type StageState = "complete" | "current" | "upcoming";

export type ClientProfile = {
  name: Localized;
};

export type CaseStage = {
  id: string;
  label: Localized;
  note: Localized;
  state: StageState;
};

/** Only the fields the lawyer filled in and allows clients to see; the rest are null. */
export type LawyerContact = {
  name: Localized;
  /** Photo version when the lawyer shows it; null shows initials. */
  photoId: string | null;
  firm: Localized | null;
  phone: string | null;
  email: string | null;
  details: ShownDetails;
};

export type NextHearing = {
  day: number;
  month: Localized;
  year: number;
  place: Localized;
  dateLabel: Localized;
};

export type SharedDocument = {
  id: string;
  /** Download path (proxied and authorized per case by the backend); null in demo mode. */
  href: string | null;
  format: "PDF";
  name: Localized;
  size: Localized;
  sharedOn: Localized;
};

export type ClientSummary = {
  id: string;
  title: Localized;
  excerpt: Localized;
  publishedOn: Localized;
  /** The PDF language per UI language: English only where the lawyer approved the English text. */
  pdfLanguage: { en: UpdateLanguage; bn: UpdateLanguage };
};

export type ClientSummarySectionId =
  | "keyNotes"
  | "laws"
  | "risks"
  | "rights"
  | "notes"
  | "nextSteps";

export type ClientSummarySection = {
  id: ClientSummarySectionId;
  text: Localized;
};

export type ClientSummaryDetail = ClientSummary & {
  sections: ClientSummarySection[];
};

export type ClientCaseOption = { id: string; title: Localized };

export type ClientCase = {
  id: string;
  title: Localized;
  statusLabel: Localized;
  caseType: Localized;
  court: Localized;
  hearingNumber: number;
  stages: CaseStage[];
  nextHearing: NextHearing | null;
  lawyer: LawyerContact;
  documents: SharedDocument[];
  summaries: ClientSummary[];
  /** Every case the client is linked to (for the case switcher). */
  cases: ClientCaseOption[];
};

function approvedSummaries(): ClientSummary[] {
  return storedSummaries
    .filter(
      (summary) =>
        summary.status === "approved" &&
        (summary.caseId ?? clientCase.id) === clientCase.id,
    )
    .map(({ id, title, excerpt, publishedOn }) => ({
      id,
      title,
      excerpt,
      publishedOn,
      pdfLanguage: { en: "en", bn: "bn" },
    }));
}

function defaultSections(summary: Pick<ClientSummary, "excerpt">): ClientSummarySection[] {
  return [
    { id: "keyNotes", text: summary.excerpt },
    {
      id: "laws",
      text: {
        en: "No legal provision is shared in this update. Ask your lawyer if you need the legal basis explained.",
        bn: "এই আপডেটে কোনো আইনি ধারা শেয়ার করা হয়নি। আইনি ভিত্তি বুঝতে চাইলে আপনার আইনজীবীকে জিজ্ঞাসা করুন।",
      },
    },
    {
      id: "risks",
      text: {
        en: "Your lawyer has reviewed what this means for your case. Ask about anything that affects you.",
        bn: "এটি আপনার মামলার জন্য কী অর্থ বহন করে, আপনার আইনজীবী তা পর্যালোচনা করেছেন। আপনার ওপর প্রভাব ফেলে এমন কিছু থাকলে জিজ্ঞাসা করুন।",
      },
    },
    {
      id: "rights",
      text: {
        en: "You have the right to be kept informed and to ask your lawyer questions.",
        bn: "তথ্য জানার এবং আপনার আইনজীবীকে প্রশ্ন করার অধিকার আপনার আছে।",
      },
    },
    {
      id: "notes",
      text: {
        en: "This is a short update approved for you by your lawyer.",
        bn: "এটি আপনার আইনজীবীর অনুমোদিত একটি সংক্ষিপ্ত আপডেট।",
      },
    },
    {
      id: "nextSteps",
      text: {
        en: "Contact your lawyer if you need help with the next step.",
        bn: "পরবর্তী ধাপে সহায়তা প্রয়োজন হলে আপনার আইনজীবীর সাথে যোগাযোগ করুন।",
      },
    },
  ];
}

function same(text: string | null | undefined): Localized {
  const value = text ?? "";
  return { en: value, bn: value };
}

function dateLabel(iso: string, options: Intl.DateTimeFormatOptions): Localized {
  const date = new Date(iso);
  return {
    en: new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dhaka", ...options }).format(date),
    bn: new Intl.DateTimeFormat("bn-BD", { timeZone: "Asia/Dhaka", ...options }).format(date),
  };
}

const DAY_MONTH_YEAR: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" };
const EXCERPT_CHARS = 180;

type UpdateRow = Api["app__client_portal__schemas__ClientUpdateResponse"];

function excerptOf(body: string): string {
  return body.length > EXCERPT_CHARS ? `${body.slice(0, EXCERPT_CHARS)}…` : body;
}

/** The Bangla text, or the approved English text for an English-language client (see clientUpdateLanguage.ts). */
function textsOf(row: UpdateRow) {
  return { en: chooseUpdateText(row, "en"), bn: chooseUpdateText(row, "bn") };
}

function toSummary(row: UpdateRow): ClientSummary {
  const text = textsOf(row);
  return {
    id: row.id,
    title: { en: text.en.title, bn: text.bn.title },
    excerpt: { en: excerptOf(text.en.body), bn: excerptOf(text.bn.body) },
    publishedOn: row.published_at ? dateLabel(row.published_at, DAY_MONTH_YEAR) : same(""),
    pdfLanguage: { en: text.en.pdfLanguage, bn: text.bn.pdfLanguage },
  };
}

function toNextHearing(
  row: Api["ClientHearingResponse"] | null,
  court: string | null,
): NextHearing | null {
  if (!row?.scheduled_at) return null;
  const date = new Date(row.scheduled_at);
  const part = (option: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dhaka", ...option }).format(date);
  return {
    day: Number(part({ day: "numeric" })),
    month: dateLabel(row.scheduled_at, { month: "short" }),
    year: Number(part({ year: "numeric" })),
    place: same(row.court_room ?? court ?? ""),
    dateLabel: dateLabel(row.scheduled_at, { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }),
  };
}

function bothLanguages(read: (copy: (typeof dictionaries)["en"]) => string): Localized {
  return { en: read(dictionaries.en), bn: read(dictionaries.bn) };
}

/** Progress derived by the backend from client-visible data (confirmed hearings, published updates, status). */
function stagesFor(progress: Api["ClientCaseResponse"]["progress"]): CaseStage[] {
  const note = {
    complete: bothLanguages((copy) => copy.caseDetail.complete),
    current: bothLanguages((copy) => copy.caseDetail.inProgress),
    upcoming: bothLanguages((copy) => copy.caseDetail.upcoming),
  };
  return progress.map((stage) => ({
    id: stage.id,
    label: bothLanguages((copy) => copy.caseDetail.stages[stage.id]),
    note: note[stage.state],
    state: stage.state,
  }));
}

async function myCases(): Promise<Api["ClientCaseResponse"][]> {
  return backend<Api["ClientCaseResponse"][]>("/api/v1/client/cases");
}

function clientCaseUrl(caseId: string, suffix: string) {
  return `/api/v1/client/cases/${encodeURIComponent(caseId)}${suffix}`;
}

export async function getClientProfile(): Promise<ClientProfile> {
  const user = (await getSession())?.user;
  return user ? { name: same(user.full_name || user.email) } : clientProfile;
}

/**
 * One of the client's cases: the requested one, else the case with the newest
 * published update (the backend lists that first). Every linked case is
 * offered in the switcher, so an update shared on any case is reachable.
 */
export async function getClientCase(caseId?: string): Promise<ClientCase | null> {
  return withDemoFallback<ClientCase | null>(
    async () => {
      const rows = await myCases();
      const row = rows.find((item) => item.id === caseId) ?? rows[0];
      if (!row) return null;
      const [hearing, documents, updates, lawyer] = await Promise.all([
        backendOrNull<Api["ClientHearingResponse"] | null>(clientCaseUrl(row.id, "/hearing")),
        backend<Api["ClientDocumentResponse"][]>(clientCaseUrl(row.id, "/documents")),
        backend<Api["app__client_portal__schemas__ClientUpdateResponse"][]>(clientCaseUrl(row.id, "/updates")),
        backendOrNull<Api["LawyerContact"]>(clientCaseUrl(row.id, "/lawyer")),
      ]);
      const closed = row.status === "closed";
      return {
        id: row.id,
        title: same(row.title),
        statusLabel: closed ? { en: "Closed", bn: "নিষ্পন্ন" } : { en: "Active", bn: "সক্রিয়" },
        caseType: same(row.case_type),
        court: same(row.court ?? ""),
        hearingNumber: updates.length,
        stages: stagesFor(row.progress),
        nextHearing: toNextHearing(hearing, row.court ?? null),
        // The lead lawyer's contact card: only fields the lawyer filled in and allows.
        lawyer: {
          name: lawyer?.full_name ? same(lawyer.full_name) : { en: "Your lawyer", bn: "আপনার আইনজীবী" },
          firm: lawyer?.firm ? same(lawyer.firm) : null,
          phone: lawyer?.phone ?? null,
          email: lawyer?.email ?? null,
          photoId: lawyer?.photo_id ?? null,
          details: {
            barEnrollmentNo: lawyer?.bar_enrollment_no,
            courts: lawyer?.courts,
            practiceAreas: lawyer?.practice_areas,
            yearsExperience: lawyer?.years_experience,
            officeAddress: lawyer?.office_address,
            languages: lawyer?.languages,
            bio: lawyer?.bio,
          },
        },
        documents: documents.map((document) => ({
          id: document.id,
          href: `/client/documents/${encodeURIComponent(document.document_id)}/download`,
          format: "PDF" as const,
          name: same(document.display_name),
          size: same(""),
          sharedOn: dateLabel(document.shared_at, DAY_MONTH_YEAR),
        })),
        summaries: updates.map(toSummary),
        cases: rows.map((item) => ({ id: item.id, title: same(item.title) })),
      };
    },
    () => ({ ...clientCase, summaries: approvedSummaries(), cases: [] }),
  );
}

export async function getApprovedSummary(summaryId: string): Promise<ClientSummaryDetail | null> {
  return withDemoFallback(
    async () => {
      for (const row of await myCases()) {
        const updates = await backend<UpdateRow[]>(clientCaseUrl(row.id, "/updates"));
        const update = updates.find((item) => item.id === summaryId);
        if (update) {
          const summary = toSummary(update);
          const [, ...rest] = defaultSections(summary);
          const text = textsOf(update);
          return { ...summary, sections: [{ id: "keyNotes", text: { en: text.en.body, bn: text.bn.body } }, ...rest] };
        }
      }
      return null;
    },
    () => demoSummary(summaryId),
  );
}

function demoSummary(summaryId: string): ClientSummaryDetail | null {
  const summary = storedSummaries.find(
    (item) =>
      item.id === summaryId &&
      item.status === "approved" &&
      (item.caseId ?? clientCase.id) === clientCase.id,
  );

  if (!summary) return null;

  return {
    id: summary.id,
    title: summary.title,
    excerpt: summary.excerpt,
    publishedOn: summary.publishedOn,
    pdfLanguage: { en: "en", bn: "bn" },
    sections:
      summary.sections && summary.sections.length > 0
        ? summary.sections
        : defaultSections(summary),
  };
}

/**
 * Stream a client file from the backend (approved summary PDF or shared
 * document). The backend authorizes per case; 404 for anything not visible
 * to this client. Returns null for no access, NOT_CONFIGURED in demo mode.
 */
export async function clientFile(path: string): Promise<Response | null | "NOT_CONFIGURED"> {
  const token = await sessionToken();
  if (!token) return "NOT_CONFIGURED";
  const response = await backendRequest(path, { token });
  if (response.status === 404 || response.status === 403) return null;
  if (!response.ok) throw new Error(`Backend returned ${response.status}.`);
  return response;
}

export function summaryPdfPath(summaryId: string, language: "en" | "bn") {
  return `/api/v1/client/updates/${encodeURIComponent(summaryId)}/pdf?language=${language}`;
}

export function documentDownloadPath(documentId: string) {
  return `/api/v1/client/documents/${encodeURIComponent(documentId)}/download`;
}
