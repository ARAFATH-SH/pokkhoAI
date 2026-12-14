// The lawyer's client-summary panel: number-check warning, provenance line, English and shared state.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  englishCheck,
  hasEnglish,
  lastShared,
  numberCheckWarning,
  replyMessage,
  sharedLabel,
  summaryProvenance,
} from "../src/lib/clientSummaryView.ts";

const copy = {
  numberWarning: "Check these numbers before sharing",
  unmatchedNumbers: "Not found in the case record: {items}",
  forbiddenWords: "Prediction or percentage wording: {items}",
};

test("no warning when the check passed or never ran", () => {
  assert.equal(numberCheckWarning({ ok: true, unmatched_numbers: [], forbidden: [] }, copy), null);
  assert.equal(numberCheckWarning({ ok: null }, copy), null);
  assert.equal(numberCheckWarning(undefined, copy), null);
});

test("a failed check lists the unmatched numbers and forbidden wording", () => {
  const warning = numberCheckWarning({ ok: false, unmatched_numbers: ["12", "2025"], forbidden: ["80%"] }, copy);
  assert.deepEqual(warning, {
    title: "Check these numbers before sharing",
    lines: ["Not found in the case record: 12, 2025", "Prediction or percentage wording: 80%"],
  });
});

test("a failed check with empty lists still warns, without empty lines", () => {
  const warning = numberCheckWarning({ ok: false, unmatched_numbers: [" "], forbidden: [] }, copy);
  assert.deepEqual(warning, { title: "Check these numbers before sharing", lines: [] });
});

test("provenance names the analysis and strategy versions, in Bangla digits for Bangla", () => {
  const labels = { fromBoth: "From Analysis v{analysis} · Strategy v{strategy}", fromAnalysis: "From Analysis v{analysis}" };
  assert.equal(summaryProvenance(3, 2, labels, "en"), "From Analysis v3 · Strategy v2");
  assert.equal(summaryProvenance(3, null, labels, "en"), "From Analysis v3");
  assert.equal(summaryProvenance(null, 2, labels, "en"), "");
  const bn = { fromBoth: "বিশ্লেষণ v{analysis} · কৌশল v{strategy} থেকে", fromAnalysis: "বিশ্লেষণ v{analysis} থেকে" };
  assert.equal(summaryProvenance(12, 4, bn, "bn"), "বিশ্লেষণ v১২ · কৌশল v৪ থেকে");
});

test("English exists only when both title and body were generated", () => {
  assert.equal(hasEnglish({ title_en: null, body_en: null }), false);
  assert.equal(hasEnglish({ title_en: "Title", body_en: "  " }), false);
  assert.equal(hasEnglish({ title_en: "Title", body_en: "Body" }), true);
});

test("the English check keeps only the known fields", () => {
  assert.equal(englishCheck(null), null);
  assert.deepEqual(englishCheck({ ok: false, unmatched_numbers: ["7", 8], forbidden: "x" }), {
    ok: false,
    unmatched_numbers: ["7"],
    forbidden: [],
  });
});

test("a failed action shows the message for its code, NOT_CONFIGURED, or the fallback", () => {
  const messages = { HTTP_409: "stale", AI_TOKEN_BUDGET_EXCEEDED: "budget" };
  assert.equal(replyMessage({ status: "error", code: "HTTP_409" }, messages, "nc", "fallback"), "stale");
  assert.equal(replyMessage({ status: "error", code: "AI_TOKEN_BUDGET_EXCEEDED" }, messages, "nc", "fallback"), "budget");
  assert.equal(replyMessage({ status: "NOT_CONFIGURED" }, messages, "nc", "fallback"), "nc");
  assert.equal(replyMessage({ status: "error", code: "OTHER" }, messages, "nc", "fallback"), "fallback");
  assert.equal(replyMessage(null, messages, "nc", "fallback"), "fallback");
});

test("the last shared version is the newest one with status shared", () => {
  const versions = [
    { version: 3, status: "draft" },
    { version: 2, status: "shared" },
    { version: 1, status: "shared" },
  ];
  assert.equal(lastShared(versions)?.version, 2);
  assert.equal(lastShared([{ version: 1, status: "draft" }]), null);
});

test("the shared label appears only for a shared version with an approval time", () => {
  const template = "Shared with client on {date}";
  assert.equal(sharedLabel({ status: "draft", approved_at: null }, template, "en"), null);
  assert.equal(sharedLabel({ status: "shared", approved_at: null }, template, "en"), null);
  assert.equal(
    sharedLabel({ status: "shared", approved_at: "2026-12-13T20:30:00Z" }, template, "en"),
    "Shared with client on 14 Dec 2026",
  );
});

test("an outdated summary shows why and blocks approval until the lawyer confirms", async () => {
  const { outdatedWarning, canApprove } = await import("../src/lib/clientSummaryView.ts");
  const copy = {
    outdatedTitle: "Facts changed since this summary — re-run analysis and strategy, then regenerate",
    outdatedReasons: {
      facts_changed: "Facts changed.",
      documents_changed: "Documents changed.",
      hearing_changed: "Hearing changed.",
      analysis_newer: "Newer analysis.",
      strategy_newer: "Newer strategy.",
    },
  };
  assert.equal(outdatedWarning({ outdated: false, outdated_reasons: [] }, copy), null);
  assert.deepEqual(outdatedWarning({ outdated: true, outdated_reasons: ["facts_changed", "strategy_newer", "x"] }, copy), {
    title: copy.outdatedTitle,
    lines: ["Facts changed.", "Newer strategy."],
  });
  const base = { disabled: false, dirty: false, busy: false, outdated: false, confirmOutdated: false };
  assert.equal(canApprove(base), true);
  assert.equal(canApprove({ ...base, outdated: true }), false);
  assert.equal(canApprove({ ...base, outdated: true, confirmOutdated: true }), true);
  assert.equal(canApprove({ ...base, outdated: true, confirmOutdated: true, dirty: true }), false);
  assert.equal(canApprove({ ...base, busy: true }), false);
});
