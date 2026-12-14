import Link from "next/link";
import { budgetBanner, type BudgetInput } from "@/lib/aiBudget";
import type { Dictionary } from "@/lib/i18n";

/** Shown when the organization has used 80% of its AI token budget, or all of it. */
export function BudgetBanner({
  budget,
  copy,
  linkLabel,
}: {
  budget: BudgetInput;
  copy: Dictionary["aiUsage"];
  /** Link to the usage page; left out on the usage page itself. */
  linkLabel?: string;
}) {
  const state = budgetBanner(budget);
  if (!state) return null;
  return (
    <p className={`budget-banner ${state}`} role={state === "exceeded" ? "alert" : "status"}>
      {state === "exceeded" ? copy.exceededBanner : copy.warningBanner}
      {linkLabel ? (
        <>
          {" "}
          <Link className="underline underline-offset-2" href="/lawyer/settings/usage">
            {linkLabel}
          </Link>
        </>
      ) : null}
    </p>
  );
}
