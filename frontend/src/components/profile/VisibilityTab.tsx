import { saveProfileSectionAction } from "@/app/profile/actions";
import { ProfileSectionForm } from "@/components/profile/ProfileSectionForm";
import type { OwnProfile } from "@/lib/api/profileV2";
import { CLIENT_SECTIONS } from "@/lib/profile/options";
import { dictionaries, type Language } from "@/lib/i18n";

/** "Show to my clients" per section. The name is always shown; evidence is never shown. */
export function VisibilityTab({ profile, language }: { profile: OwnProfile; language: Language }) {
  const copy = dictionaries[language].profileV2;
  const shown = new Set<string>(profile.client_visible_fields);
  return (
    <section className="panel">
      <ProfileSectionForm action={saveProfileSectionAction} section="visibility" saveLabel={copy.save} warning={copy.conductWarning}>
        <h3 className="profile-subhead first">{copy.visibilityTitle}</h3>
        <p className="field-hint">{copy.visibilityHint}</p>
        <p className="conduct-notice" role="note">{copy.neverShown}</p>
        <ul className="visibility-list">
          {CLIENT_SECTIONS.map((section) => (
            <li key={section}>
              <span>{copy.sections[section]}</span>
              <label className="visibility-toggle">
                <input
                  type="checkbox"
                  name="client_visible_fields"
                  value={section}
                  defaultChecked={shown.has(section)}
                  aria-label={`${copy.sections[section]}: ${copy.showToClients}`}
                />
                {copy.showToClients}
              </label>
            </li>
          ))}
        </ul>
      </ProfileSectionForm>
    </section>
  );
}
