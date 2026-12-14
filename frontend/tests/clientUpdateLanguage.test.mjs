// Which text and PDF a client sees for a published update, by the client's language.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chooseUpdateText, pdfLanguageParam } from "../src/lib/clientUpdateLanguage.ts";

const bangla = { title: "শিরোনাম", body: "বাংলা লেখা" };
const withEnglish = { ...bangla, alt_title: "Title", alt_body: "English text", alt_language: "en" };

test("an English client reads the approved English text and gets the English PDF", () => {
  assert.deepEqual(chooseUpdateText(withEnglish, "en"), {
    title: "Title",
    body: "English text",
    pdfLanguage: "en",
  });
});

test("a Bangla client always reads the Bangla text and the Bangla PDF", () => {
  assert.deepEqual(chooseUpdateText(withEnglish, "bn"), { ...bangla, pdfLanguage: "bn" });
});

test("without approved English, an English client reads the text as written (PDF labels in the UI language)", () => {
  assert.deepEqual(chooseUpdateText(bangla, "en"), { ...bangla, pdfLanguage: "en" });
  assert.deepEqual(chooseUpdateText({ ...bangla, alt_title: null, alt_body: null, alt_language: null }, "en"), {
    ...bangla,
    pdfLanguage: "en",
  });
  assert.deepEqual(chooseUpdateText({ ...withEnglish, alt_body: "  " }, "en"), { ...bangla, pdfLanguage: "en" });
});

test("a missing English title falls back to the main title", () => {
  assert.equal(chooseUpdateText({ ...withEnglish, alt_title: "" }, "en").title, "শিরোনাম");
});

test("the PDF language parameter accepts only en or bn", () => {
  assert.equal(pdfLanguageParam("en"), "en");
  assert.equal(pdfLanguageParam("bn"), "bn");
  assert.equal(pdfLanguageParam("fr"), null);
  assert.equal(pdfLanguageParam(null), null);
});
