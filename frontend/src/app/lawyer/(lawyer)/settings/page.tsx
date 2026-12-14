import type { Metadata } from "next";
import { LawyerSettingsContent } from "@/components/lawyer/LawyerSettingsContent";
import { titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return { title: titleFor(language, "lawyerSettings") };
}

export default async function SettingsPage() {
  const language = await getLanguage();
  return <LawyerSettingsContent language={language} />;
}
