// Rule 8: a client page renders only what the lawyer shows; hidden (null) and empty sections are skipped.
import assert from "node:assert/strict";
import { test } from "node:test";
import { bioFor, safeLink, shownSections } from "../src/lib/profile/clientSections.ts";

const hidden = {
  designation: null, firm: null, location_district: null, location_city: null, languages: null, languages_other: null,
  phone: null, email: null, bar_association: null, bar_enrollment_no: null, enrollment_date: null,
  hcd_enrollment_date: null, ad_enrollment_date: null, years_experience: null, bio_bn: null, bio_en: null,
  practice_areas: null, practice_areas_other: null, court_practice: null, court_practice_other: null, courts: null,
  education: null, experience: null, memberships: null, expertise: null, notable_cases: null,
  specializations_summary: null, achievements: null, availability: null, office_address: null, chamber_district: null,
  chamber_map_url: null, chamber_phone: null, badges: [], verified_lawyer: false,
};

test("a profile with everything hidden renders no sections", () => {
  assert.deepEqual(shownSections(hidden), []);
});

test("only non-null, non-empty sections render, in display order", () => {
  const profile = {
    ...hidden,
    firm: "Rahman Chambers",
    practice_areas: ["criminal"],
    phone: "+8801712345678",
    education: [],
    availability: { timezone: "Asia/Dhaka", slots: [], notes: null, unavailable: [] },
    bio_en: "   ",
    years_experience: 0,
  };
  assert.deepEqual(shownSections(profile), ["firm", "phone", "years_experience", "practice_areas"]);
});

test("grouped sections show when any of their parts is filled", () => {
  assert.deepEqual(shownSections({ ...hidden, enrollment_date: "2010-05-01" }), ["enrollment"]);
  assert.deepEqual(shownSections({ ...hidden, courts: ["Dhaka District Court"] }), ["court_practice"]);
  assert.deepEqual(shownSections({ ...hidden, chamber_phone: "+88029876543" }), ["chamber"]);
  assert.deepEqual(
    shownSections({ ...hidden, availability: { slots: [{ day: "sat", start: "10:00", end: "12:00" }] } }),
    ["availability"],
  );
  assert.deepEqual(shownSections({ ...hidden, badges: ["identity"] }), ["badges"]);
});

test("bio prefers the reader's language and labels the fallback", () => {
  assert.deepEqual(bioFor({ bio_bn: "বাংলা", bio_en: "English" }, "bn"), { text: "বাংলা", language: "bn" });
  assert.deepEqual(bioFor({ bio_bn: null, bio_en: "English" }, "bn"), { text: "English", language: "en" });
  assert.equal(bioFor({ bio_bn: null, bio_en: null }, "en"), null);
});

test("only http(s) links are rendered as links", () => {
  assert.equal(safeLink("https://maps.example/x"), "https://maps.example/x");
  assert.equal(safeLink("javascript:alert(1)"), null);
  assert.equal(safeLink(null), null);
});
