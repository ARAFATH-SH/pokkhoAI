import Link from "next/link";
import { reviewVerificationAction } from "@/app/admin/actions";
import type { EvidenceFile, QueueFilter, QueueItem } from "@/lib/api/adminVerifications";
import { formatInstant } from "@/lib/profile/availability";
import { dictionaries, format, numberFor, type Language } from "@/lib/i18n";

/** One submission: who, what, when, its evidence (on request), the review form while pending, revoke once verified. */
export function QueueRow({
  item,
  filter,
  files,
  language,
}: {
  item: QueueItem;
  filter: QueueFilter;
  /** Loaded only for the expanded row; null when it could not be loaded. */
  files: EvidenceFile[] | null | undefined;
  language: Language;
}) {
  const copy = dictionaries[language].admin;
  const items = dictionaries[language].profileV2.items;
  const dates = [
    [copy.submitted, formatInstant(item.submitted_at, language)],
    [copy.reviewed, formatInstant(item.reviewed_at, language)],
    [copy.expires, formatInstant(item.expires_at, language)],
  ].filter((pair): pair is [string, string] => pair[1] !== null);
  const showHref = `/admin/verifications?${new URLSearchParams({ status: filter, show: item.id }).toString()}#review-${item.id}`;

  return (
    <li className="queue-row" id={`review-${item.id}`}>
      <div className="queue-row-head">
        <div>
          <b>{item.full_name}</b>
          <small>{item.email}</small>
        </div>
        <span className={`verify-status tone-${item.status === "verified" ? "good" : item.status === "pending" ? "waiting" : "problem"}`}>
          {copy.statuses[item.status]}
        </span>
      </div>
      <p className="queue-item-type">{items[item.item_type]}</p>
      <ul className="verify-dates">
        {dates.map(([template, date]) => <li key={template}>{format(template, { date })}</li>)}
        <li>{format(copy.fileCount, { count: numberFor(language, item.file_count) })}</li>
      </ul>
      {item.review_note ? <p className="verify-note">{item.review_note}</p> : null}
      {files === undefined ? (
        <Link className="outline-button small" href={showHref} scroll={false}>{copy.viewFiles}</Link>
      ) : files && files.length ? (
        <ul className="verify-files-list">
          {files.map((file) => (
            <li key={file.id}>
              <a href={`/admin/verifications/${encodeURIComponent(item.id)}/files/${encodeURIComponent(file.id)}`}>
                {file.filename}
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="field-hint">{copy.noFiles}</p>
      )}
      {item.status === "pending" ? (
        <form action={reviewVerificationAction} className="queue-review">
          <input type="hidden" name="verification_id" value={item.id} />
          <input type="hidden" name="status" value={filter} />
          <label className="block">
            <span className="field-label">{copy.note}</span>
            <textarea name="note" rows={2} maxLength={500} />
            <span className="field-hint">{copy.noteHint}</span>
          </label>
          <div className="confirm-actions">
            <button className="outline-button" type="submit" name="decision" value="rejected">{copy.reject}</button>
            <button className="primary-button fit" type="submit" name="decision" value="verified">{copy.approve}</button>
          </div>
        </form>
      ) : item.status === "verified" ? (
        <form action={reviewVerificationAction} className="queue-review">
          <input type="hidden" name="verification_id" value={item.id} />
          <input type="hidden" name="status" value={filter} />
          <label className="block">
            <span className="field-label">{copy.note}</span>
            <textarea name="note" rows={2} maxLength={500} required />
            <span className="field-hint">{copy.revokeHint}</span>
          </label>
          <div className="confirm-actions">
            <button className="outline-button" type="submit" name="decision" value="revoked">{copy.revoke}</button>
          </div>
        </form>
      ) : null}
    </li>
  );
}
