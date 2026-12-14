// Professional conduct: no success rates, percentages or guaranteed results in profile text (AGENTS.md rule 4).
import assert from "node:assert/strict";
import { test } from "node:test";
import { conductFindings, phrasesFrom } from "../src/lib/profile/conduct.ts";

test("flags percentages and success claims in English", () => {
  assert.deepEqual(conductFindings("95% success in cheque cases"), ["95%"]);
  assert.ok(conductFindings("A 90 percent win record").includes("90 percent"));
  for (const text of ["Guaranteed result", "We guarantee bail", "assured outcome", "Win rate is high",
    "Best success rate", "I have never lost", "We always win"]) {
    assert.ok(conductFindings(text).length > 0, text);
  }
});

test("flags percentages and success claims in Bangla (both forms of য়)", () => {
  assert.ok(conductFindings("৯৫% মামলায় জয়").includes("৯৫%"));
  assert.ok(conductFindings("৮০ শতাংশ সফল").includes("৮০ শতাংশ"));
  for (const text of ["জামিনের গ্যারান্টি", "নিশ্চিত জয়", "নিশ্চিত ফল", "শতভাগ সফল", "সাফল্যের হার বেশি",
    "জয়ের হার", "জয়ের হার", "জয়ের হার"]) {
    assert.ok(conductFindings(text).length > 0, text);
  }
});

test("a bare % is not reported again when a longer phrase holds it", () => {
  assert.deepEqual(conductFindings("100% guaranteed"), ["100%", "guaranteed"]);
  assert.deepEqual(conductFindings("% only"), ["%"]);
});

test("plain professional text passes", () => {
  for (const text of ["Cheque dishonour (NI Act s.138) since 2012", "Land disputes in Dhaka district",
    "জমি সংক্রান্ত মামলা, ২০১২ সাল থেকে", "Practising at the High Court Division"]) {
    assert.deepEqual(conductFindings(text), [], text);
  }
});

test("links, phones, emails, times and dates are not checked", () => {
  const entry = { title: "Paper on bail", link: "https://example.org/a%20b?x=100%25", venue: "Law Journal" };
  assert.deepEqual(conductFindings(entry), []);
  assert.deepEqual(conductFindings({ chamber_map_url: "https://maps.example/?q=50%25" }), []);
  assert.deepEqual(conductFindings({ public_phone: "+8801712345678", public_email: "a%b@example.com" }), []);
  assert.deepEqual(conductFindings({ slots: [{ day: "sat", start: "10:00", end: "13:00" }] }), []);
  assert.deepEqual(conductFindings("https://example.org/100%25", "link"), []);
});

test("nested profile values are checked", () => {
  const patch = { expertise: [{ tag: "Bail", description: "Guaranteed bail" }], bio_en: "Calm and careful." };
  assert.deepEqual(conductFindings(patch), ["Guaranteed"]);
});

test("backend phrases param becomes a clean list", () => {
  assert.deepEqual(phrasesFrom("95%, guaranteed ,"), ["95%", "guaranteed"]);
  assert.deepEqual(phrasesFrom(undefined), []);
});
