import type { SectionProps } from "@/components/client/lawyer/types";
import { formatDay, formatTime, slotsByDay, upcomingUnavailable } from "@/lib/profile/availability";
import { safeLink } from "@/lib/profile/clientSections";
import { dictionaries } from "@/lib/i18n";

/** Consultation hours (Asia/Dhaka, localized day names), upcoming unavailable dates and the chamber block. */
export function ClientLawyerAvailability({ profile, shown, language, today }: SectionProps & { today: string }) {
  const copy = dictionaries[language].profileV2;
  const view = dictionaries[language].clientLawyer;
  const availability = profile.availability;
  const days = slotsByDay(availability?.slots ?? []);
  const away = upcomingUnavailable(availability?.unavailable ?? [], today);
  const map = safeLink(profile.chamber_map_url);

  return (
    <>
      {shown.has("availability") && availability ? (
        <section className="panel lawyer-section">
          <h2>{copy.availabilityTitle}</h2>
          <p className="field-hint">{view.timezoneNote}</p>
          {days.length ? (
            <dl className="profile-list">
              {days.map((group) => (
                <div key={group.day}>
                  <dt>{copy.options.day[group.day]}</dt>
                  <dd>
                    {group.slots
                      .map((slot) => `${formatTime(slot.start, language)} – ${formatTime(slot.end, language)}`)
                      .join(", ")}
                  </dd>
                </div>
              ))}
            </dl>
          ) : null}
          {availability.notes ? <p className="lawyer-note">{availability.notes}</p> : null}
          {away.length ? (
            <>
              <h3 className="profile-subhead">{view.unavailableTitle}</h3>
              <ul className="entry-list">
                {away.map((period) => (
                  <li key={`${period.from}-${period.to}`}>
                    <b>{formatDay(period.from, language)} – {formatDay(period.to, language)}</b>
                    {period.note ? <p>{period.note}</p> : null}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
      ) : null}
      {shown.has("chamber") ? (
        <section className="panel lawyer-section">
          <h2>{copy.chamberTitle}</h2>
          {profile.office_address ? <p className="whitespace-pre-line">{profile.office_address}</p> : null}
          <dl className="profile-list">
            {profile.chamber_district ? (
              <div><dt>{copy.chamberDistrict}</dt><dd>{profile.chamber_district}</dd></div>
            ) : null}
            {profile.chamber_phone ? (
              <div>
                <dt>{copy.chamberPhone}</dt>
                <dd><a href={`tel:${profile.chamber_phone.replace(/[^0-9+]/g, "")}`}>{profile.chamber_phone}</a></dd>
              </div>
            ) : null}
          </dl>
          {map ? (
            <a className="outline-button small lawyer-map" href={map} target="_blank" rel="noopener noreferrer nofollow">
              {view.mapLink}
            </a>
          ) : null}
        </section>
      ) : null}
    </>
  );
}
