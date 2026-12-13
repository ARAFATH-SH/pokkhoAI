/** Turns a failed document upload (any status, problem+json body or none) into a bn/en message. */

export type UploadProblem = {
  status: number;
  code?: string | null;
  params?: Record<string, string> | null;
};

export type UploadMessages = {
  uploadFailed: string;
  uploadSizeError: string;
  uploadErrors: Record<string, string>;
};

const BY_STATUS: Record<number, string> = {
  413: "file_too_large",
  429: "rate_limited",
  503: "unavailable",
  504: "unavailable",
};

function fill(template: string, params: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => params[key] ?? "");
}

/** The message for a problem: by backend code first, then by HTTP status, then the generic one. */
export function uploadErrorMessage(problem: UploadProblem, copy: UploadMessages): string {
  const key =
    (problem.code && copy.uploadErrors[problem.code] ? problem.code : undefined) ??
    BY_STATUS[problem.status];
  const template = key ? copy.uploadErrors[key] : undefined;
  if (!template) return copy.uploadFailed;
  return fill(template, problem.params ?? {});
}

/** Reads a problem+json (or any) response from our upload route; never throws. */
export async function readUploadProblem(response: Response): Promise<UploadProblem> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object") {
      const { code, params } = body as { code?: unknown; params?: unknown };
      return {
        status: response.status,
        code: typeof code === "string" ? code : null,
        params:
          params && typeof params === "object" ? (params as Record<string, string>) : null,
      };
    }
  } catch {
    // Not JSON (for example the platform's own 413 page): the status decides.
  }
  return { status: response.status };
}
