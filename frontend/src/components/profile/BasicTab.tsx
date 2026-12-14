import { saveProfileSectionAction } from "@/app/profile/actions";
import { PhotoPanel } from "@/components/lawyer/PhotoPanel";
import { CheckGroup, SelectInput, TextArea, TextInput } from "@/components/profile/fields";
import { ProfileSectionForm } from "@/components/profile/ProfileSectionForm";
import type { OwnProfile } from "@/lib/api/profileV2";
import { SPOKEN_LANGUAGE_KEYS } from "@/lib/profile/formPatch";
import { DESIGNATIONS } from "@/lib/profile/options";
import { dictionaries, type Language } from "@/lib/i18n";

/** Photo, account, designation, chamber, location, languages, bios and public contact. */
export function BasicTab({ profile, language, photoResult }: { profile: OwnProfile; language: Language; photoResult?: string }) {
  const copy = dictionaries[language].profileV2;
  const legacy = dictionaries[language].lawyerProfile;
  return (
    <>
      <PhotoPanel name={profile.full_name} photoId={profile.photo_id} result={photoResult} copy={legacy} />
      <section className="panel">
        <ProfileSectionForm action={saveProfileSectionAction} section="basic" saveLabel={copy.save} warning={copy.conductWarning}>
          <div className="edit-case-grid">
            <TextInput name="full_name" label={copy.fullName} value={profile.full_name} max={200} required extra={{ autoComplete: "name" }} />
            <TextInput name="login_email" label={copy.loginEmail} value={profile.email} disabled />
            <TextInput name="phone" label={copy.accountPhone} value={profile.phone} max={30} type="tel" extra={{ autoComplete: "tel" }} />
            <SelectInput
              name="preferred_language"
              label={copy.preferredLanguage}
              value={profile.preferred_language}
              options={["en", "bn"] as const}
              labels={{ en: copy.languageEn, bn: copy.languageBn }}
            />
            <TextInput
              name="organization_name"
              label={copy.organization}
              value={profile.organization_name}
              max={200}
              required={profile.can_edit_organization}
              disabled={!profile.can_edit_organization}
              hint={profile.can_edit_organization ? undefined : copy.organizationOwnerOnly}
            />
            <TextInput name="chamber_name" label={copy.chamberName} value={profile.chamber_name} max={200} />
            <SelectInput
              name="designation"
              label={copy.designation}
              value={profile.designation}
              options={DESIGNATIONS}
              labels={copy.designationOptions}
              emptyLabel={copy.notSet}
            />
            <TextInput name="designation_other" label={copy.designationOther} value={profile.designation_other} max={100} />
            <TextInput name="location_district" label={copy.locationDistrict} value={profile.location_district} max={100} />
            <TextInput name="location_city" label={copy.locationCity} value={profile.location_city} max={100} />
            <TextInput
              name="public_phone"
              label={copy.publicPhone}
              value={profile.public_phone}
              max={20}
              type="tel"
              hint={copy.publicPhoneHint}
              extra={{ placeholder: "+8801712345678", autoComplete: "tel" }}
            />
            <TextInput
              name="public_email"
              label={copy.publicEmail}
              value={profile.public_email}
              max={254}
              type="email"
              hint={copy.publicEmailHint}
              extra={{ autoComplete: "email" }}
            />
            <TextArea name="bio_bn" label={copy.bioBn} value={profile.bio_bn} max={1000} hint={copy.bioHint} lang="bn" />
            <TextArea name="bio_en" label={copy.bioEn} value={profile.bio_en} max={1000} hint={copy.bioHint} lang="en" />
          </div>
          <CheckGroup
            legend={copy.languages}
            name="languages"
            options={SPOKEN_LANGUAGE_KEYS}
            labels={legacy.languageOptions}
            checked={profile.languages}
          />
          <div className="edit-case-grid profile-gap">
            <TextInput name="languages_other" label={copy.languagesOther} value={profile.languages_other} max={100} />
          </div>
        </ProfileSectionForm>
      </section>
    </>
  );
}
