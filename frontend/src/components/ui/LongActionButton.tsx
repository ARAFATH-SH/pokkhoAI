"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { LongActionView, type LongActionState } from "@/components/ui/longActionView";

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
  layout?: "inline" | "row";
  disabled?: boolean;
  confirmMessage?: string;
  /** Messages for backend error codes, for example AI_PROVIDERS_UNAVAILABLE; others use errorLabel. */
  errorMessages?: Record<string, string>;
  onDone?: (data: unknown) => void;
};

type ActionReply = { status?: string; code?: string } | null;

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
  layout,
  disabled = false,
  confirmMessage,
  errorMessages,
  onDone,
}: LongActionButtonProps) {
  const router = useRouter();
  const [status, setStatus] = useState<LongActionState>("idle");
  const [errorText, setErrorText] = useState("");
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (status !== "running") return;
    const timer = window.setInterval(() => {
      setElapsed((seconds) => seconds + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [status]);

  function fail(code?: string) {
    setErrorText((code && errorMessages?.[code]) || errorLabel);
    setStatus("error");
  }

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
      const data = (await response.json().catch(() => null)) as ActionReply;
      // The routes answer 200 with {status: "error" | "NOT_CONFIGURED"} when the backend refused.
      if (!response.ok || data?.status === "error" || data?.status === "NOT_CONFIGURED") {
        fail(data?.code);
        return;
      }
      router.refresh();
      onDone?.(data);
      setStatus("idle");
    } catch {
      fail();
    }
  }

  return (
    <LongActionView
      state={status}
      label={label}
      runningLabel={runningLabel}
      progress={`${note} · ${elapsed}s${elapsed >= 20 ? ` · ${stillWorkingNote}` : ""}`}
      error={errorText || errorLabel}
      retryLabel={retryLabel}
      className={className}
      layout={layout}
      disabled={disabled}
      onRun={run}
    />
  );
}
