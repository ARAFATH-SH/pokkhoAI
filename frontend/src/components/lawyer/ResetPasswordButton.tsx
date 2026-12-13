"use client";

import { useState } from "react";
import { LongActionButton } from "@/components/ui/LongActionButton";
import { Icon } from "@/components/Icon";
import type { ResetPasswordState } from "@/lib/api/lawyer";
import { dictionaries, type Language } from "@/lib/i18n";

/** Resets the client's password and shows the new temporary one exactly once. */
export function ResetPasswordButton({
  language,
  clientId,
}: {
  language: Language;
  clientId: string;
}) {
  const copy = dictionaries[language].clientDetail;
  const [state, setState] = useState<ResetPasswordState>(null);
  const [copied, setCopied] = useState(false);

  async function copyPassword(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="reset-password">
      <div>
        <LongActionButton
          label={copy.resetPassword}
          runningLabel={language === "bn" ? "পাসওয়ার্ড রিসেট হচ্ছে..." : "Resetting password..."}
          note={language === "bn" ? "অপেক্ষা করুন।" : "Please wait."}
          stillWorkingNote={language === "bn" ? "এখনও কাজ চলছে।" : "Still working."}
          errorLabel={copy.resetError}
          retryLabel={language === "bn" ? "আবার চেষ্টা করুন" : "Retry"}
          endpoint="/api/clients/reset-password"
          body={{ clientId }}
          className="outline-button small"
          confirmMessage={copy.resetConfirm}
          onDone={(data) => setState(data as ResetPasswordState)}
        />
      </div>
      {state?.status === "ok" ? (
        <div className="credentials" role="status">
          <div>
            <small>{copy.resetDone}</small>
            <b className="credential-value">{state.password}</b>
            <button
              type="button"
              onClick={() => copyPassword(state.password)}
              aria-label={`${copy.copy} ${copy.resetDone}`}
            >
              <Icon name="copy" size={18} />
              {copied ? copy.copied : copy.copy}
            </button>
          </div>
          <p className="reset-status">{copy.resetWarning}</p>
        </div>
      ) : null}
      {state?.status === "error" ? (
        <p className="reset-status" role="alert">
          {copy.resetError}
        </p>
      ) : null}
      {state?.status === "NOT_CONFIGURED" ? (
        <p className="reset-status" role="status">
          {copy.resetNotConfigured}
        </p>
      ) : null}
    </div>
  );
}
