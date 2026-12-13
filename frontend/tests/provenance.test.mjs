// The provenance header of an analysis / strategy version, in English and Bangla, and the version links.
import assert from "node:assert/strict";
import { test } from "node:test";
import { provenanceHeader, provenanceParts } from "../src/lib/provenance.ts";
import { pinnedVersionHref, versionHref, versionParam } from "../src/lib/versionLinks.ts";

const en = {
  version: "Version {number}",
  based: "based on Hearing #{number} ({date})",
  basedNoDate: "based on Hearing #{number}",
  noHearing: "no hearing recorded yet",
  facts: "{count} confirmed facts from: {documents}",
  factsNoDocuments: "{count} confirmed facts",
  model: "model: {model}",
  noModel: "no model call",
  builtFrom: "Built from Analysis v{number}",
};
const bn = {
  version: "সংস্করণ {number}",
  based: "ভিত্তি: শুনানি #{number} ({date})",
  basedNoDate: "ভিত্তি: শুনানি #{number}",
  noHearing: "এখনও কোনো শুনানির হালনাগাদ নেই",
  facts: "{count}টি নিশ্চিত তথ্য, উৎস: {documents}",
  factsNoDocuments: "{count}টি নিশ্চিত তথ্য",
  model: "মডেল: {model}",
  noModel: "কোনো মডেল ব্যবহার হয়নি",
  builtFrom: "বিশ্লেষণ v{number} থেকে তৈরি",
};
const input = {
  version: 4,
  createdAt: "2026-12-14T03:30:00Z", // 09:30 in Dhaka
  hearing: { number: 2, date: "2026-12-03" },
  factCount: 7,
  documentNames: ["plaint.pdf", "notice.pdf"],
  provider: "groq",
  model: "openai/gpt-oss-120b",
};

test("English header: version, time (Dhaka), hearing, facts and documents, model", () => {
  assert.equal(
    provenanceHeader(input, en, "en"),
    "Version 4 · 14 Dec 2026, 09:30 · based on Hearing #2 (3 Dec 2026) · 7 confirmed facts from: plaint.pdf, notice.pdf · model: groq/openai/gpt-oss-120b",
  );
});

test("Bangla header uses Bangla digits and wording", () => {
  const header = provenanceHeader(input, bn, "bn");
  assert.ok(header.startsWith("সংস্করণ ৪ · "), header);
  assert.ok(header.includes("ভিত্তি: শুনানি #২"), header);
  assert.ok(header.includes("৭টি নিশ্চিত তথ্য, উৎস: plaint.pdf, notice.pdf"), header);
  assert.ok(header.endsWith("মডেল: groq/openai/gpt-oss-120b"), header);
});

test("a strategy names the analysis it was built from, right after its version and time", () => {
  const parts = provenanceParts({ ...input, builtFromAnalysis: 3 }, en, "en");
  assert.equal(parts[2], "Built from Analysis v3");
});

test("no hearing, no documents and no model call are said plainly, never invented", () => {
  const header = provenanceHeader(
    { ...input, hearing: null, documentNames: [], provider: "none", model: null },
    en,
    "en",
  );
  assert.ok(header.includes("no hearing recorded yet"));
  assert.ok(header.includes("7 confirmed facts ·") || header.includes("7 confirmed facts"));
  assert.ok(!header.includes("from:"));
  assert.ok(header.endsWith("no model call"));
});

test("a legacy row without a model shows the provider only", () => {
  assert.ok(provenanceHeader({ ...input, model: null, provider: "gemini" }, en, "en").endsWith("model: gemini"));
});

test("version links: the latest is the default, older versions and pinned links name their numbers", () => {
  const latest = { analysis: 5, strategy: 3 };
  assert.equal(versionHref(5, 3, latest), "?tab=analysis");
  assert.equal(versionHref(2, 3, latest), "?tab=analysis&av=2");
  assert.equal(versionHref(2, 1, latest), "?tab=analysis&av=2&sv=1");
  assert.equal(pinnedVersionHref(5, 3), "?tab=analysis&av=5&sv=3");
  assert.equal(pinnedVersionHref(5, null), "?tab=analysis&av=5");
});

test("version parameters accept only small positive integers", () => {
  assert.equal(versionParam("3"), 3);
  for (const bad of [undefined, "", "0", "-1", "2.5", "abc", "1; DROP", "9999999"]) {
    assert.equal(versionParam(bad), null, String(bad));
  }
});
