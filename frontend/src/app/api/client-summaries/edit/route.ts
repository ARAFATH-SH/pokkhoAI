import { NextResponse } from "next/server";
import { editClientSummary } from "@/lib/api/clientSummaries";
import { badRequest, lawyerPayload, textField } from "@/lib/api/lawyerRoute";

/** Save the lawyer's edit of the Bangla text as a new version (never an overwrite). */
export async function POST(request: Request) {
  const payload = await lawyerPayload(request);
  if (!payload.ok) return payload.response;
  const { body } = payload;
  const caseId = textField(body, "caseId");
  const summaryId = textField(body, "summaryId");
  const baseVersion = body.baseVersion;
  if (!caseId) return badRequest("caseId");
  if (!summaryId) return badRequest("summaryId");
  if (typeof baseVersion !== "number" || !Number.isInteger(baseVersion) || baseVersion < 1) {
    return badRequest("baseVersion");
  }
  try {
    const result = await editClientSummary(caseId, summaryId, {
      baseVersion,
      titleBn: textField(body, "titleBn"),
      bodyBn: textField(body, "bodyBn"),
    });
    return NextResponse.json(result);
  } catch {
    return NextResponse.json({ status: "error", code: "UNAVAILABLE" }, { status: 502 });
  }
}
