import type { Metadata } from "next";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { BudgetBanner } from "@/components/lawyer/BudgetBanner";
import { BudgetMeters, UsageTable } from "@/components/lawyer/AiUsageView";
import { PageHeading } from "@/components/lawyer/PageHeading";
import { USAGE_DAYS, getAiUsage } from "@/lib/api/aiUsage";
import { dictionaries, titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";

export async function generateMetadata(): Promise<Metadata> {
  const language = await getLanguage();
  return { title: titleFor(language, "lawyerUsage") };
}

/** The organization's AI token budget and usage per day and feature (counts only). */
export default async function AiUsagePage() {
  const language = await getLanguage();
  const copy = dictionaries[language];
  const usage = await getAiUsage(USAGE_DAYS);

  return (
    <>
      <Link className="back-link" href="/lawyer/settings">
        <Icon name="arrow" size={15} />
        {copy.aiUsage.back}
      </Link>
      <PageHeading eyebrow={copy.aiUsage.eyebrow} title={copy.aiUsage.title} subtitle={copy.aiUsage.subtitle} />
      {usage ? (
        <>
          <BudgetBanner budget={usage.budget} copy={copy.aiUsage} />
          <div className="grid gap-[18px]">
            <BudgetMeters budget={usage.budget ?? null} language={language} copy={copy.aiUsage} />
            <UsageTable rows={usage.rows} days={USAGE_DAYS} language={language} copy={copy.aiUsage} />
          </div>
        </>
      ) : (
        <p className="mock-note" role="status">{copy.aiUsage.unavailable}</p>
      )}
    </>
  );
}
