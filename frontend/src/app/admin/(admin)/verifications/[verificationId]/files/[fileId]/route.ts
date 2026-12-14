import { NextResponse } from "next/server";
import { adminEvidenceFile } from "@/lib/api/adminVerifications";
import { fileResponse } from "@/lib/fileResponse";
import { getSession } from "@/lib/session";

/** Evidence file for review: admin only (checked here and by the backend, which audit-logs the view). */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ verificationId: string; fileId: string }> },
) {
  const session = await getSession();
  if (!session || session.role !== "admin") return NextResponse.redirect(new URL("/admin/login", request.url));
  const { verificationId, fileId } = await params;
  const upstream = await adminEvidenceFile(verificationId, fileId);
  if (!upstream) return new NextResponse("Not found", { status: 404 });
  return fileResponse(upstream);
}
