import type { ReactNode } from "react";
import type { SectionProps } from "@/components/client/lawyer/types";
import { bioFor, safeLink } from "@/lib/profile/clientSections";
import { dictionaries, numberFor, type Language } from "@/lib/i18n";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel lawyer-section">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function Chips({ items }: { items: string[] }) {
  return <ul className="chip-list">{items.map((item) => <li key={item}>{item}</li>)}</ul>;
}

const year = (value: number | null | undefined, language: Language) =>
  value === null || value === undefined ? null : numberFor(language, value);

/** Bio, practice, expertise, education, work history, memberships, notable cases and achievements. */
export function ClientLawyerSections({ profile, shown, language }: SectionProps) {
  const copy = dictionaries[language].profileV2;
  const view = dictionaries[language].clientLawyer;
  const legacy = dictionaries[language].lawyerProfile;
  const bio = shown.has("bio") ? bioFor(profile, language) : null;
  const practice = (profile.practice_areas ?? []).filter((area) => area !== "other").map((area) => legacy.practiceAreaOptions[area]);
  const courts = (profile.court_practice ?? []).filter((court) => court !== "other").map((court) => copy.courtPracticeOptions[court]);

  return (
    <>
      {bio ? (
        <Section title={view.about}>
          <p className="whitespace-pre-line" lang={bio.language}>{bio.text}</p>
          {bio.language !== language ? (
            <small className="field-hint">{bio.language === "en" ? view.writtenInEnglish : view.writtenInBangla}</small>
          ) : null}
        </Section>
      ) : null}
      {shown.has("practice_areas") ? (
        <Section title={copy.practiceAreas}>
          <Chips items={[...practice, ...(profile.practice_areas_other ? [profile.practice_areas_other] : [])]} />
        </Section>
      ) : null}
      {shown.has("court_practice") ? (
        <Section title={copy.courtPractice}>
          <Chips items={[...courts, ...(profile.court_practice_other ? [profile.court_practice_other] : []), ...(profile.courts ?? [])]} />
        </Section>
      ) : null}
      {shown.has("expertise") ? (
        <Section title={copy.expertiseTitle}>
          <ul className="entry-list">
            {(profile.expertise ?? []).map((entry, index) => (
              <li key={`${index}-${entry.tag}`}><b>{entry.tag}</b>{entry.description ? <p>{entry.description}</p> : null}</li>
            ))}
          </ul>
        </Section>
      ) : null}
      {shown.has("specializations") ? (
        <Section title={copy.specializations}>
          <p className="whitespace-pre-line">{profile.specializations_summary}</p>
        </Section>
      ) : null}
      {shown.has("education") ? (
        <Section title={copy.educationTitle}>
          <ul className="entry-list">
            {(profile.education ?? []).map((entry, index) => (
              <li key={index}>
                <b>{entry.degree === "other" ? entry.degree_other : copy.options.degree[entry.degree]}</b>
                <p>{[entry.university, year(entry.year, language)].filter(Boolean).join(" · ")}</p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      {shown.has("experience") ? (
        <Section title={view.workHistory}>
          <ul className="entry-list">
            {(profile.experience ?? []).map((entry, index) => (
              <li key={index}>
                <b>{entry.role}</b>
                <p>{entry.organization} · {year(entry.from_year, language)}–{year(entry.to_year, language) ?? view.present}</p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      {shown.has("memberships") ? (
        <Section title={copy.membershipsTitle}>
          <ul className="entry-list">
            {(profile.memberships ?? []).map((entry, index) => (
              <li key={index}><b>{entry.name}</b>{entry.member_since ? <p>{year(entry.member_since, language)}</p> : null}</li>
            ))}
          </ul>
        </Section>
      ) : null}
      {shown.has("notable_cases") ? (
        <Section title={copy.notableCasesTitle}>
          <ul className="entry-list">
            {(profile.notable_cases ?? []).map((entry, index) => (
              <li key={index}>
                <span className="mini-tag">{entry.kind === "reported" ? view.reportedCase : view.anonymizedCase}</span>
                <b>{entry.title}</b>
                <p>{[entry.court, year(entry.year, language), entry.role].filter(Boolean).join(" · ")}</p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      {shown.has("achievements") ? (
        <Section title={copy.achievementsTitle}>
          <ul className="entry-list">
            {(profile.achievements ?? []).map((entry, index) => {
              const link = safeLink(entry.link);
              return (
                <li key={index}>
                  <span className="mini-tag">{copy.options.type[entry.type]}</span>
                  <b>{link ? <a href={link} target="_blank" rel="noopener noreferrer nofollow">{entry.title}</a> : entry.title}</b>
                  <p>{[entry.venue, year(entry.year, language)].filter(Boolean).join(" · ")}</p>
                </li>
              );
            })}
          </ul>
        </Section>
      ) : null}
    </>
  );
}
