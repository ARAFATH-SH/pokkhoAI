// Pure helpers for the organization's AI token budget (no alias imports, so `node --test` loads
// this file directly; see tests/aiBudget.test.mjs).

export type BudgetInput = {
  daily_used: number;
  daily_limit: number;
  monthly_used: number;
  monthly_limit: number;
  state: string;
} | null | undefined;

export type BudgetBanner = "warning" | "exceeded" | null;

/** Which banner the matter page shows: none while the budget is fine, unknown or unlimited. */
export function budgetBanner(budget: BudgetInput): BudgetBanner {
  if (!budget) return null;
  return budget.state === "warning" || budget.state === "exceeded" ? budget.state : null;
}

export type Meter = { unlimited: true } | { unlimited: false; percent: number };

/** Used share of a limit, 0–100 (capped); a limit of 0 means unlimited. */
export function budgetMeter(used: number, limit: number): Meter {
  if (!(limit > 0)) return { unlimited: true };
  const percent = Math.round((Math.max(used, 0) / limit) * 100);
  return { unlimited: false, percent: Math.min(percent, 100) };
}

/** 12345 -> "12,345" in English, "১২,৩৪৫" in Bangla (Bangladeshi grouping). */
export function formatCount(value: number, language: "en" | "bn"): string {
  return new Intl.NumberFormat(language === "bn" ? "bn-BD" : "en-US", { maximumFractionDigits: 0 }).format(value);
}
