import type { Metadata } from "next";
import Link from "next/link";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { QueueRow } from "@/components/admin/QueueRow";
import {
  QUEUE_FILTERS,
  listQueue,
  queueFilterFrom,
  submissionFiles,
  type ReviewResult,
} from "@/lib/api/adminVerifications";
import { dictionaries, titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";
import "@/app/profile/profile.css";

export async function generateMetadata(): Promise<Metadata> {
  return { title: titleFor(await getLanguage(), "adminVerifications") };
}

const RESULTS: readonly ReviewResult[] = ["reviewed", "note_required", "conflict", "forbidden", "not_found", "invalid", "error"];

/** The verification queue (admin only; guarded by the admin layout, src/proxy.ts and the backend). */
export default async function AdminVerificationsPage({
  searchParams,
}: {
  searchParams: Promise<{ status?: string; show?: string; result?: string }>;
}) {
  const params = await searchParams;
  const language = await getLanguage();
  const copy = dictionaries[language].admin;
  const filter = queueFilterFrom(params.status);
  const [queue, files] = await Promise.all([
    listQueue(filter),
    params.show ? submissionFiles(params.show) : Promise.resolve(undefined),
  ]);
  const result = RESULTS.find((value) => value === params.result);

  return (
    <>
      <PageHeading eyebrow={copy.eyebrow} title={copy.title} subtitle={copy.subtitle} />
      <nav className="profile-tabs" aria-label={copy.filtersLabel}>
        {QUEUE_FILTERS.map((value) => (
          <Link
            key={value}
            href={`/admin/verifications?status=${value}`}
            className={value === filter ? "active" : ""}
            aria-current={value === filter ? "page" : undefined}
          >
            {copy.filters[value]}
          </Link>
        ))}
      </nav>
      {result ? (
        <p className={result === "reviewed" ? "success-note" : "form-error"} role={result === "reviewed" ? "status" : "alert"}>
          {copy.results[result]}
        </p>
      ) : null}
      {queue === null ? (
        <p className="form-error" role="alert">{copy.unavailable}</p>
      ) : queue.length === 0 ? (
        <p className="panel empty-note">{copy.noItems}</p>
      ) : (
        <ul className="queue-list">
          {queue.map((item) => (
            <QueueRow
              key={item.id}
              item={item}
              filter={filter}
              files={item.id === params.show ? (files ?? null) : undefined}
              language={language}
            />
          ))}
        </ul>
      )}
    </>
  );
}
