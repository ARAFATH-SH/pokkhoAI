import Link from "next/link";
import { Icon } from "@/components/Icon";
import type { UpcomingHearing } from "@/lib/api/priorities";
import { numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";
import { dhakaDay, hearingWhen, matterHref, monthLabel, shiftMonth } from "@/lib/priorityFormat";

type Bucket = "today" | "tomorrow" | "this_week";
const BUCKETS: Bucket[] = ["today", "tomorrow", "this_week"];

function HearingLink({ hearing, language }: { hearing: UpcomingHearing; language: Language }) {
  return (
    <Link className="hearing-row" href={matterHref(hearing.case_id)}>
      <span className="hearing-info">
        <b>{hearing.title}</b>
        <small>
          {hearingWhen(hearing.scheduled_at, language)}
          {hearing.court ? ` · ${hearing.court}` : ""}
          {hearing.court_room ? ` · ${hearing.court_room}` : ""}
          {` · ${hearing.reference_no}`}
        </small>
      </span>
      <Icon name="chevron" size={18} />
    </Link>
  );
}

function MonthGrid({ month, hearings, today, language, query }: {
  month: string; hearings: UpcomingHearing[]; today: string; language: Language; query: string;
}) {
  const copy = prioritiesCopy[language];
  const [year, number] = month.split("-").map(Number);
  const days = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const lead = (new Date(Date.UTC(year, number - 1, 1)).getUTCDay() + 6) % 7; // weeks start Monday
  const byDay = new Map<string, UpcomingHearing[]>();
  for (const hearing of hearings) {
    const day = dhakaDay(hearing.scheduled_at);
    byDay.set(day, [...(byDay.get(day) ?? []), hearing]);
  }
  const link = (target: string) => `/lawyer/today?${new URLSearchParams({ ...Object.fromEntries(new URLSearchParams(query)), month: target })}`;
  return (
    <div className="month-view">
      <div className="month-nav">
        <Link href={link(shiftMonth(month, -1))} aria-label={copy.prevMonth}>‹</Link>
        <b>{monthLabel(month, language)}</b>
        <Link href={link(shiftMonth(month, 1))} aria-label={copy.nextMonth}>›</Link>
      </div>
      <ol className="month-grid">
        {Array.from({ length: lead }, (_, i) => <li key={`pad-${i}`} className="pad" aria-hidden="true" />)}
        {Array.from({ length: days }, (_, i) => {
          const day = `${month}-${String(i + 1).padStart(2, "0")}`;
          const items = byDay.get(day) ?? [];
          return (
            <li key={day} className={`${day === today ? "today" : ""} ${items.length ? "busy" : ""}`}>
              <span>{numberFor(language, i + 1)}</span>
              {items.slice(0, 2).map((h) => (
                <Link key={h.hearing_id} href={matterHref(h.case_id)} title={`${h.title} · ${hearingWhen(h.scheduled_at, language)}`}>
                  {h.reference_no}
                </Link>
              ))}
              {items.length > 2 ? <small>+{numberFor(language, items.length - 2)}</small> : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function HearingsPanel({ hearings, month, today, language, query }: {
  hearings: UpcomingHearing[]; month: string; today: string; language: Language; query: string;
}) {
  const copy = prioritiesCopy[language];
  const labels: Record<Bucket, string> = { today: copy.today, tomorrow: copy.tomorrow, this_week: copy.thisWeek };
  const inMonth = hearings.filter((h) => dhakaDay(h.scheduled_at).startsWith(month));
  return (
    <section className="panel" aria-labelledby="hearings-heading">
      <div className="panel-head">
        <div>
          <h2 id="hearings-heading">{copy.hearings}</h2>
          <p>{copy.hearingsSub}</p>
        </div>
      </div>
      {BUCKETS.map((bucket) => {
        const items = hearings.filter((h) => h.bucket === bucket);
        return (
          <div className="hearing-bucket" key={bucket}>
            <h3>
              {labels[bucket]} <span className="count-chip">{numberFor(language, items.length)}</span>
            </h3>
            {items.length ? (
              <div className="hearing-list">
                {items.map((h) => <HearingLink key={h.hearing_id} hearing={h} language={language} />)}
              </div>
            ) : (
              <p className="priority-empty">{copy.noHearings}</p>
            )}
          </div>
        );
      })}
      <h3 className="hearing-bucket-title">{copy.month}</h3>
      <MonthGrid month={month} hearings={inMonth} today={today} language={language} query={query} />
    </section>
  );
}
