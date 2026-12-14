"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import type { AiCopy } from "@/components/lawyer/aiParts";
import { NumberWarning, type SummaryCopy } from "@/components/lawyer/clientSummaryParts";
import { ClientSummarySectionsForm, SummarySectionsView } from "@/components/lawyer/ClientSummarySectionsForm";
import { LongActionButton } from "@/components/ui/LongActionButton";
import type { ClientSummaryVersion } from "@/lib/api/clientSummaries";
import {
  canApprove,
  englishCheck,
  outdatedWarning,
  hasEnglish,
  numberCheckWarning,
  replyMessage,
  type ActionReply,
} from "@/lib/clientSummaryView";
import { format } from "@/lib/i18n";
import {
  fromDraft,
  isEmptySummary,
  linesToItems,
  parseSections,
  researchActions,
  toDraft,
  visibleSections,
  type SectionKey,
} from "@/lib/summarySections";

type Busy = "save" | "approve" | null;

async function postJson(endpoint: string, body: object): Promise<ActionReply> {
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = (await response.json().catch(() => null)) as ActionReply;
    return response.ok ? data : { status: "error", code: data?.code };
  } catch {
    return { status: "error" };
  }
}

/** The latest version: editable Bangla text, the English reference, and approve & share. */
export function ClientSummaryEditor({
  caseId,
  summary,
  copy,
  aiCopy,
  disabled,
}: {
  caseId: string;
  summary: ClientSummaryVersion;
  copy: SummaryCopy;
  aiCopy: AiCopy;
  disabled: boolean;
}) {
  const router = useRouter();
  // null: a summary in the old single-text format (edited as one text; regenerating gives sections).
  const [structured] = useState(() => parseSections(summary.sections_bn));
  const [initialDraft] = useState(() => (structured ? toDraft(structured) : null));
  const [title, setTitle] = useState(summary.title_bn);
  const [body, setBody] = useState(summary.body_bn);
  const [draft, setDraft] = useState(initialDraft);
  const [shareEnglish, setShareEnglish] = useState(false);
  const [confirmOutdated, setConfirmOutdated] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState("");
  const dirty =
    title !== summary.title_bn ||
    (draft && initialDraft ? JSON.stringify(draft) !== JSON.stringify(initialDraft) : body !== summary.body_bn);
  const edited = draft && structured ? fromDraft(draft, structured) : null;
  const research = draft ? researchActions(linesToItems(draft.client_actions)) : [];
  const contentOk = edited ? !isEmptySummary(edited) && research.length === 0 : body.trim().length > 0;
  const englishSections = parseSections(summary.sections_en);
  const english = hasEnglish(summary);
  const shared = summary.status === "shared";
  const aiMessages = {
    AI_PROVIDERS_UNAVAILABLE: aiCopy.providersBusy,
    AI_TOKEN_BUDGET_EXCEEDED: aiCopy.budgetExceeded,
  };

  async function run(kind: Exclude<Busy, null>, endpoint: string, payload: object, messages: Record<string, string>, fallback: string) {
    setBusy(kind);
    setError("");
    const reply = await postJson(endpoint, { caseId, summaryId: summary.id, ...payload });
    setBusy(null);
    if (reply?.status === "ok") {
      router.refresh();
      return;
    }
    setError(replyMessage(reply, messages, copy.notConfigured, fallback));
  }

  const save = () =>
    run("save", "/api/client-summaries/edit",
      edited ? { baseVersion: summary.version, titleBn: title, sectionsBn: edited }
        : { baseVersion: summary.version, titleBn: title, bodyBn: body },
      { HTTP_409: copy.stale, INVALID_INPUT: copy.saveError }, copy.saveError);
  const approve = () =>
    run("approve", "/api/client-summaries/approve", { shareEnglish: english && shareEnglish, confirmOutdated },
      { SUMMARY_OUTDATED: copy.approveOutdated, HTTP_409: copy.approveConflict, ...aiMessages }, copy.approveError);

  return (
    <>
      <NumberWarning warning={outdatedWarning(summary, copy)} />
      <NumberWarning warning={numberCheckWarning(summary.number_check, copy)} />
      {summary.number_check.regenerated ? <p className="summary-hint">{copy.regenerated}</p> : null}
      {shared ? <p className="summary-hint" role="status">{copy.editAfterShare}</p> : null}
      {!structured ? <p className="summary-warning" role="status">{copy.legacyFormat}</p> : null}

      <div className={english ? "summary-columns" : "summary-columns single"}>
        <div className="summary-column" lang="bn">
          <label className="field-label" htmlFor={`summary-title-${summary.id}`}>{copy.titleLabel}</label>
          <input
            id={`summary-title-${summary.id}`}
            className="summary-input"
            value={title}
            maxLength={300}
            disabled={disabled}
            onChange={(event) => setTitle(event.target.value)}
          />
          {draft && structured ? (
            <ClientSummarySectionsForm
              id={summary.id}
              draft={draft}
              original={structured}
              copy={copy}
              disabled={disabled}
              onChange={(key: SectionKey, value: string) => setDraft({ ...draft, [key]: value })}
            />
          ) : (
            <>
              <label className="field-label" htmlFor={`summary-body-${summary.id}`}>{copy.bodyLabel}</label>
              <textarea
                id={`summary-body-${summary.id}`}
                className="summary-input summary-textarea"
                value={body}
                maxLength={20000}
                rows={12}
                disabled={disabled}
                onChange={(event) => setBody(event.target.value)}
              />
            </>
          )}
          {research.length > 0 ? (
            <p className="form-error" role="alert">{format(copy.researchActions, { items: research.join("; ") })}</p>
          ) : null}
        </div>
        {english ? (
          <div className="summary-column summary-reference" lang="en">
            <span className="field-label">
              {copy.englishTitle} <em className="reference-chip">{copy.referenceOnly}</em>
            </span>
            <h3>{summary.title_en}</h3>
            {englishSections ? (
              <SummarySectionsView sections={visibleSections(englishSections, "en")} language="en" />
            ) : (
              <p className="summary-reference-body">{summary.body_en}</p>
            )}
            <p className="summary-hint">{copy.englishHint}</p>
            <NumberWarning warning={numberCheckWarning(englishCheck(summary.number_check.en), copy)} label={copy.englishTitle} />
          </div>
        ) : null}
      </div>

      {error ? <p className="form-error mt-3" role="alert">{error}</p> : null}
      {dirty && !disabled ? <p className="summary-hint">{copy.unsavedChanges}</p> : null}

      <div className="summary-actions">
        <button
          type="button"
          className="outline-button small"
          disabled={disabled || !dirty || busy !== null || !title.trim() || !contentOk}
          onClick={() => void save()}
        >
          {busy === "save" ? copy.saving : copy.save}
        </button>
        {!english ? (
          <LongActionButton
            label={copy.showEnglish}
            runningLabel={copy.generatingEnglish}
            note={copy.createNote}
            stillWorkingNote={copy.stillWorking}
            errorLabel={copy.englishError}
            errorMessages={aiMessages}
            retryLabel={copy.retry}
            endpoint="/api/client-summaries/english"
            body={{ caseId, summaryId: summary.id }}
            className="fit"
            disabled={disabled || busy !== null}
          />
        ) : null}
      </div>

      {!shared ? (
        <div className="summary-approve">
          <label className={english ? "" : "is-disabled"}>
            <input
              type="checkbox"
              checked={english && shareEnglish}
              disabled={disabled || !english}
              onChange={(event) => setShareEnglish(event.target.checked)}
            />
            <span>{copy.shareEnglish}</span>
          </label>
          {!english ? <small>{copy.shareEnglishDisabled}</small> : null}
          {summary.outdated ? (
            <label>
              <input
                type="checkbox"
                checked={confirmOutdated}
                disabled={disabled}
                onChange={(event) => setConfirmOutdated(event.target.checked)}
              />
              <span>{copy.confirmOutdated}</span>
            </label>
          ) : null}
          <button
            type="button"
            className="primary-button fit"
            disabled={!canApprove({ disabled, dirty, busy: busy !== null, outdated: Boolean(summary.outdated), confirmOutdated })}
            onClick={() => void approve()}
          >
            {busy === "approve" ? copy.approving : copy.approve}
          </button>
        </div>
      ) : null}
    </>
  );
}
