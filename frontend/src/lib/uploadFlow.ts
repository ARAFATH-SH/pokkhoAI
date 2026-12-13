/** One document upload, end to end, from the browser: intent -> PUT to storage -> finalize. */

import { readUploadProblem, uploadErrorMessage, type UploadMessages } from "./uploadErrors.ts";
import type { PutResult } from "./directUpload.ts";

export const SMALL_FILE_FALLBACK_BYTES = 4 * 1024 * 1024;

export type UploadOutcome<D> = { ok: true; document: D } | { ok: false; message: string };

type FileLike = { name: string; size: number; type: string };

export type UploadDeps<F extends FileLike> = {
  fetchFn: (url: string, init?: RequestInit) => Promise<Response>;
  putFile: (
    url: string,
    file: F,
    headers: Record<string, string>,
    onProgress: (percent: number) => void,
  ) => Promise<PutResult>;
  onProgress: (percent: number) => void;
};

const NO_DIRECT_UPLOAD = new Set([404, 405, 501]);

function json(body: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

/** Never throws: every failure becomes the message the user should read (bn or en, from `copy`). */
export async function runUpload<D, F extends FileLike & Blob>(
  file: F,
  caseId: string,
  hearingId: string,
  copy: UploadMessages,
  deps: UploadDeps<F>,
): Promise<UploadOutcome<D>> {
  const fail = (problem: { status: number; code?: string | null; params?: Record<string, string> | null }) =>
    ({ ok: false, message: uploadErrorMessage(problem, copy) }) as const;
  try {
    const issued = await deps.fetchFn(
      "/api/documents/intent",
      json({ caseId, name: file.name, size: file.size, type: file.type }),
    );
    if (!issued.ok) {
      const problem = await readUploadProblem(issued);
      if (NO_DIRECT_UPLOAD.has(problem.status) && file.size <= SMALL_FILE_FALLBACK_BYTES) {
        return await smallUpload<D, F>(file, caseId, hearingId, copy, deps);
      }
      return fail(problem);
    }
    const intent = (await issued.json()) as { documentId: string; uploadUrl: string; headers: Record<string, string> };

    const stored = await deps.putFile(intent.uploadUrl, file, intent.headers, deps.onProgress);
    if (!stored.ok) {
      // 0: no connection after the retries. 403: the link expired or was refused by storage.
      return fail({ status: stored.status === 0 ? 503 : stored.status, code: stored.status === 0 ? "unavailable" : "storage_put_failed" });
    }

    const done = await deps.fetchFn("/api/documents/finalize", json({ caseId, documentId: intent.documentId, hearingId }));
    if (!done.ok) return fail(await readUploadProblem(done));
    return { ok: true, document: (await done.json()) as D };
  } catch {
    return fail({ status: 503, code: "unavailable" }); // a request never got an answer
  }
}

async function smallUpload<D, F extends FileLike & Blob>(
  file: F,
  caseId: string,
  hearingId: string,
  copy: UploadMessages,
  deps: UploadDeps<F>,
): Promise<UploadOutcome<D>> {
  const form = new FormData();
  form.append("caseId", caseId);
  form.append("hearingId", hearingId);
  form.append("file", file, file.name);
  const response = await deps.fetchFn("/api/documents/upload", { method: "POST", body: form });
  if (response.ok) return { ok: true, document: (await response.json()) as D };
  return { ok: false, message: uploadErrorMessage(await readUploadProblem(response), copy) };
}
