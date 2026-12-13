import { NextResponse } from "next/server";
import { approveHearingSummary } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") return NextResponse.json({ status: "error" }, { status: 401 });

  const payload = await request.json().catch(() => null) as { caseId?: unknown; hearingId?: unknown } | null;
  const caseId = typeof payload?.caseId === "string" ? payload.caseId.trim() : "";
  const hearingId = typeof payload?.hearingId === "string" ? payload.hearingId.trim() : "";
  if (!caseId || !hearingId) return NextResponse.json({ status: "error" }, { status: 400 });

  try {
    const ok = await approveHearingSummary(caseId, hearingId);
    return NextResponse.json({ status: ok ? "ok" : "error" }, { status: ok ? 200 : 502 });
  } catch {
    return NextResponse.json({ status: "error" }, { status: 502 });
  }
}
