// The profile form sends only changed fields; lists replace the stored list; empty text clears (null).
import assert from "node:assert/strict";
import { test } from "node:test";
import { changedOnly, sectionPatch } from "../src/lib/profile/formPatch.ts";
import { parseEntries } from "../src/lib/profile/entrySpecs.ts";
import { formatTime, slotsByDay, upcomingUnavailable } from "../src/lib/profile/availability.ts";

function form(entries) {
  const data = new FormData();
  for (const [key, value] of entries) data.append(key, value);
  return data;
}

test("repeatable entries: blank rows dropped, required fields enforced, years parsed", () => {
  assert.deepEqual(parseEntries("education", JSON.stringify([
    { degree: "llb", university: "University of Dhaka", year: "2009" },
    { degree: "llb", university: "", year: "" },
  ])), [{ degree: "llb", degree_other: null, university: "University of Dhaka", year: 2009 }]);
  assert.equal(parseEntries("education", JSON.stringify([{ degree: "other", university: "X" }])), null);
  assert.equal(parseEntries("experience", JSON.stringify([{ organization: "A", role: "", from_year: "2010" }])), null);
  assert.equal(parseEntries("education", "not json"), null);
});

test("only changed fields are sent", () => {
  const current = { bar_association: "Dhaka Bar", courts: ["A"], education: [], years_experience: 5, enrollment_date: null };
  const patch = sectionPatch("professional", form([
    ["bar_association", "Dhaka Bar"], ["courts", "A\nB\nA"], ["years_experience", "5"],
    ["education", "[]"], ["experience", "[]"], ["memberships", "[]"],
  ]), false);
  const changed = changedOnly(patch, current);
  assert.deepEqual(changed.courts, ["A", "B"]);
  assert.equal("bar_association" in changed, false);
  assert.equal("years_experience" in changed, false);
});

test("manual years are not sent when an enrollment date is given", () => {
  const patch = sectionPatch("professional", form([["enrollment_date", "2012-03-01"], ["years_experience", "3"]]), false);
  assert.equal("years_experience" in patch, false);
});

test("organization name is sent only when the backend allows editing it", () => {
  const data = form([["full_name", "A. Rahman"], ["organization_name", "New Org"]]);
  assert.equal("organization_name" in sectionPatch("basic", data, false), false);
  assert.equal(sectionPatch("basic", data, true).organization_name, "New Org");
  assert.equal(sectionPatch("basic", form([["full_name", "  "]]), true), null);
});

test("visibility keeps only known section keys", () => {
  const patch = sectionPatch("visibility", form([["client_visible_fields", "photo"], ["client_visible_fields", "win_rate"]]), false);
  assert.deepEqual(patch, { client_visible_fields: ["photo"] });
});

test("availability is grouped Saturday first and shown in Dhaka time words", () => {
  const groups = slotsByDay([
    { day: "mon", start: "15:00", end: "17:00" },
    { day: "sat", start: "10:00", end: "12:00" },
    { day: "mon", start: "09:00", end: "11:00" },
  ]);
  assert.deepEqual(groups.map((group) => group.day), ["sat", "mon"]);
  assert.deepEqual(groups[1].slots.map((slot) => slot.start), ["09:00", "15:00"]);
  assert.equal(formatTime("14:30", "en"), "2:30 PM");
  assert.equal(formatTime("00:05", "en"), "12:05 AM");
  assert.ok(formatTime("14:30", "bn").startsWith("২:৩০"));
  assert.deepEqual(
    upcomingUnavailable([{ from: "2026-12-01", to: "2026-12-10" }, { from: "2026-12-20", to: "2026-12-22" }], "2026-12-14"),
    [{ from: "2026-12-20", to: "2026-12-22" }],
  );
});
