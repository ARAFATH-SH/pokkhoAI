import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { LawyerShell } from "@/components/lawyer/LawyerShell";
import { getLawyerProfile, listMatters } from "@/lib/api/lawyer";
import { listNotifications } from "@/lib/api/priorities";
import { getLanguage } from "@/lib/language";
import { dashboardFor } from "@/lib/routeAccess";
import { getSession } from "@/lib/session";

export default async function LawyerLayout({ children }: { children: ReactNode }) {
  const session = await getSession();

  if (!session) redirect("/lawyer/login");
  if (session.role !== "lawyer") redirect(dashboardFor(session.role));

  const language = await getLanguage();
  const [profile, matters, notifications] = await Promise.all([
    getLawyerProfile(),
    listMatters(),
    listNotifications(),
  ]);

  return (
    <LawyerShell
      language={language}
      profile={profile}
      matterCount={matters.length}
      notifications={notifications}
    >
      {children}
    </LawyerShell>
  );
}
