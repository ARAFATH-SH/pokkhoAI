import { NextResponse } from "next/server";
import { BackendUnavailable } from "@/lib/api/backendClient";
import { finalizeUpload } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300; // the backend reads the stored file once to verify it

/** Step 3 of a direct upload: the backend verifies the stored object and queues processing. */
export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return NextResponse.json({ status: "error", code: "UNAUTHENTICATED" }, { status: 401 });
  }
  const body = (await request.json().catch(() => null)) as {
    caseId?: unknown;
    documentId?: unknown;
    hearingId?: unknown;
  } | null;
  const caseId = typeof body?.caseId === "string" ? body.caseId : "";
  const documentId = typeof body?.documentId === "string" ? body.documentId : "";
  const hearingId = typeof body?.hearingId === "string" ? body.hearingId : "";
  if (!caseId || !documentId) {
    return NextResponse.json({ status: "error", code: "invalid_upload" }, { status: 400 });
  }
  try {
    const result = await finalizeUpload(caseId, documentId, hearingId);
    if (result.ok) return NextResponse.json(result.document);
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
