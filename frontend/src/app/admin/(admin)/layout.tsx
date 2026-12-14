import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { AdminShell } from "@/components/admin/AdminShell";
import { dictionaries } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";
import { dashboardFor } from "@/lib/routeAccess";
import { getSession } from "@/lib/session";

/** Admin area: the role comes from the backend session, checked here and in src/proxy.ts. */
export default async function AdminLayout({ children }: { children: ReactNode }) {
  const session = await getSession();
  if (!session) redirect("/admin/login");
  if (session.role !== "admin") redirect(dashboardFor(session.role));
  const language = await getLanguage();
  const name = session.user?.full_name || session.user?.email || dictionaries[language].admin.portal;
  return (
    <AdminShell language={language} name={name}>
      {children}
    </AdminShell>
  );
}
