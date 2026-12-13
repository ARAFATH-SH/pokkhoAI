"use client";

import { startTransition, useActionState, useEffect, useState, type ReactNode } from "react";
import type { LoginState } from "@/lib/session";

export type LoginAction = (state: LoginState, formData: FormData) => Promise<LoginState>;
type LoginFailure = NonNullable<LoginState>["status"];

export function MockLoginForm({
  action,
  notices,
  wakingText,
  children,
}: {
  action: LoginAction;
  notices: Record<LoginFailure, string>;
  wakingText: string;
  children: ReactNode;
}) {
  const [state, formAction, isPending] = useActionState(action, null);
  const [errorDismissed, setErrorDismissed] = useState(false);
  const [waking, setWaking] = useState(false);

  useEffect(() => {
    if (!isPending) return;
    const timer = window.setTimeout(() => setWaking(true), 4000);
    return () => window.clearTimeout(timer);
  }, [isPending]);

  const showError = state !== null && !errorDismissed;

  return (
    <form
      className={showError ? "login-form has-error" : "login-form"}
      data-pending={isPending}
      onSubmit={(event) => {
        event.preventDefault();
        setErrorDismissed(false);
        setWaking(false);
        startTransition(() => {
          formAction(new FormData(event.currentTarget));
        });
      }}
      onInput={() => setErrorDismissed(true)}
    >
      {waking ? (
        <p className="server-waking" role="status">
          <span className="long-action-spinner" aria-hidden="true" />
          {wakingText}
        </p>
      ) : null}
      {showError && state ? (
        <p className="form-error" role="alert">
          {notices[state.status]}
        </p>
      ) : null}
      {children}
    </form>
  );
}
