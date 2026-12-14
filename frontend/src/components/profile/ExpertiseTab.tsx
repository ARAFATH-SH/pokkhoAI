import { saveProfileSectionAction } from "@/app/profile/actions";
import { TextArea } from "@/components/profile/fields";
import { ProfileSectionForm } from "@/components/profile/ProfileSectionForm";
import { RepeatableEntries } from "@/components/profile/RepeatableEntries";
import { entryCopy } from "@/components/profile/entryCopy";
import type { OwnProfile } from "@/lib/api/profileV2";
import { toRows } from "@/lib/profile/entrySpecs";
import { dictionaries, type Language } from "@/lib/i18n";

/** Expertise tags, specializations, notable cases (public or anonymized only) and achievements. */
export function ExpertiseTab({ profile, language }: { profile: OwnProfile; language: Language }) {
  const copy = dictionaries[language].profileV2;
  const entries = entryCopy(copy);
  return (
    <section className="panel">
      <ProfileSectionForm action={saveProfileSectionAction} section="expertise" saveLabel={copy.save} warning={copy.conductWarning}>
        <RepeatableEntries
          name="expertise"
          legend={copy.expertiseTitle}
          hint={copy.expertiseHint}
          initial={toRows(profile.expertise)}
          labels={copy.entryFields.expertise}
          optionLabels={{}}
          copy={entries}
        />
        <div className="edit-case-grid profile-gap">
          <TextArea
            name="specializations_summary"
            label={copy.specializations}
            value={profile.specializations_summary}
            max={1000}
            hint={copy.specializationsHint}
          />
        </div>
        <p className="conduct-notice" role="note">{copy.notableCasesWarning}</p>
        <RepeatableEntries
          name="notable_cases"
          legend={copy.notableCasesTitle}
          initial={toRows(profile.notable_cases)}
          labels={copy.entryFields.notable_cases}
          optionLabels={{ kind: copy.options.kind }}
          copy={entries}
        />
        <RepeatableEntries
          name="achievements"
          legend={copy.achievementsTitle}
          initial={toRows(profile.achievements)}
          labels={copy.entryFields.achievements}
          optionLabels={{ type: copy.options.type }}
          copy={entries}
        />
      </ProfileSectionForm>
    </section>
  );
}
