import { phrasesFrom } from "@/lib/profile/conduct";
import type { Dictionary } from "@/lib/i18n";

/** The outcome of the last save, from the redirect's query parameters. */
export function SaveResult({
  result,
  phrases,
  copy,
}: {
  result: string | undefined;
  phrases: string | undefined;
  copy: Dictionary["profileV2"];
}) {
  if (!result) return null;
  if (result === "saved") return <p className="success-note" role="status">{copy.saved}</p>;
  if (result === "unchanged") return <p className="success-note" role="status">{copy.unchanged}</p>;
  const message =
    result === "conduct"
      ? copy.conductError.replace("{phrases}", phrasesFrom(phrases).map((phrase) => `“${phrase}”`).join(", "))
      : result === "invalid"
        ? copy.invalid
        : result === "NOT_CONFIGURED"
          ? copy.notConfigured
          : copy.error;
  return <p className="form-error" role="alert">{message}</p>;
}
