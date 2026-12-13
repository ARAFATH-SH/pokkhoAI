"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

type LongActionButtonProps = {
  label: string;
  runningLabel: string;
  note: string;
  stillWorkingNote: string;
  errorLabel: string;
  retryLabel: string;
  endpoint: string;
  body: object;
  className?: string;
  disabled?: boolean;
  confirmMessage?: string;
  onDone?: (data: unknown) => void;
};

export function LongActionButton({
  label,
  runningLabel,
  note,
  stillWorkingNote,
  errorLabel,
  retryLabel,
  endpoint,
  body,
  className,
  disabled = false,
  confirmMessage,
  onDone,
}: LongActionButtonProps) {
  const router = useRouter();
  const [status, setStatus] = useState<"idle" | "running" | "error">("idle");
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (status !== "running") return;
    const timer = window.setInterval(() => {
      setElapsed((seconds) => seconds + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [status]);

  async function run() {
    if (confirmMessage && !window.confirm(confirmMessage)) return;
    setStatus("running");
    setElapsed(0);

    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        setStatus("error");
        return;
      }
      const data = await response.json().catch(() => null);
      router.refresh();
      onDone?.(data);
      setStatus("idle");
    } catch {
      setStatus("error");
    }
  }

  const running = status === "running";

  return (
    <div className="long-action">
      <button
        type="button"
        className={className ? `primary-button ${className}` : "primary-button"}
        onClick={run}
        disabled={running || disabled}
      >
        {running ? (
          <>
            <span className="long-action-spinner" aria-hidden="true" />
            {runningLabel}
          </>
        ) : (
          label
        )}
      </button>

      {running ? (
        <p className="long-action-note" role="status">
          {note} · {elapsed}s
          {elapsed >= 20 ? ` · ${stillWorkingNote}` : null}
        </p>
      ) : null}

      {status === "error" ? (
        <div className="long-action-error" role="alert">
          <span>{errorLabel}</span>
          <button type="button" className="outline-button small" onClick={run}>
            {retryLabel}
          </button>
        </div>
      ) : null}
    </div>
  );
}
