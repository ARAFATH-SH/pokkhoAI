import { saveProfileSectionAction } from "@/app/profile/actions";
import { CheckGroup, TextArea, TextInput } from "@/components/profile/fields";
import { ProfileSectionForm } from "@/components/profile/ProfileSectionForm";
import { RepeatableEntries } from "@/components/profile/RepeatableEntries";
import { entryCopy } from "@/components/profile/entryCopy";
import type { OwnProfile } from "@/lib/api/profileV2";
import { toRows } from "@/lib/profile/entrySpecs";
import { PRACTICE_AREA_KEYS } from "@/lib/profile/formPatch";
import { COURT_PRACTICES } from "@/lib/profile/options";
import { dictionaries, format, numberFor, type Language } from "@/lib/i18n";

/** Bar enrollment, experience, practice areas, court practice, education, work history and memberships. */
export function ProfessionalTab({ profile, language }: { profile: OwnProfile; language: Language }) {
  const copy = dictionaries[language].profileV2;
  const legacy = dictionaries[language].lawyerProfile;
  const entries = entryCopy(copy);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <section className="panel">
      <ProfileSectionForm action={saveProfileSectionAction} section="professional" saveLabel={copy.save} warning={copy.conductWarning}>
        <h3 className="profile-subhead first">{copy.enrollmentTitle}</h3>
        <div className="edit-case-grid">
          <TextInput name="bar_association" label={copy.barAssociation} value={profile.bar_association} max={200} />
          <TextInput name="bar_enrollment_no" label={copy.barEnrollmentNo} value={profile.bar_enrollment_no} max={50} />
          <DateInput name="enrollment_date" label={copy.enrollmentDate} value={profile.enrollment_date} max={today} />
          <DateInput name="hcd_enrollment_date" label={copy.hcdDate} value={profile.hcd_enrollment_date} max={today} />
          <DateInput name="ad_enrollment_date" label={copy.adDate} value={profile.ad_enrollment_date} max={today} />
          {profile.enrollment_date ? null : (
            <TextInput
              name="years_experience"
              label={copy.yearsManual}
              value={profile.years_experience}
              type="number"
              hint={copy.yearsManualHint}
              extra={{ min: 0, max: 80, inputMode: "numeric" }}
            />
          )}
        </div>
        {profile.experience_years !== null && profile.experience_source ? (
          <p className="field-hint">
            {format(copy.experienceComputed, {
              years: numberFor(language, profile.experience_years),
              source: profile.experience_source === "enrollment" ? copy.sourceEnrollment : copy.sourceManual,
            })}
          </p>
        ) : null}

        <h3 className="profile-subhead">{copy.practiceTitle}</h3>
        <CheckGroup
          legend={copy.practiceAreas}
          name="practice_areas"
          options={PRACTICE_AREA_KEYS}
          labels={legacy.practiceAreaOptions}
          checked={profile.practice_areas}
        />
        <CheckGroup
          legend={copy.courtPractice}
          name="court_practice"
          options={COURT_PRACTICES}
          labels={copy.courtPracticeOptions}
          checked={profile.court_practice}
        />
        <div className="edit-case-grid profile-gap">
          <TextInput name="practice_areas_other" label={copy.practiceAreasOther} value={profile.practice_areas_other} max={200} />
          <TextInput name="court_practice_other" label={copy.courtPracticeOther} value={profile.court_practice_other} max={200} />
          <TextArea name="courts" label={copy.otherCourts} value={profile.courts.join("\n")} max={1600} rows={3} hint={copy.otherCourtsHint} />
        </div>

        <RepeatableEntries
          name="education"
          legend={copy.educationTitle}
          initial={toRows(profile.education)}
          labels={copy.entryFields.education}
          optionLabels={{ degree: copy.options.degree }}
          copy={entries}
        />
        <RepeatableEntries
          name="experience"
          legend={copy.experienceTitle}
          initial={toRows(profile.experience)}
          labels={copy.entryFields.experience}
          optionLabels={{}}
          copy={entries}
        />
        <RepeatableEntries
          name="memberships"
          legend={copy.membershipsTitle}
          initial={toRows(profile.memberships)}
          labels={copy.entryFields.memberships}
          optionLabels={{}}
          copy={entries}
        />
      </ProfileSectionForm>
    </section>
  );
}

function DateInput({ name, label, value, max }: { name: string; label: string; value: string | null; max: string }) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      <input name={name} type="date" min="1940-01-01" max={max} defaultValue={value ?? ""} />
    </label>
  );
}
