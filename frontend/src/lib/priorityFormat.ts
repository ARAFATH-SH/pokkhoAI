import { DHAKA_TIME_ZONE } from "@/lib/dhakaDate";
import { format, numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";

const locale = (language: Language) => (language === "bn" ? "bn-BD" : "en-GB");

/** "Tue 15 Dec, 10:00" in Dhaka time. */
export function hearingWhen(iso: string, language: Language): string {
  return new Intl.DateTimeFormat(locale(language), {
    timeZone: DHAKA_TIME_ZONE,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

/** A calendar date (YYYY-MM-DD) as "15 Dec 2026"; parsed as a plain date, no time zone shift. */
export function dayLabel(day: string, language: Language): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Intl.DateTimeFormat(locale(language), {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(Date.UTC(year, month - 1, date)));
}

export function monthLabel(month: string, language: Language): string {
  const [year, number] = month.split("-").map(Number);
  return new Intl.DateTimeFormat(locale(language), { timeZone: "UTC", month: "long", year: "numeric" }).format(
    new Date(Date.UTC(year, number - 1, 1)),
  );
}

export function shiftMonth(month: string, by: number): string {
  const [year, number] = month.split("-").map(Number);
  const next = new Date(Date.UTC(year, number - 1 + by, 1));
  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}`;
}

/** The Dhaka calendar day (YYYY-MM-DD) of an instant. */
export function dhakaDay(iso: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: DHAKA_TIME_ZONE }).format(new Date(iso));
}

export function daysRemainingLabel(days: number, language: Language): string {
  const copy = prioritiesCopy[language];
  if (days === 0) return copy.dueToday;
  if (days < 0) return format(copy.overdueBy, { days: numberFor(language, -days) });
  return format(copy.daysLeft, { days: numberFor(language, days) });
}

export function matterHref(caseId: string, tab = "hearings"): string {
  return `/lawyer/matters/${encodeURIComponent(caseId)}?tab=${encodeURIComponent(tab)}`;
}
