// Run analysis / Build strategy must not jump when clicked: the button is the same element, in the
// same place, at the same size in every state, and the status text only fills reserved room.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { LongActionView } from "../src/components/ui/longActionView.ts";

const base = {
  label: "Run analysis",
  runningLabel: "Running analysis...",
  progress: "This can take up to a minute · 12s",
  error: "AI providers are busy or the daily limit is reached. Try again later.",
  retryLabel: "Retry",
  className: "fit",
  layout: "row",
};
const render = (state) => renderToStaticMarkup(createElement(LongActionView, { ...base, state }));

const STATE_ATTRIBUTES = /\s(aria-hidden|aria-busy|data-visible|data-state)="[^"]*"|\sdisabled=""/g;

function parts(html) {
  const button = html.match(/<button[^>]*long-action-button[\s\S]*?<\/button>/)?.[0];
  const status = html.match(/<div class="long-action-status"[\s\S]*<\/div><\/div>$/)?.[0]
    ?? html.match(/<div class="long-action-status"[\s\S]*?<\/div>(?=<\/div>$)/)?.[0];
  return { button, status };
}

test("the button is the first child of a right-aligned row in every state", () => {
  for (const state of ["idle", "running", "error"]) {
    const html = render(state);
    assert.match(html, /^<div class="long-action long-action--row" data-state="/, state);
    assert.ok(html.indexOf("<button") < html.indexOf("long-action-status"), `${state}: button comes first`);
  }
});

test("the button's DOM is identical across states except its state attributes", () => {
  const [idle, running, error] = ["idle", "running", "error"].map((state) =>
    parts(render(state)).button.replace(STATE_ATTRIBUTES, ""),
  );
  assert.equal(running, idle);
  assert.equal(error, idle);
});

test("both labels are always in the button, so it is as wide as the longer one", () => {
  for (const state of ["idle", "running", "error"]) {
    const { button } = parts(render(state));
    assert.ok(button.includes(base.label), `${state}: idle label present`);
    assert.ok(button.includes(base.runningLabel), `${state}: running label present`);
  }
});

test("the status area exists in every state and only gains text", () => {
  const idle = render("idle");
  const running = render("running");
  const error = render("error");
  for (const html of [idle, running, error]) assert.match(html, /<div class="long-action-status"/);
  assert.doesNotMatch(idle, /long-action-note|long-action-error/);
  assert.match(running, /long-action-note[^>]*>This can take up to a minute · 12s</);
  assert.match(error, /long-action-error/);
  assert.ok(error.includes(base.error) && error.includes(base.retryLabel));
  // Same number of top-level children (button + status) before and after.
  for (const html of [idle, running, error]) {
    assert.equal((html.match(/<div class="long-action-status"/g) ?? []).length, 1);
    assert.equal((html.match(/long-action-button/g) ?? []).length, 1);
  }
});

test("the running button is disabled but never removed", () => {
  assert.match(parts(render("running")).button, /disabled=""/);
  assert.doesNotMatch(parts(render("idle")).button, /disabled=""/);
});

test("CSS keeps the row a fixed height, right-aligned, with room reserved for the status (desktop and mobile)", () => {
  const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8");
  const rule = (selector) => css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`))?.[1] ?? "";
  const row = rule(".long-action--row");
  assert.match(row, /flex-direction:\s*row-reverse/); // button on the right
  assert.match(row, /min-height:\s*64px/); // fixed-height action row
  assert.match(row, /width:\s*100%/);
  assert.match(rule(".long-action--row .long-action-status"), /min-height:\s*4\.5em/); // reserved status room
  assert.match(rule(".long-action-label[aria-hidden=\"true\"]"), /visibility:\s*hidden/); // keeps its size
  assert.match(rule(".long-action-label"), /grid-area:\s*1 \/ 1/); // labels share one cell
  const mobile = css.match(/@media \(max-width: 560px\) \{\s*\.long-action--row \{([^}]*)\}/)?.[1] ?? "";
  assert.match(mobile, /flex-direction:\s*column/);
  assert.match(mobile, /align-items:\s*flex-end/); // still right-aligned on mobile
});
