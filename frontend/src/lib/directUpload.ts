/** Browser side of a direct-to-storage upload: PUT with progress, retrying network errors. */

export type PutResult = { ok: true } | { ok: false; status: number };

const RETRY_DELAYS_MS = [1000, 3000, 8000];

function putOnce(
  url: string,
  file: File,
  headers: Record<string, string>,
  onProgress: (percent: number) => void,
): Promise<PutResult> {
  return new Promise((resolve) => {
    const request = new XMLHttpRequest();
    request.open("PUT", url);
    for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
    };
    request.onload = () => resolve(request.status >= 200 && request.status < 300 ? { ok: true } : { ok: false, status: request.status });
    request.onerror = () => resolve({ ok: false, status: 0 }); // network error: the caller may retry
    request.ontimeout = () => resolve({ ok: false, status: 0 });
    request.send(file);
  });
}

/**
 * Sends the file to the presigned URL. A network error (status 0) is retried with a growing pause;
 * an answer from storage (for example 403 for an expired link) is final.
 */
export async function putFile(
  url: string,
  file: File,
  headers: Record<string, string>,
  onProgress: (percent: number) => void,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((done) => setTimeout(done, ms)),
): Promise<PutResult> {
  let result = await putOnce(url, file, headers, onProgress);
  for (const delay of RETRY_DELAYS_MS) {
    if (result.ok || result.status !== 0) break;
    onProgress(0);
    await wait(delay);
    result = await putOnce(url, file, headers, onProgress);
  }
  return result;
}
