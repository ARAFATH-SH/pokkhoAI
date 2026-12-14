import { NextResponse } from "next/server";
import { generateSummaryEnglish } from "@/lib/api/clientSummaries";
import { badRequest, lawyerPayload, textField } from "@/lib/api/lawyerRoute";

export const maxDuration = 300;

/** Generate the English reference text of one client-summary version. */
export async function POST(request: Request) {
  const payload = await lawyerPayload(request);
  if (!payload.ok) return payload.response;
  const caseId = textField(payload.body, "caseId");
  const summaryId = textField(payload.body, "summaryId");
  if (!caseId) return badRequest("caseId");
  if (!summaryId) return badRequest("summaryId");
  try {
    return NextResponse.json(await generateSummaryEnglish(caseId, summaryId));
  } catch {
    return NextResponse.json({ status: "error", code: "UNAVAILABLE" }, { status: 502 });
  }
}
