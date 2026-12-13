// Upload refusals must reach the user as a bn/en message, never as a generic failure or a 502.
import assert from "node:assert/strict";
import { test } from "node:test";
import { readUploadProblem, uploadErrorMessage } from "../src/lib/uploadErrors.ts";

const en = {
  uploadFailed: "could not add",
  uploadSizeError: "too big",
  uploadErrors: {
    DUPLICATE_DOCUMENT: 'Already in this case as "{name}".',
    CASE_PAGE_LIMIT: "{used} of {max} pages used, file has {pages}.",
    file_too_large: "File too large.",
    unavailable: "Server busy.",
    rate_limited: "Too many uploads.",
  },
};
const bn = { ...en, uploadErrors: { ...en.uploadErrors, DUPLICATE_DOCUMENT: "ইতিমধ্যে \"{name}\" নামে আছে।" } };

test("a 409 DUPLICATE_DOCUMENT shows the existing document's name, in each language", () => {
  const problem = { status: 409, code: "DUPLICATE_DOCUMENT", params: { name: "deed.pdf" } };
  assert.equal(uploadErrorMessage(problem, en), 'Already in this case as "deed.pdf".');
  assert.equal(uploadErrorMessage(problem, bn), 'ইতিমধ্যে "deed.pdf" নামে আছে।');
});

test("limit codes fill in their numbers", () => {
  const problem = { status: 409, code: "CASE_PAGE_LIMIT", params: { used: "9990", max: "10000", pages: "11" } };
  assert.equal(uploadErrorMessage(problem, en), "9990 of 10000 pages used, file has 11.");
});

test("without a known code the HTTP status decides, then the generic message", () => {
  assert.equal(uploadErrorMessage({ status: 413 }, en), "File too large.");
  assert.equal(uploadErrorMessage({ status: 429 }, en), "Too many uploads.");
  assert.equal(uploadErrorMessage({ status: 503 }, en), "Server busy.");
  assert.equal(uploadErrorMessage({ status: 500 }, en), "could not add");
  assert.equal(uploadErrorMessage({ status: 409, code: "SOMETHING_NEW" }, en), "could not add");
});

test("reads status, code and params from the route's JSON and survives a non-JSON body", async () => {
  const json = new Response(JSON.stringify({ status: "error", code: "DUPLICATE_DOCUMENT", params: { name: "a" } }), {
    status: 409,
  });
  assert.deepEqual(await readUploadProblem(json), {
    status: 409,
    code: "DUPLICATE_DOCUMENT",
    params: { name: "a" },
  });
  const html = new Response("<html>Request Entity Too Large</html>", { status: 413 });
  assert.deepEqual(await readUploadProblem(html), { status: 413 });
});
