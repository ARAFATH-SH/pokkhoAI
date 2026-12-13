import { NextResponse } from "next/server";
import { runAnalysis } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

/** Run case analysis through the same authenticated backend call as runAnalysisAction. */
export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return NextResponse.json({ status: "error", message: "unauthorized" }, { status: 401 });
  }

  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json({ status: "error", message: "invalid_json" }, { status: 400 });
  }

  const caseId =
    payload && typeof payload === "object" && typeof (payload as { caseId?: unknown }).caseId === "string"
      ? (payload as { caseId: string }).caseId.trim()
      : "";

  if (!caseId) {
    return NextResponse.json({ status: "error", message: "caseId" }, { status: 400 });
  }

  try {
    const result = await runAnalysis(caseId);
    return NextResponse.json(result);
  } catch {
    return NextResponse.json({ status: "error", message: "unavailable" }, { status: 502 });
  }
}
