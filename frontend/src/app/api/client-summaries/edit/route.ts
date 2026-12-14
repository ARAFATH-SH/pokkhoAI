import { NextResponse } from "next/server";
import { editClientSummary } from "@/lib/api/clientSummaries";
import { badRequest, lawyerPayload, textField } from "@/lib/api/lawyerRoute";
import { parseSections } from "@/lib/summarySections";

/** Save the lawyer's edit of the Bangla summary (by section, or the old single text) as a new version. */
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
    const titleBn = textField(body, "titleBn");
    const sectionsBn = parseSections(body.sectionsBn);
    const result = sectionsBn
      ? await editClientSummary(caseId, summaryId, { baseVersion, titleBn, sectionsBn })
      : await editClientSummary(caseId, summaryId, { baseVersion, titleBn, bodyBn: textField(body, "bodyBn") });
    return NextResponse.json(result);
  } catch {
    return NextResponse.json({ status: "error", code: "UNAVAILABLE" }, { status: 502 });
  }
}
