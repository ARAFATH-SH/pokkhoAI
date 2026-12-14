// The AI token budget banner and meters.
import assert from "node:assert/strict";
import { test } from "node:test";
import { budgetBanner, budgetMeter, formatCount } from "../src/lib/aiBudget.ts";

const budget = (state) => ({ daily_used: 0, daily_limit: 0, monthly_used: 0, monthly_limit: 0, state });

test("the banner shows only for warning or exceeded", () => {
  assert.equal(budgetBanner(budget("ok")), null);
  assert.equal(budgetBanner(budget("warning")), "warning");
  assert.equal(budgetBanner(budget("exceeded")), "exceeded");
  assert.equal(budgetBanner(budget("something-new")), null);
  assert.equal(budgetBanner(null), null);
  assert.equal(budgetBanner(undefined), null);
});

test("a limit of 0 is unlimited", () => {
  assert.deepEqual(budgetMeter(5000, 0), { unlimited: true });
});

test("the meter is a rounded percentage, capped at 100", () => {
  assert.deepEqual(budgetMeter(800, 1000), { unlimited: false, percent: 80 });
  assert.deepEqual(budgetMeter(1, 3), { unlimited: false, percent: 33 });
  assert.deepEqual(budgetMeter(2500, 1000), { unlimited: false, percent: 100 });
  assert.deepEqual(budgetMeter(-5, 1000), { unlimited: false, percent: 0 });
});

test("counts are grouped, with Bangla digits in Bangla", () => {
  assert.equal(formatCount(12345, "en"), "12,345");
  assert.match(formatCount(12345, "bn"), /^[০-৯,]+$/);
});
