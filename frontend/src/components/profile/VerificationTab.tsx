import { submitVerificationAction } from "@/app/profile/actions";
import { VerificationBadges } from "@/components/profile/VerificationBadges";
import type { VerificationOverview } from "@/lib/api/profileV2";
import { formatInstant } from "@/lib/profile/availability";
import { canSubmit, shownBadges, statusTone } from "@/lib/profile/verification";
import { dictionaries, format, numberFor, type Language } from "@/lib/i18n";

type Item = VerificationOverview["items"][number];
type Copy = (typeof dictionaries)["en"]["profileV2"];

function fileSize(bytes: number, language: Language): string {
  const value = bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return numberFor(language, value);
}

function ItemCard({ item, copy, language, message }: { item: Item; copy: Copy; language: Language; message: { text: string; ok: boolean } | null }) {
  const dates = [
    [copy.submittedOn, formatInstant(item.submitted_at, language)],
    [copy.verifiedOn, formatInstant(item.verified_at, language)],
    [copy.expiresOn, formatInstant(item.expires_at, language)],
  ].filter((pair): pair is [string, string] => pair[1] !== null);
  return (
    <article className="verify-item" id={`verify-${item.item_type}`}>
      <div className="verify-item-head">
        <div>
          <h3>{copy.items[item.item_type]}</h3>
          <p className="field-hint">{copy.itemHints[item.item_type]}</p>
        </div>
        <span className={`verify-status tone-${statusTone(item.status)}`}>{copy.statuses[item.status]}</span>
      </div>
      {dates.length > 0 ? (
        <ul className="verify-dates">
          {dates.map(([template, date]) => <li key={template}>{format(template, { date })}</li>)}
        </ul>
      ) : null}
      {item.status === "rejected" && item.review_note ? (
        <p className="verify-note"><b>{copy.reviewNote}:</b> {item.review_note}</p>
      ) : null}
      {item.files.length > 0 ? (
        <div className="verify-files">
          <span className="field-label">{copy.evidenceFiles}</span>
          <ul>
            {item.files.map((file) => (
              <li key={file.id}>
                <a href={`/lawyer/verification-files/${encodeURIComponent(file.id)}`}>{file.filename}</a>
                <small>{fileSize(file.size_bytes, language)}</small>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {message ? (
        <p className={message.ok ? "success-note" : "form-error"} role={message.ok ? "status" : "alert"}>{message.text}</p>
      ) : null}
      {canSubmit(item.status) ? (
        <form action={submitVerificationAction} className="verify-upload">
          <input type="hidden" name="item_type" value={item.item_type} />
          <label className="block">
            <span className="field-label">{copy.evidenceChoose}</span>
            <input type="file" name="files" multiple required accept="application/pdf,image/png,image/jpeg" />
            <span className="field-hint">{copy.evidenceHint}</span>
          </label>
          <label className="block">
            <span className="field-label">{copy.noteForReviewer}</span>
            <textarea name="note" rows={2} maxLength={500} />
          </label>
          <button className="primary-button fit" type="submit">
            {item.status === "not_submitted" ? copy.submitEvidence : copy.resubmit}
          </button>
        </form>
      ) : null}
    </article>
  );
}

/** Verification status per item. The lawyer submits evidence; only an admin sets a status. */
export function VerificationTab({
  overview,
  language,
  result,
  now,
}: {
  overview: VerificationOverview | null;
  language: Language;
  result: { verify?: string; item?: string };
  now: Date;
}) {
  const copy = dictionaries[language].profileV2;
  if (!overview) return <section className="panel"><p className="mock-note">{copy.verificationUnavailable}</p></section>;
  const shown = shownBadges(overview, now);
  const messages: Record<string, string> = copy.verificationResults;
  const message = result.verify && result.verify in messages
    ? { text: messages[result.verify], ok: result.verify === "submitted" }
    : null;
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{copy.verificationTitle}</h2>
          <p>{copy.verificationHint}</p>
        </div>
      </div>
      <p className="conduct-notice" role="note">{copy.evidenceNeverShown}</p>
      <div className="verify-badges-block">
        <span className="field-label">{copy.badgesTitle}</span>
        {shown.badges.length || shown.verifiedLawyer ? (
          <VerificationBadges badges={shown.badges} verifiedLawyer={shown.verifiedLawyer} copy={copy} />
        ) : (
          <p className="field-hint">{copy.noBadges}</p>
        )}
        <p className="field-hint">{copy.verifiedLawyerHint}</p>
      </div>
      <div className="verify-items">
        {overview.items.map((item) => (
          <ItemCard
            key={item.item_type}
            item={item}
            copy={copy}
            language={language}
            message={result.item === item.item_type ? message : null}
          />
        ))}
      </div>
    </section>
  );
}
