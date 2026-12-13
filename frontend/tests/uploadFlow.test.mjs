// The browser upload flow: every failure must become a bn/en message, and the file must never go through our server.
import assert from "node:assert/strict";
import { test } from "node:test";
import { runUpload } from "../src/lib/uploadFlow.ts";

const copy = {
  uploadFailed: "could not add",
  uploadSizeError: "too big",
  uploadErrors: {
    DUPLICATE_DOCUMENT: 'Already here as "{name}".',
    UPLOAD_EXPIRED: "Link expired.",
    storage_put_failed: "Storage refused.",
    unavailable: "Server busy.",
    file_too_large: "Too large.",
  },
};
const file = new File(["%PDF-1"], "deed.pdf", { type: "application/pdf" });
const reply = (status, body) => new Response(JSON.stringify(body), { status });

function run({ routes, put = async () => ({ ok: true }), file: f = file }) {
  const calls = [];
  const deps = {
    fetchFn: async (url, init) => {
      calls.push(url);
      const route = routes[url];
      if (route instanceof Error) throw route;
      return route(init);
    },
    putFile: async (...args) => {
      calls.push("PUT " + args[0]);
      return put(...args);
    },
    onProgress: () => {},
  };
  return runUpload(f, "case-1", "hearing-1", copy, deps).then((outcome) => ({ outcome, calls }));
}

const intent = reply(201, { documentId: "doc-1", uploadUrl: "https://storage.example/put", headers: { "Content-Type": "application/pdf" } });

test("happy path: intent, direct PUT to storage, finalize; the file never touches our routes", async () => {
  const { outcome, calls } = await run({
    routes: {
      "/api/documents/intent": async () => intent.clone(),
      "/api/documents/finalize": async () => reply(200, { id: "doc-1", status: "processing" }),
    },
  });
  assert.deepEqual(calls, ["/api/documents/intent", "PUT https://storage.example/put", "/api/documents/finalize"]);
  assert.deepEqual(outcome, { ok: true, document: { id: "doc-1", status: "processing" } });
});

test("a 409 from the backend reaches the user as the coded message, not a generic failure", async () => {
  const { outcome } = await run({
    routes: {
      "/api/documents/intent": async () => intent.clone(),
      "/api/documents/finalize": async () =>
        reply(409, { status: "error", code: "DUPLICATE_DOCUMENT", params: { name: "deed.pdf" } }),
    },
  });
  assert.deepEqual(outcome, { ok: false, message: 'Already here as "deed.pdf".' });
});

test("an expired storage link and a dead network are told apart", async () => {
  const routes = { "/api/documents/intent": async () => intent.clone() };
  const refused = await run({ routes, put: async () => ({ ok: false, status: 403 }) });
  assert.equal(refused.outcome.message, "Storage refused.");
  const offline = await run({ routes, put: async () => ({ ok: false, status: 0 }) });
  assert.equal(offline.outcome.message, "Server busy.");
  assert.ok(!offline.calls.includes("/api/documents/finalize"));
});

test("a refusal at intent time (413) is shown and nothing is sent", async () => {
  const { outcome, calls } = await run({
    routes: { "/api/documents/intent": async () => reply(413, { code: "file_too_large" }) },
  });
  assert.deepEqual(outcome, { ok: false, message: "Too large." });
  assert.deepEqual(calls, ["/api/documents/intent"]);
});

test("without direct upload (501) a small file uses the old route, a large one is not buffered", async () => {
  const routes = {
    "/api/documents/intent": async () => reply(501, { code: "DIRECT_UPLOAD_UNAVAILABLE" }),
    "/api/documents/upload": async () => reply(200, { id: "doc-9" }),
  };
  const small = await run({ routes });
  assert.deepEqual(small.outcome, { ok: true, document: { id: "doc-9" } });
  const big = new File([new Uint8Array(5 * 1024 * 1024)], "big.pdf", { type: "application/pdf" });
  const large = await run({ routes, file: big });
  assert.equal(large.outcome.ok, false);
  assert.ok(!large.calls.includes("/api/documents/upload"));
});

test("a thrown network error becomes the busy message", async () => {
  const { outcome } = await run({ routes: { "/api/documents/intent": new Error("offline") } });
  assert.deepEqual(outcome, { ok: false, message: "Server busy." });
});
