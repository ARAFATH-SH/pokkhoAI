import { NextResponse } from "next/server";
import { BackendUnavailable } from "@/lib/api/backendClient";
import { uploadDocument } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

/** Passes the backend's refusal on as it is (status and code), never as a generic 502. */
export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return NextResponse.json({ status: "error", code: "UNAUTHENTICATED" }, { status: 401 });
  }

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return NextResponse.json({ status: "error", code: "invalid_upload" }, { status: 400 });
  }
  const caseId = String(form.get("caseId") ?? "").trim();
  const hearingId = String(form.get("hearingId") ?? "").trim();
  const file = form.get("file");
  if (!caseId || !(file instanceof File)) {
    return NextResponse.json({ status: "error", code: "invalid_upload" }, { status: 400 });
  }

  try {
    const result = await uploadDocument(caseId, hearingId, file);
    if (result.ok) return NextResponse.json(result.document);
    return NextResponse.json(
      { status: "error", code: result.code, params: result.params },
      { status: result.status },
    );
  } catch (error) {
    // The backend could not be reached or timed out: 503 says so; the client shows "try again".
    const unavailable = error instanceof BackendUnavailable;
    return NextResponse.json(
      { status: "error", code: unavailable ? "unavailable" : "upload_failed" },
      { status: unavailable ? 503 : 500 },
    );
  }
}
