// The markup of a long-running action row, as a plain function of its state.
//
// Layout contract (tests/longActionLayout.test.mjs renders it for every state): the row always
// has the same elements in the same order, the button is the first child and is never replaced,
// the status area is always present (it only gains or loses text), and the button label is
// sized by BOTH labels, so neither the idle label, the running label, the progress text nor an
// error message can move or resize the button. The row is right-aligned and has a fixed
// minimum height (see .long-action--row in globals.css), on desktop and on mobile.
//
// It uses createElement instead of JSX so `node --test` can load and render it directly.
import { createElement as h, type ReactNode } from "react";

export type LongActionState = "idle" | "running" | "error";

export type LongActionViewProps = {
  state: LongActionState;
  label: string;
  runningLabel: string;
  /** Progress text while running, for example "This can take up to a minute · 12s". */
  progress: string;
  /** Message after a failure; empty when there is none. */
  error: string;
  retryLabel: string;
  className?: string;
  /** "row": the fixed-height, right-aligned action row (Run analysis, Build strategy). Default: inline. */
  layout?: "inline" | "row";
  disabled?: boolean;
  onRun?: () => void;
};

export function LongActionView({
  state,
  label,
  runningLabel,
  progress,
  error,
  retryLabel,
  className,
  layout = "inline",
  disabled = false,
  onRun,
}: LongActionViewProps): ReactNode {
  const running = state === "running";
  const failed = state === "error";
  const buttonClass = ["primary-button", "long-action-button", className].filter(Boolean).join(" ");
  return h(
    "div",
    { className: layout === "row" ? "long-action long-action--row" : "long-action", "data-state": state },
    // The button: always the first child, always the same element.
    h(
      "button",
      { type: "button", className: buttonClass, onClick: onRun, disabled: running || disabled, "aria-busy": running },
      h("span", { className: "long-action-spinner", "aria-hidden": "true", "data-visible": running }),
      h(
        "span",
        { className: "long-action-labels" },
        // Both labels occupy the same grid cell: the button is as wide as the longer one.
        h("span", { className: "long-action-label", "aria-hidden": running }, label),
        h("span", { className: "long-action-label", "aria-hidden": !running }, runningLabel),
      ),
    ),
    // The status area: always rendered, so text appearing never changes the row's height.
    h(
      "div",
      { className: "long-action-status", role: failed ? "alert" : "status", "aria-live": "polite" },
      running ? h("p", { className: "long-action-note" }, progress) : null,
      failed
        ? h(
            "div",
            { className: "long-action-error" },
            h("span", null, error),
            h("button", { type: "button", className: "outline-button small", onClick: onRun }, retryLabel),
          )
        : null,
    ),
  );
}
