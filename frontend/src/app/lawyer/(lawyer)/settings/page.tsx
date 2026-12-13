import type { Metadata } from "next";
import { LawyerSettingsContent } from "@/components/lawyer/LawyerSettingsContent";
import { titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return { title: titleFor(language, "lawyerSettings") };
}

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ edit?: string; profile?: string; photo?: string }>;
}) {
  const { edit, profile: profileResult, photo: photoResult } = await searchParams;
  const language = await getLanguage();
  const params = { edit, profile: profileResult, photo: photoResult };
  return <LawyerSettingsContent language={language} variant="settings" searchParams={params} />;
}
