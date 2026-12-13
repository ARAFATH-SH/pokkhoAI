import { NextResponse } from "next/server";
import { uploadDocument } from "@/lib/api/lawyer";
import { getSession } from "@/lib/session";

export const maxDuration = 300;

export async function POST(request: Request) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") return NextResponse.json({ status: "error" }, { status: 401 });

  const form = await request.formData();
  const caseId = String(form.get("caseId") ?? "").trim();
  const hearingId = String(form.get("hearingId") ?? "").trim();
  const file = form.get("file");
  if (!caseId || !(file instanceof File)) return NextResponse.json({ status: "error" }, { status: 400 });

  try {
    const document = await uploadDocument(caseId, hearingId, file);
    return document
      ? NextResponse.json(document)
      : NextResponse.json({ status: "error" }, { status: 502 });
  } catch {
    return NextResponse.json({ status: "error" }, { status: 502 });
  }
}
