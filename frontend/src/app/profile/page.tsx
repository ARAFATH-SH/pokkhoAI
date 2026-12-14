import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LawyerShell } from "@/components/lawyer/LawyerShell";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { AvailabilityTab } from "@/components/profile/AvailabilityTab";
import { BasicTab } from "@/components/profile/BasicTab";
import { CompletenessMeter } from "@/components/profile/CompletenessMeter";
import { ExpertiseTab } from "@/components/profile/ExpertiseTab";
import { ProfessionalTab } from "@/components/profile/ProfessionalTab";
import { ProfileTabs } from "@/components/profile/ProfileTabs";
import { SaveResult } from "@/components/profile/SaveResult";
import { VerificationTab } from "@/components/profile/VerificationTab";
import { VisibilityTab } from "@/components/profile/VisibilityTab";
import { getLawyerProfile, listMatters } from "@/lib/api/lawyer";
import { listNotifications } from "@/lib/api/priorities";
import { getOwnProfile, getVerificationOverview, type OwnProfile } from "@/lib/api/profileV2";
import { tabFrom, type ProfileTab } from "@/lib/profile/options";
import { dictionaries, titleFor, type Language } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";
import { getSession } from "@/lib/session";
import "./profile.css";

export async function generateMetadata(): Promise<Metadata> {
  return { title: titleFor(await getLanguage(), "lawyerProfile") };
}

type Params = { tab?: string; result?: string; phrases?: string; photo?: string; verify?: string; item?: string };

async function TabBody({ tab, profile, language, params }: {
  tab: ProfileTab; profile: OwnProfile; language: Language; params: Params;
}) {
  if (tab === "professional") return <ProfessionalTab profile={profile} language={language} />;
  if (tab === "expertise") return <ExpertiseTab profile={profile} language={language} />;
  if (tab === "availability") return <AvailabilityTab profile={profile} language={language} />;
  if (tab === "visibility") return <VisibilityTab profile={profile} language={language} />;
  if (tab === "verification") {
    const overview = await getVerificationOverview();
    return <VerificationTab overview={overview} language={language} result={params} now={new Date()} />;
  }
  return <BasicTab profile={profile} language={language} photoResult={params.photo} />;
}

/** The lawyer's own profile, split into tabs; each tab saves only its changed fields. */
export default async function ProfilePage({ searchParams }: { searchParams: Promise<Params> }) {
  const session = await getSession();
  if (!session) redirect("/lawyer/login");
  if (session.role !== "lawyer") redirect(session.role === "admin" ? "/admin/verifications" : "/client/dashboard");

  const language = await getLanguage();
  const copy = dictionaries[language].profileV2;
  const params = await searchParams;
  const tab = tabFrom(params.tab);
  const [shellProfile, matters, profile, notifications] = await Promise.all([
    getLawyerProfile(),
    listMatters(),
    getOwnProfile(),
    listNotifications(),
  ]);

  return (
    <LawyerShell
      language={language}
      profile={shellProfile}
      matterCount={matters.length}
      notifications={notifications}
    >
      <PageHeading eyebrow={copy.eyebrow} title={copy.title} subtitle={copy.subtitle} />
      {profile ? (
        <div className="profile-v2">
          <CompletenessMeter percent={profile.completeness.percent} missing={profile.completeness.missing} language={language} />
          <ProfileTabs active={tab} copy={copy} />
          <SaveResult result={params.result} phrases={params.phrases} copy={copy} />
          <TabBody tab={tab} profile={profile} language={language} params={params} />
        </div>
      ) : (
        <p className="mock-note">{copy.notConfigured}</p>
      )}
    </LawyerShell>
  );
}
