// Verification badges: only verified, unexpired items; "Verified lawyer" needs bar enrollment AND identity.
import assert from "node:assert/strict";
import { test } from "node:test";
import { canSubmit, checkEvidence, hasBadge, shownBadges, verifiedLawyerFrom } from "../src/lib/profile/verification.ts";

const now = new Date("2026-12-14T06:00:00Z");
const item = (item_type, status, expires_at = "2027-12-01T00:00:00Z") => ({ item_type, status, expires_at });

test("verified lawyer only with both bar enrollment and identity", () => {
  assert.equal(verifiedLawyerFrom(["bar_enrollment", "identity"]), true);
  assert.equal(verifiedLawyerFrom(["bar_enrollment"]), false);
  assert.equal(verifiedLawyerFrom(["identity", "credentials", "chamber"]), false);
});

test("an expired or unverified item shows no badge", () => {
  assert.equal(hasBadge(item("identity", "verified", "2026-12-01T00:00:00Z"), now), false);
  assert.equal(hasBadge(item("identity", "expired"), now), false);
  assert.equal(hasBadge(item("identity", "pending"), now), false);
  assert.equal(hasBadge(item("identity", "rejected"), now), false);
  assert.equal(hasBadge(item("identity", "verified"), now), true);
});

test("shown badges need a verified, unexpired item and the backend flag", () => {
  const overview = {
    badges: ["bar_enrollment", "identity"],
    verified_lawyer: true,
    items: [item("bar_enrollment", "verified"), item("identity", "verified", "2026-12-01T00:00:00Z")],
  };
  assert.deepEqual(shownBadges(overview, now), { badges: ["bar_enrollment"], verifiedLawyer: false });
  const valid = { ...overview, items: [item("bar_enrollment", "verified"), item("identity", "verified")] };
  assert.deepEqual(shownBadges(valid, now), { badges: ["bar_enrollment", "identity"], verifiedLawyer: true });
  assert.deepEqual(shownBadges({ ...valid, verified_lawyer: false }, now).verifiedLawyer, false);
});

test("client view (no items) trusts the backend badge list but still needs both for verified lawyer", () => {
  assert.deepEqual(shownBadges({ badges: ["identity", "chamber"], verified_lawyer: true }, now), {
    badges: ["identity", "chamber"],
    verifiedLawyer: false,
  });
  assert.deepEqual(shownBadges({ badges: [], verified_lawyer: false }, now), { badges: [], verifiedLawyer: false });
});

test("evidence can be submitted only when nothing is waiting or valid", () => {
  assert.deepEqual(
    ["not_submitted", "pending", "verified", "rejected", "expired"].map(canSubmit),
    [true, false, false, true, true],
  );
});

test("evidence files: 1-5 PDF/PNG/JPEG files up to 10 MB", () => {
  const pdf = { size: 1000, type: "application/pdf" };
  assert.equal(checkEvidence([pdf]), "ok");
  assert.equal(checkEvidence([]), "count");
  assert.equal(checkEvidence(Array(6).fill(pdf)), "count");
  assert.equal(checkEvidence([{ size: 11 * 1024 * 1024, type: "application/pdf" }]), "too_large");
  assert.equal(checkEvidence([{ size: 10, type: "image/webp" }]), "wrong_type");
});
