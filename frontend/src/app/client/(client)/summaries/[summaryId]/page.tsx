import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { usedDemoData } from "@/lib/api/backendClient";
import { Icon } from "@/components/Icon";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { getApprovedSummary, type ClientSummaryContent } from "@/lib/api/client";
import { SUMMARY_DISCLAIMER } from "@/lib/summarySections";
import { dictionaries, pick, titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return { title: titleFor(language, "clientSummary") };
}

export default async function ClientSummaryPage({
  params,
  searchParams,
}: {
  params: Promise<{ summaryId: string }>;
  searchParams: Promise<{ download?: string }>;
}) {
  const { summaryId } = await params;
  const { download } = await searchParams;
  const language = await getLanguage();
  const copy = dictionaries[language];
  const summary = await getApprovedSummary(summaryId);

  if (!summary) notFound();

  return (
    <>
      <Link className="back-link" href="/client/dashboard">
        <Icon name="arrow" size={15} />
        {copy.clientSummaries.back}
      </Link>

      <PageHeading
        eyebrow={copy.clientSummaries.eyebrow}
        title={pick(summary.title, language)}
        subtitle={copy.clientSummaries.subtitle}
      />

      {usedDemoData() ? <p className="mock-note">{copy.clientSummaries.mock}</p> : null}

      <article className="panel summary-detail">
        <div className="summary-meta">
          <span className="approved-badge">
            {copy.clientDashboard.approved}
          </span>
          <small>{pick(summary.publishedOn, language)}</small>
        </div>

        <SummaryContent content={summary.content[language]} fallbackDisclaimer={copy.clientSummaries.notLegalAdvice} />

        <a
          className="outline-button small mt-4 inline-flex"
          id="download"
          href={`/client/summaries/${encodeURIComponent(summary.id)}/pdf?language=${pick(summary.pdfLanguage, language)}`}
          download
        >
          <Icon name="download" size={14} />
          {copy.clientSummaries.download}
        </a>

        {download === "NOT_CONFIGURED" ? (
          <p
            className="mt-3 rounded-md border border-dashed border-[color:var(--color-border)] bg-[color:var(--color-surface)] px-3 py-2 text-[9px] font-semibold text-[color:var(--color-muted)]"
            role="status"
          >
            {copy.clientSummaries.downloadNotConfigured}
          </p>
        ) : null}
      </article>
    </>
  );
}

function Disclaimer({ text, lang }: { text: string; lang?: string }) {
  return (
    <aside className="mt-6 rounded-lg border border-[#e8d9b5] bg-[#fbf6e9] px-4 py-3" lang={lang}>
      <p className="text-[10px] leading-relaxed text-[#6b5326]">{text}</p>
    </aside>
  );
}

/** One section per heading, in the summary's language; empty sections never reach this page. */
function SummaryContent({ content, fallbackDisclaimer }: { content: ClientSummaryContent; fallbackDisclaimer: string }) {
  if (content.kind === "text") {
    return (
      <>
        <p className="mt-5 whitespace-pre-line text-[12px] leading-relaxed text-[#3c4347]">{content.body}</p>
        {content.showDisclaimer ? <Disclaimer text={fallbackDisclaimer} /> : null}
      </>
    );
  }
  return (
    <div lang={content.language}>
      <div className="mt-5 grid gap-5">
        {content.sections.map((section) => (
          <section
            key={section.key}
            className="border-t border-[color:var(--color-border)] pt-4 first:border-0 first:pt-0"
          >
            <h2 className="m-0 text-[13px] font-bold text-[color:var(--color-ink)]">{section.heading}</h2>
            {section.kind === "list" ? (
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[12px] leading-relaxed text-[#3c4347]">
                {section.lines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : (
              section.lines
                .filter(Boolean)
                .map((line, index) => (
                  <p
                    key={line}
                    className={`mt-1.5 text-[12px] leading-relaxed text-[#3c4347]${
                      section.kind === "hearing" && index === 0 && section.lines[0] ? " font-semibold" : ""
                    }`}
                  >
                    {line}
                  </p>
                ))
            )}
          </section>
        ))}
      </div>
      <Disclaimer text={SUMMARY_DISCLAIMER[content.language]} lang={content.language} />
    </div>
  );
}
