import { NextResponse } from "next/server";
import { approveClientSummary } from "@/lib/api/clientSummaries";
import { badRequest, lawyerPayload, textField } from "@/lib/api/lawyerRoute";

/** Approve one client-summary version and share it with the client (optionally with the English text). */
export async function POST(request: Request) {
  const payload = await lawyerPayload(request);
  if (!payload.ok) return payload.response;
  const caseId = textField(payload.body, "caseId");
  const summaryId = textField(payload.body, "summaryId");
  const shareEnglish = payload.body.shareEnglish;
  if (!caseId) return badRequest("caseId");
  if (!summaryId) return badRequest("summaryId");
  if (typeof shareEnglish !== "boolean") return badRequest("shareEnglish");
  const confirmOutdated = payload.body.confirmOutdated ?? false;
  if (typeof confirmOutdated !== "boolean") return badRequest("confirmOutdated");
  try {
    return NextResponse.json(await approveClientSummary(caseId, summaryId, shareEnglish, confirmOutdated));
  } catch {
    return NextResponse.json({ status: "error", code: "UNAVAILABLE" }, { status: 502 });
  }
}
