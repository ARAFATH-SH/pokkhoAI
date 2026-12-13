import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LawyerShell } from "@/components/lawyer/LawyerShell";
import { LawyerSettingsContent } from "@/components/lawyer/LawyerSettingsContent";
import { getLawyerProfile, listMatters } from "@/lib/api/lawyer";
import { getLanguage } from "@/lib/language";
import { getSession } from "@/lib/session";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return {
    title:
      language === "bn" ? "আমার প্রোফাইল | PokkhoAI" : "My Profile | PokkhoAI",
  };
}

export default async function ProfilePage({
  searchParams,
}: {
  searchParams: Promise<{ edit?: string; profile?: string; photo?: string }>;
}) {
  const session = await getSession();

  if (!session) redirect("/lawyer/login");
  if (session.role !== "lawyer") redirect("/client/dashboard");

  const language = await getLanguage();
  const params = await searchParams;
  const [profile, matters] = await Promise.all([
    getLawyerProfile(),
    listMatters(),
  ]);
  return (
    <LawyerShell
      language={language}
      profile={profile}
      matterCount={matters.length}
    >
      <LawyerSettingsContent language={language} variant="profile" searchParams={params} />
    </LawyerShell>
  );
}
