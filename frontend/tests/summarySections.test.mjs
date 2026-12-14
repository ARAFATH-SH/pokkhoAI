// Structured client summary: sections render, empty ones hidden, Bangla dates, no English filler, client actions.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  SECTION_HEADINGS,
  SUMMARY_DISCLAIMER,
  chooseSections,
  formatSummaryDate,
  fromDraft,
  hasDisclaimer,
  isEmptySummary,
  linesToItems,
  parseSections,
  researchActions,
  toDraft,
  visibleSections,
} from "../src/lib/summarySections.ts";

const LATIN_WORD = /[A-Za-z]{2,}/;

const bangla = {
  case_overview: "এই মামলাটি একটি চেক ডিসঅনার বিষয়ে।",
  current_status: "",
  last_hearing: { date: "2026-12-01", summary: "আদালত জবাব দেওয়ার সময় দিয়েছে।" },
  next_hearing: { date: "2026-12-22", summary: "" },
  client_actions: ["মূল চেক নিয়ে আসুন।", "  ", "শুনানির দিন আদালতে উপস্থিত থাকুন।"],
  next_steps: [],
  law_mention: "",
  notes: "",
};

test("dates use Bangla month names and digits in Bangla, English month names in English", () => {
  assert.equal(formatSummaryDate("2026-12-22", "bn"), "২২ ডিসেম্বর ২০২৬");
  assert.equal(formatSummaryDate("2026-12-22", "en"), "22 December 2026");
  assert.equal(formatSummaryDate("2031-03-05", "bn"), "৫ মার্চ ২০৩১");
  assert.equal(formatSummaryDate(null, "bn"), "");
  assert.equal(formatSummaryDate("2026-13-01", "en"), "");
});

test("sections render in order under Bangla headings; lists are one item per line", () => {
  const shown = visibleSections(bangla, "bn");
  assert.deepEqual(shown.map((s) => s.key), ["case_overview", "last_hearing", "next_hearing", "client_actions"]);
  assert.deepEqual(shown.map((s) => s.heading), ["মামলার বিষয়", "শেষ শুনানি", "পরবর্তী শুনানি", "আপনাকে যা করতে হবে"]);
  assert.deepEqual(shown[1].lines, ["১ ডিসেম্বর ২০২৬", "আদালত জবাব দেওয়ার সময় দিয়েছে।"]);
  assert.deepEqual(shown[2].lines, ["২২ ডিসেম্বর ২০২৬", ""]);
  assert.equal(shown[3].kind, "list");
  assert.deepEqual(shown[3].lines, ["মূল চেক নিয়ে আসুন।", "শুনানির দিন আদালতে উপস্থিত থাকুন।"]);
});

test("empty sections are hidden and nothing is filled in", () => {
  assert.deepEqual(visibleSections({}, "bn"), []);
  assert.ok(isEmptySummary({ client_actions: [" "], last_hearing: { date: null, summary: "" } }));
  const keys = visibleSections({ notes: "শুধু একটি কথা।" }, "bn").map((s) => s.key);
  assert.deepEqual(keys, ["notes"]);
});

test("a Bangla summary shows no English text: headings, dates and disclaimer are all Bangla", () => {
  const rendered = visibleSections(bangla, "bn").flatMap((s) => [s.heading, ...s.lines]).join("\n");
  assert.ok(!LATIN_WORD.test(rendered), rendered);
  assert.ok(!LATIN_WORD.test(SUMMARY_DISCLAIMER.bn));
  assert.ok(!Object.values(SECTION_HEADINGS.bn).some((h) => LATIN_WORD.test(h)));
  const english = visibleSections({ case_overview: "This case is about a cheque." }, "en");
  assert.equal(english[0].heading, "About the case");
});

test("client actions that ask the client to research or collect laws are flagged", () => {
  assert.deepEqual(
    researchActions([
      "মূল চেক নিয়ে আসুন।",
      "আপনার আইনজীবীর সাথে যোগাযোগ করুন।",
      "সংশ্লিষ্ট আইন ও বিধি সংগ্রহ করুন।",
      "Research the relevant laws.",
      "Bring the original cheque.",
    ]),
    ["সংশ্লিষ্ট আইন ও বিধি সংগ্রহ করুন।", "Research the relevant laws."],
  );
});

test("the client reads the approved language's sections, else the update as written, else the old text", () => {
  const update = { language: "bn", sections: bangla, alt_body: "x", alt_language: "en", alt_sections: { notes: "Hi." } };
  assert.equal(chooseSections(update, "en").language, "en");
  assert.equal(chooseSections(update, "en").sections.notes, "Hi.");
  assert.equal(chooseSections(update, "bn").language, "bn");
  assert.equal(chooseSections({ language: "bn", sections: null }, "bn"), null); // old format: shown as written
  assert.equal(parseSections("text"), null);
  assert.ok(hasDisclaimer(`কিছু লেখা\n\n${SUMMARY_DISCLAIMER.bn}`));
  assert.ok(!hasDisclaimer("কিছু লেখা"));
});

test("the editor round-trips sections and keeps the record dates", () => {
  const draft = toDraft(bangla);
  assert.equal(draft.client_actions, "মূল চেক নিয়ে আসুন।\n  \nশুনানির দিন আদালতে উপস্থিত থাকুন।");
  const edited = fromDraft({ ...draft, next_hearing: "সাক্ষ্য নেওয়া হবে।" }, bangla);
  assert.deepEqual(edited.next_hearing, { date: "2026-12-22", summary: "সাক্ষ্য নেওয়া হবে।" });
  assert.deepEqual(edited.client_actions, ["মূল চেক নিয়ে আসুন।", "শুনানির দিন আদালতে উপস্থিত থাকুন।"]);
  assert.deepEqual(linesToItems(" a \n\n b "), ["a", "b"]);
});
