import "server-only";

import { BackendError, backend, withDemoFallback } from "@/lib/api/backendClient";

/*
 * Profile photo upload. The backend validates again (and is the authority);
 * these checks give the lawyer a quick error without a round trip.
 */

export const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
const PHOTO_URL = "/api/v1/lawyer/profile/photo";

export type PhotoResult =
  | "saved" | "removed" | "too_large" | "wrong_type" | "invalid" | "rate_limited" | "error" | "NOT_CONFIGURED";

const PHOTO_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

/** Upload or replace the photo. The backend checks the real type from the bytes. */
export async function uploadProfilePhoto(file: File): Promise<PhotoResult> {
  if (file.size === 0) return "invalid";
  if (file.size > MAX_PHOTO_BYTES) return "too_large";
  if (file.type && !PHOTO_TYPES.has(file.type)) return "wrong_type";
  const form = new FormData();
  form.append("file", file, file.name || "photo");
  return withDemoFallback<PhotoResult>(
    async () => {
      try {
        await backend(PHOTO_URL, { method: "PUT", form });
        return "saved";
      } catch (error) {
        if (!(error instanceof BackendError)) throw error;
        if (error.status === 413) return "too_large";
        if (error.status === 415) return "wrong_type";
        if (error.status === 422) return "invalid";
        if (error.status === 429) return "rate_limited";
        return error.status === 503 ? "NOT_CONFIGURED" : "error";
      }
    },
    () => "NOT_CONFIGURED",
  );
}

export async function removeProfilePhoto(): Promise<PhotoResult> {
  return withDemoFallback<PhotoResult>(
    async () => {
      try {
        await backend(PHOTO_URL, { method: "DELETE" });
        return "removed";
      } catch (error) {
        if (!(error instanceof BackendError)) throw error;
        if (error.status === 429) return "rate_limited";
        return error.status === 503 ? "NOT_CONFIGURED" : "error";
      }
    },
    () => "NOT_CONFIGURED",
  );
}
