import { NextResponse } from "next/server";
import { createClientSummary } from "@/lib/api/clientSummaries";
import { badRequest, lawyerPayload, textField } from "@/lib/api/lawyerRoute";

export const maxDuration = 300;

/** Create a Bangla client-summary draft from the latest analysis, strategy and hearing. */
export async function POST(request: Request) {
  const payload = await lawyerPayload(request);
  if (!payload.ok) return payload.response;
  const caseId = textField(payload.body, "caseId");
  if (!caseId) return badRequest("caseId");
  try {
    return NextResponse.json(await createClientSummary(caseId));
  } catch {
    return NextResponse.json({ status: "error", code: "UNAVAILABLE" }, { status: 502 });
  }
}
