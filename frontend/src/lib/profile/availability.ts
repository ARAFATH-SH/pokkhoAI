/**
 * Availability display helpers. Times are "HH:MM" in Asia/Dhaka (the backend
 * stores only that zone). Pure, so `node --test` can load it.
 */

import { WEEK_DAYS, type WeekDay } from "./options.ts";

export type SlotView = { day: WeekDay; start: string; end: string };
export type UnavailableView = { from: string; to: string; note?: string | null };

const BANGLA_DIGITS = ["০", "১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯"];

function digits(text: string, language: "en" | "bn"): string {
  return language === "bn" ? text.replace(/\d/g, (digit) => BANGLA_DIGITS[Number(digit)]) : text;
}

/** "14:30" -> "2:30 PM" (en) or "২:৩০ অপরাহ্ণ" (bn). */
export function formatTime(value: string, language: "en" | "bn"): string {
  const match = /^(\d{2}):(\d{2})$/.exec(value);
  if (!match) return value;
  const hour = Number(match[1]);
  const suffix = hour < 12 ? (language === "bn" ? "পূর্বাহ্ণ" : "AM") : language === "bn" ? "অপরাহ্ণ" : "PM";
  const twelve = hour % 12 === 0 ? 12 : hour % 12;
  return `${digits(`${twelve}:${match[2]}`, language)} ${suffix}`;
}

/** Slots grouped by day in week order (Saturday first), each day's slots sorted by start time. */
export function slotsByDay(slots: readonly SlotView[]): { day: WeekDay; slots: SlotView[] }[] {
  return WEEK_DAYS.map((day) => ({
    day,
    slots: slots.filter((slot) => slot.day === day).toSorted((a, b) => a.start.localeCompare(b.start)),
  })).filter((group) => group.slots.length > 0);
}

/** Today's date ("YYYY-MM-DD") in Asia/Dhaka. */
export function dhakaToday(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dhaka", year: "numeric", month: "2-digit", day: "2-digit" })
    .format(now);
}

/** Unavailable periods that have not ended yet (today or later, in Dhaka), soonest first. */
export function upcomingUnavailable(periods: readonly UnavailableView[], today: string): UnavailableView[] {
  return periods.filter((period) => period.to >= today).toSorted((a, b) => a.from.localeCompare(b.from));
}

/** "2026-12-24" -> "24 Dec 2026" / "২৪ ডিসে, ২০২৬" (a date-only value, shown as written). */
export function formatDay(value: string, language: "en" | "bn"): string {
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(language === "bn" ? "bn-BD" : "en-GB", {
    timeZone: "UTC", day: "numeric", month: "short", year: "numeric",
  }).format(date);
}

/** A timestamp shown as a date in Asia/Dhaka. */
export function formatInstant(value: string | null | undefined, language: "en" | "bn"): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(language === "bn" ? "bn-BD" : "en-GB", {
    timeZone: "Asia/Dhaka", day: "numeric", month: "short", year: "numeric",
  }).format(date);
}
