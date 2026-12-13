import { NextResponse } from "next/server";
import { runStrategy } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") return NextResponse.json({ status: "error" }, { status: 401 });

  const payload = await request.json().catch(() => null) as { caseId?: unknown } | null;
  const caseId = typeof payload?.caseId === "string" ? payload.caseId.trim() : "";
  if (!caseId) return NextResponse.json({ status: "error", message: "caseId" }, { status: 400 });

  try {
    return NextResponse.json(await runStrategy(caseId));
  } catch {
    return NextResponse.json({ status: "error", message: "unavailable" }, { status: 502 });
  }
}
