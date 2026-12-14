import "server-only";

import { BackendError, backendOrNull, withDemoFallback, type Api } from "@/lib/api/backendClient";

/*
 * Client portal: the lawyers assigned to the client's own case and their
 * client-visible profiles (Rule 8). The backend returns only lawyers on an
 * open case the client belongs to, with every hidden field null; anything
 * else is 404 (null here). Demo mode shows nothing rather than invented people.
 */

export type CaseLawyer = Api["CaseLawyer"];
export type ClientLawyerProfile = Api["ClientLawyerProfile"];

function lawyersUrl(caseId: string, suffix = "") {
  return `/api/v1/client/cases/${encodeURIComponent(caseId)}/lawyers${suffix}`;
}

async function orNull<T>(call: () => Promise<T | null>): Promise<T | null> {
  try {
    return await call();
  } catch (error) {
    if (error instanceof BackendError) return null;
    throw error;
  }
}

export async function listCaseLawyers(caseId: string): Promise<CaseLawyer[]> {
  return withDemoFallback<CaseLawyer[]>(
    async () => (await orNull(() => backendOrNull<CaseLawyer[]>(lawyersUrl(caseId)))) ?? [],
    () => [],
  );
}

export async function getCaseLawyerProfile(caseId: string, lawyerId: string): Promise<ClientLawyerProfile | null> {
  return withDemoFallback<ClientLawyerProfile | null>(
    () => orNull(() => backendOrNull<ClientLawyerProfile>(lawyersUrl(caseId, `/${encodeURIComponent(lawyerId)}/profile`))),
    () => null,
  );
}
