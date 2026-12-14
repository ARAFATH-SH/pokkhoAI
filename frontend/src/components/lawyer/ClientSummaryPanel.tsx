import type { AiCopy } from "@/components/lawyer/aiParts";
import { ClientSummaryEditor } from "@/components/lawyer/ClientSummaryEditor";
import { SummaryHistory, type SummaryCopy } from "@/components/lawyer/clientSummaryParts";
import { LongActionButton } from "@/components/ui/LongActionButton";
import type { ClientSummaryVersion } from "@/lib/api/clientSummaries";
import { lastShared, sharedLabel, summaryProvenance } from "@/lib/clientSummaryView";
import { format, numberFor, type Language } from "@/lib/i18n";
import { dateTimeLabel } from "@/lib/provenance";

/** The lawyer's client summary: create a Bangla draft, edit, check, approve and share it. */
export function ClientSummaryPanel({
  caseId,
  versions,
  language,
  copy,
  aiCopy,
  locked,
  demo,
}: {
  caseId: string;
  versions: ClientSummaryVersion[];
  language: Language;
  copy: SummaryCopy;
  aiCopy: AiCopy;
  locked: boolean;
  demo: boolean;
}) {
  const disabled = locked || demo;
  const latest = versions[0] ?? null;
  const shared = lastShared(versions);
  const sharedText = shared ? sharedLabel(shared, copy.sharedOn, language) : null;

  return (
    <div className="panel col-span-full">
      <div className="panel-head">
        <div>
          <h2>{copy.title}</h2>
          <p>{copy.subtitle}</p>
        </div>
        {latest ? (
          <span className="count-chip">{format(copy.version, { number: numberFor(language, latest.version) })}</span>
        ) : null}
      </div>
      {demo ? <p className="mt-3 text-[10px] text-[color:var(--color-muted)]">{aiCopy.demoOnly}</p> : null}

      {latest ? (
        <>
          <p className="summary-meta-line">
            <span className={latest.status === "shared" ? "approved-badge" : "draft-badge"}>
              {copy.status[latest.status]}
            </span>
            <span>{copy.origin[latest.origin]}</span>
            <span>{dateTimeLabel(latest.created_at, language)}</span>
            {summaryProvenance(latest.analysis_version, latest.strategy_version, copy, language) ? (
              <span>{summaryProvenance(latest.analysis_version, latest.strategy_version, copy, language)}</span>
            ) : null}
          </p>
          {sharedText ? (
            <p className="success-note mt-3" role="status">
              {shared && shared.id !== latest.id
                ? `${sharedText} (${format(copy.version, { number: numberFor(language, shared.version) })})`
                : sharedText}
              {shared?.share_english ? ` · ${copy.sharedEnglish}` : ""}
            </p>
          ) : null}
          {shared && shared.id !== latest.id ? <p className="summary-hint">{copy.keepsApproved}</p> : null}
          <p className="summary-hint">{copy.draftNotice}</p>
          <ClientSummaryEditor
            key={latest.id}
            caseId={caseId}
            summary={latest}
            copy={copy}
            aiCopy={aiCopy}
            disabled={disabled}
          />
          <SummaryHistory versions={versions} language={language} copy={copy} />
        </>
      ) : (
        <p className="mt-4 text-[10px] text-[color:var(--color-muted)]">{copy.none}</p>
      )}

      <div className="mt-4">
        <LongActionButton
          label={copy.create}
          runningLabel={copy.creating}
          note={copy.createNote}
          stillWorkingNote={copy.stillWorking}
          errorLabel={copy.createError}
          errorMessages={{
            AI_PROVIDERS_UNAVAILABLE: aiCopy.providersBusy,
            AI_TOKEN_BUDGET_EXCEEDED: aiCopy.budgetExceeded,
            HTTP_409: copy.noAnalysis,
          }}
          retryLabel={copy.retry}
          endpoint="/api/client-summaries/create"
          body={{ caseId }}
          className="fit"
          layout="row"
          disabled={disabled}
        />
      </div>
    </div>
  );
}
