"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { markAllNotificationsRead } from "@/app/lawyer/(lawyer)/today/actions";
import { Icon } from "@/components/Icon";
import type { NotificationList } from "@/lib/api/priorities";
import { format, numberFor, type Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";

type Item = NotificationList["items"][number];

function digestText(item: Item, language: Language): { title: string; body: string } {
  const copy = prioritiesCopy[language];
  if (item.kind !== "daily_digest") return { title: item.title, body: item.body ?? "" };
  const n = (key: string) => numberFor(language, Number(item.data[key] ?? 0));
  return {
    title: copy.digestTitle,
    body: format(copy.digestBody, {
      today: n("hearings_today"),
      tomorrow: n("hearings_tomorrow"),
      soon: n("deadlines_soon"),
      overdue: numberFor(language, Number(item.data.overdue_tasks ?? 0) + Number(item.data.overdue_deadlines ?? 0)),
    }),
  };
}

export function NotificationBell({ language, notifications }: { language: Language; notifications: NotificationList }) {
  const copy = prioritiesCopy[language];
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const unread = notifications.unread_count;

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const label = unread ? `${copy.notifications}, ${format(copy.unread, { count: numberFor(language, unread) })}`
    : copy.notifications;

  return (
    <div className="notification-bell" ref={ref}>
      <button type="button" className="icon-button" onClick={() => setOpen((v) => !v)} aria-haspopup="dialog"
        aria-expanded={open} aria-label={label}>
        <Icon name="bell" size={19} />
        {unread ? <span className="bell-count">{numberFor(language, unread > 99 ? 99 : unread)}</span> : null}
      </button>
      {open ? (
        <div className="bell-panel" role="dialog" aria-label={copy.notifications}>
          <div className="bell-head">
            <b>{copy.notifications}</b>
            {unread ? (
              <form action={markAllNotificationsRead}>
                <button type="submit" className="text-link">{copy.markAllRead}</button>
              </form>
            ) : null}
          </div>
          {notifications.items.length === 0 ? <p className="priority-empty">{copy.noNotifications}</p> : (
            <ul>
              {notifications.items.map((item) => {
                const text = digestText(item, language);
                return (
                  <li key={item.id} className={item.read_at ? "" : "unread"}>
                    <b>{text.title}</b>
                    <p>{text.body}</p>
                    <small>{new Intl.DateTimeFormat(language === "bn" ? "bn-BD" : "en-GB", {
                      timeZone: "Asia/Dhaka", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
                    }).format(new Date(item.created_at))}</small>
                  </li>
                );
              })}
            </ul>
          )}
          <Link className="outline-button" href="/lawyer/today" onClick={() => setOpen(false)}>{copy.openToday}</Link>
        </div>
      ) : null}
    </div>
  );
}
