import { NextResponse } from "next/server";
import { BackendUnavailable } from "@/lib/api/backendClient";
import { createUploadIntent } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

/** Step 1 of a direct upload. Small JSON only: the file itself never passes through this server. */
export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return NextResponse.json({ status: "error", code: "UNAUTHENTICATED" }, { status: 401 });
  }
  const body = (await request.json().catch(() => null)) as {
    caseId?: unknown;
    name?: unknown;
    size?: unknown;
    type?: unknown;
  } | null;
  const caseId = typeof body?.caseId === "string" ? body.caseId : "";
  const name = typeof body?.name === "string" ? body.name : "";
  const size = typeof body?.size === "number" ? body.size : 0;
  const type = typeof body?.type === "string" ? body.type : "";
  if (!caseId || !name || size <= 0) {
    return NextResponse.json({ status: "error", code: "invalid_upload" }, { status: 400 });
  }
  try {
    const result = await createUploadIntent(caseId, { name, size, type });
    if (result.ok) return NextResponse.json(result.intent);
    return NextResponse.json(
      { status: "error", code: result.code, params: result.params },
      { status: result.status },
    );
  } catch (error) {
    const unavailable = error instanceof BackendUnavailable;
    return NextResponse.json(
      { status: "error", code: unavailable ? "unavailable" : "upload_failed" },
      { status: unavailable ? 503 : 500 },
    );
  }
}
