import Link from "next/link";
import { signOut, signOutAll } from "@/app/actions";
import { Icon } from "@/components/Icon";
import { LanguageToggle } from "@/components/LanguageToggle";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { ProfileDetails } from "@/components/lawyer/ProfileDetails";
import { getLawyerProfile, getLawyerProfileDetail } from "@/lib/api/lawyer";
import { usedDemoData } from "@/lib/api/backendClient";
import { dictionaries, pick, type Language } from "@/lib/i18n";

/** Settings: language, a read-only profile summary (edited on /profile), AI usage and sign-out. */
export async function LawyerSettingsContent({ language }: { language: Language }) {
  const copy = dictionaries[language];
  const settings = copy.settings;
  const [profile, detail] = await Promise.all([getLawyerProfile(), getLawyerProfileDetail()]);
  const bio = detail ? (language === "bn" ? detail.bioBn || detail.bioEn : detail.bioEn || detail.bioBn) : null;

  return (
    <>
      <PageHeading eyebrow={settings.eyebrow} title={settings.title} subtitle={settings.subtitle} />
      {usedDemoData() ? <p className="mock-note">{copy.common.mockData}</p> : null}

      <div className="settings-grid">
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>{settings.languageTitle}</h2>
              <p>{settings.languageBody}</p>
            </div>
          </div>
          <div className="settings-language">
            <LanguageToggle language={language} compact />
          </div>
        </section>

        <section className="panel" id="profile">
          <div className="panel-head">
            <div>
              <h2>{settings.profileTitle}</h2>
              <p>{settings.profileBody}</p>
            </div>
            <Link className="outline-button small" href="/profile">
              {copy.profileV2.openProfile}
            </Link>
          </div>
          <dl className="profile-list">
            <div><dt>{settings.name}</dt><dd>{pick(profile.name, language)}</dd></div>
            <div><dt>{settings.role}</dt><dd>{settings.roleValue}</dd></div>
            <div><dt>{settings.firm}</dt><dd>{pick(profile.firm, language)}</dd></div>
            <div><dt>{settings.email}</dt><dd>{profile.email}</dd></div>
            {detail?.phone ? <div><dt>{settings.phone}</dt><dd>{detail.phone}</dd></div> : null}
            {detail ? (
              <ProfileDetails details={{ ...detail, bio }} copy={copy.lawyerProfile} language={language} />
            ) : null}
          </dl>
        </section>

        <section className="panel settings-signout">
          <div className="panel-head">
            <div><h2>{settings.usageTitle}</h2><p>{settings.usageBody}</p></div>
            <Link className="outline-button" href="/lawyer/settings/usage">{settings.usageLink}</Link>
          </div>
        </section>
        <section className="panel settings-signout">
          <div className="panel-head">
            <div><h2>{settings.signOutTitle}</h2><p>{settings.signOutBody}</p></div>
            <form action={signOut}><button className="outline-button" type="submit"><Icon name="logout" size={17} />{settings.signOut}</button></form>
          </div>
        </section>
        <section className="panel settings-signout">
          <div className="panel-head">
            <div><h2>{settings.signOutAll}</h2><p>{settings.signOutAllBody}</p></div>
            <form action={signOutAll}><button className="outline-button" type="submit"><Icon name="logout" size={17} />{settings.signOutAll}</button></form>
          </div>
        </section>
      </div>
    </>
  );
}
