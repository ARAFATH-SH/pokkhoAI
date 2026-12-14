import { NextResponse } from "next/server";
import { ownEvidenceFile } from "@/lib/api/profileV2";
import { fileResponse } from "@/lib/fileResponse";
import { getSession } from "@/lib/session";

/** One of the signed-in lawyer's own verification evidence files, proxied from the backend. */
export async function GET(request: Request, { params }: { params: Promise<{ fileId: string }> }) {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return NextResponse.redirect(new URL("/lawyer/login", request.url));
  }
  const { fileId } = await params;
  const result = await ownEvidenceFile(fileId);
  if (result === "NOT_CONFIGURED") return NextResponse.redirect(new URL("/profile?tab=verification", request.url));
  if (result === null) return new NextResponse("Not found", { status: 404 });
  return fileResponse(result);
}
