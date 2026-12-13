import { NextResponse } from "next/server";
import { resetClientPassword } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") return NextResponse.json({ status: "error" }, { status: 401 });

  const payload = await request.json().catch(() => null) as { clientId?: unknown } | null;
  const clientId = typeof payload?.clientId === "string" ? payload.clientId.trim() : "";
  if (!clientId) return NextResponse.json({ status: "error" }, { status: 400 });

  try {
    return NextResponse.json(await resetClientPassword(clientId));
  } catch {
    return NextResponse.json({ status: "error" }, { status: 502 });
  }
}
