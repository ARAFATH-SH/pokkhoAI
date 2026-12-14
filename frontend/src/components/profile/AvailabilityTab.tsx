import { saveProfileSectionAction } from "@/app/profile/actions";
import { TextArea, TextInput } from "@/components/profile/fields";
import { ProfileSectionForm } from "@/components/profile/ProfileSectionForm";
import { RepeatableEntries } from "@/components/profile/RepeatableEntries";
import { entryCopy } from "@/components/profile/entryCopy";
import type { OwnProfile } from "@/lib/api/profileV2";
import { toRows } from "@/lib/profile/entrySpecs";
import { dictionaries, type Language } from "@/lib/i18n";

/** Weekly consultation hours (Asia/Dhaka), unavailable dates and the chamber address block. */
export function AvailabilityTab({ profile, language }: { profile: OwnProfile; language: Language }) {
  const copy = dictionaries[language].profileV2;
  const entries = entryCopy(copy);
  const availability = profile.availability;
  return (
    <section className="panel">
      <ProfileSectionForm action={saveProfileSectionAction} section="availability" saveLabel={copy.save} warning={copy.conductWarning}>
        <h3 className="profile-subhead first">{copy.availabilityTitle}</h3>
        <p className="field-hint">{copy.availabilityHint}</p>
        <RepeatableEntries
          name="slots"
          legend={copy.slotsTitle}
          initial={toRows(availability.slots ?? [])}
          labels={copy.entryFields.slots}
          optionLabels={{ day: copy.options.day }}
          copy={entries}
        />
        <div className="edit-case-grid profile-gap">
          <TextInput name="availability_notes" label={copy.availabilityNotes} value={availability.notes} max={300} wide />
        </div>
        <RepeatableEntries
          name="unavailable"
          legend={copy.unavailableTitle}
          initial={toRows(availability.unavailable ?? [])}
          labels={copy.entryFields.unavailable}
          optionLabels={{}}
          copy={entries}
        />

        <h3 className="profile-subhead">{copy.chamberTitle}</h3>
        <div className="edit-case-grid">
          <TextArea name="office_address" label={copy.officeAddress} value={profile.office_address} max={300} rows={3} />
          <TextInput name="chamber_district" label={copy.chamberDistrict} value={profile.chamber_district} max={100} />
          <TextInput
            name="chamber_phone"
            label={copy.chamberPhone}
            value={profile.chamber_phone}
            max={20}
            type="tel"
            hint={copy.chamberPhoneHint}
          />
          <TextInput
            name="chamber_map_url"
            label={copy.chamberMapUrl}
            value={profile.chamber_map_url}
            max={500}
            type="url"
            wide
            hint={copy.chamberMapUrlHint}
            extra={{ placeholder: "https://" }}
          />
        </div>
      </ProfileSectionForm>
    </section>
  );
}
