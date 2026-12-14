import Link from "next/link";
import { signOut, signOutAll } from "@/app/actions";
import { Icon } from "@/components/Icon";
import { LanguageToggle } from "@/components/LanguageToggle";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { PhotoPanel } from "@/components/lawyer/PhotoPanel";
import { ProfileDetails } from "@/components/lawyer/ProfileDetails";
import { ProfileForm } from "@/components/lawyer/ProfileForm";
import { getLawyerProfile, getLawyerProfileDetail } from "@/lib/api/lawyer";
import { usedDemoData } from "@/lib/api/backendClient";
import { dictionaries, pick, type Language } from "@/lib/i18n";

export async function LawyerSettingsContent({
  language,
  variant,
  searchParams,
}: {
  language: Language;
  variant: "settings" | "profile";
  searchParams: { edit?: string; profile?: string; photo?: string };
}) {
  const { edit, profile: profileResult, photo: photoResult } = searchParams;
  const copy = dictionaries[language];
  const settings = copy.settings;
  const profileCopy = copy.lawyerProfile;
  const [profile, detail] = await Promise.all([getLawyerProfile(), getLawyerProfileDetail()]);
  const editing = edit === "1" && detail !== null;

  return (
    <>
      <PageHeading
        eyebrow={variant === "profile" ? (language === "bn" ? "প্রোফাইল" : "Profile") : settings.eyebrow}
        title={variant === "profile" ? (language === "bn" ? "আমার প্রোফাইল" : "My Profile") : settings.title}
        subtitle={variant === "profile"
          ? (language === "bn" ? "আপনার আইনজীবী অ্যাকাউন্টের তথ্য।" : "Your lawyer account details.")
          : settings.subtitle}
      />
      {usedDemoData() ? <p className="mock-note">{copy.common.mockData}</p> : null}

      <div className="settings-grid">
        {variant === "settings" ? (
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
        ) : null}

        {detail ? (
          <PhotoPanel
            name={detail.fullName}
            photoId={detail.photoId}
            result={photoResult}
            copy={profileCopy}
            fromProfile={variant === "profile"}
          />
        ) : null}

        <section className="panel" id="profile">
          <div className="panel-head">
            <div>
              <h2>{settings.profileTitle}</h2>
              <p>{settings.profileBody}</p>
            </div>
            {detail && !editing ? (
              <Link
                className="outline-button small"
                href={variant === "profile" ? "/profile?edit=1#profile" : "/lawyer/settings?edit=1#profile"}
              >
                {settings.editProfile}
              </Link>
            ) : null}
          </div>
          {profileResult === "saved" ? <p className="success-note" role="status">{settings.profileSaved}</p> : null}
          {editing && detail ? (
            <ProfileForm
              detail={detail}
              copy={settings}
              profileCopy={profileCopy}
              error={profileResult !== undefined && profileResult !== "saved"}
              fromProfile={variant === "profile"}
            />
          ) : (
            <dl className="profile-list">
              <div><dt>{settings.name}</dt><dd>{pick(profile.name, language)}</dd></div>
              <div><dt>{settings.role}</dt><dd>{settings.roleValue}</dd></div>
              <div><dt>{settings.firm}</dt><dd>{pick(profile.firm, language)}</dd></div>
              <div><dt>{settings.email}</dt><dd>{profile.email}</dd></div>
              {detail?.phone ? <div><dt>{settings.phone}</dt><dd>{detail.phone}</dd></div> : null}
              <div><dt>{settings.location}</dt><dd>{pick(profile.location, language)}</dd></div>
              {detail ? <ProfileDetails details={detail} copy={profileCopy} language={language} /> : null}
            </dl>
          )}
        </section>

        {variant === "settings" ? (
          <section className="panel settings-signout">
            <div className="panel-head">
              <div><h2>{settings.usageTitle}</h2><p>{settings.usageBody}</p></div>
              <Link className="outline-button" href="/lawyer/settings/usage">{settings.usageLink}</Link>
            </div>
          </section>
        ) : null}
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
