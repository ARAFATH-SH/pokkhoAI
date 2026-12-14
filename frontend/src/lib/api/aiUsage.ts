import "server-only";

import { BackendError, backend, withDemoFallback, type Api } from "@/lib/api/backendClient";

/*
 * The signed-in lawyer's organization AI token usage and budget (counts only,
 * no case content). null when it is not available (demo mode or an error), so
 * the page shows NOT_CONFIGURED instead of invented numbers.
 */

export type UsageReport = Api["UsageReport"];
export type UsageRow = Api["UsageRow"];

export const USAGE_DAYS = 30;

export async function getAiUsage(days: number = USAGE_DAYS): Promise<UsageReport | null> {
  const span = Number.isInteger(days) && days >= 1 && days <= 366 ? days : USAGE_DAYS;
  return withDemoFallback<UsageReport | null>(
    async () => {
      try {
        return await backend<UsageReport>(`/api/v1/lawyer/ai-usage?days=${span}`);
      } catch (error) {
        if (error instanceof BackendError) return null;
        throw error;
      }
    },
    () => null,
  );
}
