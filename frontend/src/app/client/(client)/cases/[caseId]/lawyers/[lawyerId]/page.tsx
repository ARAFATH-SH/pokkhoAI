import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Avatar, caseLawyerPhotoUrl } from "@/components/Avatar";
import { ClientLawyerAvailability } from "@/components/client/lawyer/ClientLawyerAvailability";
import { ClientLawyerFacts, FACT_SECTIONS } from "@/components/client/lawyer/ClientLawyerFacts";
import { ClientLawyerSections } from "@/components/client/lawyer/ClientLawyerSections";
import { VerificationBadges } from "@/components/profile/VerificationBadges";
import { getCaseLawyerProfile } from "@/lib/api/clientLawyers";
import { dhakaToday } from "@/lib/profile/availability";
import { shownSections } from "@/lib/profile/clientSections";
import { shownBadges } from "@/lib/profile/verification";
import { dictionaries, titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";
import "@/app/profile/profile.css";

export async function generateMetadata(): Promise<Metadata> {
  return { title: titleFor(await getLanguage(), "clientLawyerProfile") };
}

/**
 * A lawyer on the client's own case (Rule 8). The backend returns 404 for any
 * other lawyer or case and null for every field the lawyer does not show.
 */
export default async function ClientLawyerProfilePage({
  params,
}: {
  params: Promise<{ caseId: string; lawyerId: string }>;
}) {
  const { caseId, lawyerId } = await params;
  const profile = await getCaseLawyerProfile(caseId, lawyerId);
  if (!profile) notFound();

  const language = await getLanguage();
  const copy = dictionaries[language];
  const view = copy.clientLawyer;
  const shown = new Set(shownSections(profile));
  const now = new Date();
  const badges = shownBadges(profile, now);
  const designation = profile.designation
    ? profile.designation === "other" ? profile.designation_other : copy.profileV2.designationOptions[profile.designation]
    : null;

  return (
    <div className="client-lawyer-page">
      <Link className="back-link" href={`/client/dashboard?case=${encodeURIComponent(caseId)}`}>
        ← {view.back}
      </Link>
      <section className="panel lawyer-hero">
        <Avatar name={profile.full_name} src={caseLawyerPhotoUrl(caseId, lawyerId, profile.photo_id, 512)} size={96} />
        <div>
          <span className="eyebrow">{profile.case_role === "lead_lawyer" ? view.leadLawyer : view.teamLawyer}</span>
          <h1>{profile.full_name}</h1>
          {designation ? <p>{designation}</p> : null}
          {shown.has("badges") ? (
            <VerificationBadges badges={badges.badges} verifiedLawyer={badges.verifiedLawyer} copy={copy.profileV2} />
          ) : null}
        </div>
      </section>
      <p className="field-hint">{view.onlyShared}</p>
      <div className="lawyer-profile-grid">
        {FACT_SECTIONS.some((section) => shown.has(section)) ? (
          <section className="panel lawyer-section">
            <h2>{view.detailsTitle}</h2>
            <ClientLawyerFacts profile={profile} shown={shown} language={language} />
          </section>
        ) : null}
        <ClientLawyerSections profile={profile} shown={shown} language={language} />
        <ClientLawyerAvailability profile={profile} shown={shown} language={language} today={dhakaToday(now)} />
      </div>
    </div>
  );
}
