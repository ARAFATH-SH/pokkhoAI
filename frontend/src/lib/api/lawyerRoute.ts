import "server-only";

import { NextResponse } from "next/server";
import { getSession } from "@/lib/session";

/*
 * Shared guard for lawyer JSON route handlers: the server checks the session
 * role (never the browser) and parses the body. The backend still checks case
 * membership and permissions on every call.
 */

export type LawyerPayload = { ok: true; body: Record<string, unknown> } | { ok: false; response: NextResponse };

export async function lawyerPayload(request: Request): Promise<LawyerPayload> {
  const session = await getSession();
  if (!session || session.role !== "lawyer") {
    return { ok: false, response: NextResponse.json({ status: "error", code: "UNAUTHORIZED" }, { status: 401 }) };
  }
  const body: unknown = await request.json().catch(() => null);
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return { ok: false, response: NextResponse.json({ status: "error", code: "INVALID_JSON" }, { status: 400 }) };
  }
  return { ok: true, body: body as Record<string, unknown> };
}

/** A trimmed, non-empty string field, or "" when missing or not a string. */
export function textField(body: Record<string, unknown>, name: string): string {
  const value = body[name];
  return typeof value === "string" ? value.trim() : "";
}

export function badRequest(field: string) {
  return NextResponse.json({ status: "error", code: "INVALID_INPUT", field }, { status: 400 });
}
