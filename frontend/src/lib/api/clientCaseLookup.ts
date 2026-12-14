import type { components } from "./schema";

type CaseListResponse = components["schemas"]["CaseListResponse"];
type CaseMemberResponse = components["schemas"]["CaseMemberResponse"];

export function casesForClientProfile(
  cases: CaseListResponse[],
  memberships: CaseMemberResponse[],
  clientProfileId: string,
): CaseListResponse[] {
  const caseIds = new Set(
    memberships
      .filter(
        (member) =>
          member.role === "client" &&
          member.client_profile_id === clientProfileId,
      )
      .map((member) => member.case_id),
  );
  return cases.filter((matter) => caseIds.has(matter.id));
}
