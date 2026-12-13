from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["party", "date", "place", "act_or_omission", "document", "relief_sought", "other"]
StatementType = Literal["document_says", "lawyer_entered", "ai_inference", "assumption"]
FactStatus = Literal["undisputed", "disputed", "needs_clarification", "verified_record"]
ReviewStatus = Literal["draft", "lawyer_reviewed", "lawyer_rejected"]


class FactAttributes(BaseModel):
    """Structured fields; all optional. Dates are ISO YYYY-MM-DD as written in the source."""

    model_config = ConfigDict(extra="forbid")

    party_name: str | None = Field(default=None, max_length=300)
    party_role: str | None = Field(default=None, max_length=100)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_certainty: Literal["exact", "approximate", "range", "unknown"] | None = None
    place: str | None = Field(default=None, max_length=300)
    amount: str | None = Field(default=None, max_length=100)


# ------------------------------------------------------------- model output (strict)
class ExtractedSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    page_no: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=500, description="Exact text copied from the page")


class ExtractedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    statement: str = Field(min_length=1, max_length=1000)
    statement_type: Literal["document_says", "ai_inference", "assumption"]
    attributes: FactAttributes
    sources: list[ExtractedSource] = Field(max_length=5)

    @model_validator(mode="after")
    def document_says_needs_source(self) -> "ExtractedFact":
        if self.statement_type == "document_says" and not self.sources:
            raise ValueError("document_says facts need at least one source quote")
        return self


class ExtractionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: list[ExtractedFact] = Field(max_length=100)


# ------------------------------------------------------------- API
class FactSourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    page_no: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=2000, description="Exact text on the current page version")


class FactSourceOut(BaseModel):
    id: UUID
    source_kind: Literal["document_page", "lawyer_note"]
    document_id: UUID | None
    page_id: UUID | None = Field(description="The page version the quote was checked against")
    page_no: int | None
    quote: str | None
    quote_check: Literal["passed", "failed", "not_applicable"]
    quote_start: int | None = Field(default=None, description="Offset of the exact quote in the page text")
    quote_end: int | None = Field(default=None, description="End offset (exclusive) of the exact quote")
    quote_match: Literal["exact", "normalized"] | None = Field(
        default=None, description="How the quote was found; null when it was not found (unverified)")


class FactOut(BaseModel):
    id: UUID
    lineage_id: UUID
    version: int
    supersedes_id: UUID | None
    is_current: bool
    category: Category
    statement: str
    attributes: dict
    statement_type: StatementType
    origin: Literal["ai", "ai_mock", "lawyer"]
    fact_status: FactStatus
    source_check: Literal["passed", "failed", "not_applicable"]
    review_status: ReviewStatus
    review_note: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    extraction_run_id: UUID | None
    created_by: UUID
    created_at: datetime
    usable_in_analysis: bool = Field(description="lawyer_entered or lawyer-confirmed, current, not rejected")
    source_document_deleted: bool = Field(
        default=False, description="A source document was deleted; the fact is kept so past analyses stay explainable")
    from_cancelled_extraction: bool = Field(
        default=False, description="A draft found by an extraction that was cancelled; kept for review")
    sources: list[FactSourceOut]


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[UUID] | None = Field(
        default=None, max_length=50, description="Documents to read; omit for all processed documents"
    )
    replace_drafts: bool = Field(
        default=False,
        description=(
            "Explicit re-extraction: re-reads the selected documents even if already extracted and, once "
            "the new facts are ready, rejects only those documents' unconfirmed AI drafts (reason "
            "'superseded by re-extraction'). Confirmed and edited facts are kept and not repeated."
        ),
    )


class ExtractionResponse(BaseModel):
    run_id: UUID
    status: Literal["running", "paused_quota", "cancelled", "succeeded", "partial", "extraction_failed"] = Field(
        description="running: the worker is still reading the document (poll GET /facts/by-document); "
                    "partial: some chunks failed, the rest were stored")
    provider: str
    model: str | None
    attempts: int
    pages_read: int
    facts_created: int
    source_check_failed: int
    facts_skipped_duplicates: int = Field(default=0, description="Facts skipped as duplicates of existing ones")
    documents_extracted: int = Field(default=0, description="Documents read by this call")
    documents_already_extracted: int = Field(default=0, description="Selected documents skipped: already extracted")
    drafts_replaced: int = Field(default=0, description="Drafts rejected by an explicit re-extraction")
    facts: list[FactOut]


class FactCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    statement: str = Field(min_length=1, max_length=4000)
    statement_type: Literal["lawyer_entered", "assumption"] = "lawyer_entered"
    attributes: FactAttributes = Field(default_factory=FactAttributes)
    fact_status: FactStatus = "undisputed"
    sources: list[FactSourceIn] = Field(default_factory=list, max_length=10)


class FactEditRequest(BaseModel):
    """Any change creates a new version. Changing the statement or sources makes it lawyer_entered."""

    model_config = ConfigDict(extra="forbid")

    category: Category | None = None
    statement: str | None = Field(default=None, min_length=1, max_length=4000)
    statement_type: Literal["lawyer_entered", "assumption"] | None = None
    attributes: FactAttributes | None = None
    fact_status: FactStatus | None = None
    sources: list[FactSourceIn] | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def at_least_one_change(self) -> "FactEditRequest":
        if not self.model_fields_set:
            raise ValueError("No changes given")
        return self


class FactReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=2000)


class FactRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=2000, description="Why the fact is rejected")


class ConfirmedFactSet(BaseModel):
    case_id: UUID
    fact_set_hash: str = Field(description="SHA-256 over the sorted fact version IDs; analysis records it")
    facts: list[FactOut]


class FactCounts(BaseModel):
    total: int
    draft: int
    confirmed: int
    rejected: int
    verified: int = Field(description="Facts whose quotes were all verified in code")


class DocumentExtractionInfo(BaseModel):
    state: Literal["none", "running", "paused_quota", "cancelling", "cancelled", "done", "partial", "outdated"] = Field(
        description="running: in progress (see chunks_done/chunks_total); done: extracted for the current "
                    "page versions; paused_quota: the AI limit was reached, progress is kept and the extraction "
                    "resumes by itself at resume_at; cancelling: asked to stop, finishing the current chunk; cancelled: stopped, "
                    "the facts found so far are kept as drafts (Resume or Restart); partial: some chunks failed (re-extract to retry); outdated: the "
                    "document has a newer version (OCR correction) since the last extraction")
    chunks_done: int = 0
    chunks_total: int = 0
    failed_chunks: list[int] = Field(default_factory=list)
    pages_done: int = Field(default=0, description="Pages already read by the extraction")
    pages_total: int = Field(default=0, description="Pages the extraction will read")
    resume_at: datetime | None = Field(default=None, description="When a paused extraction is retried")
    extracted_at: datetime | None
    provider: str | None
    model: str | None
    facts_created: int
    facts_skipped: int


class FactDocumentInfo(BaseModel):
    id: UUID
    title: str
    filename: str
    uploaded_at: datetime
    page_count: int | None
    processing_status: str
    ready: bool = Field(description="Has processed page text, so it can be extracted")
    deleted: bool = Field(default=False, description="Deleted document kept visible only for its confirmed facts")


class DocumentFactGroup(BaseModel):
    document: FactDocumentInfo
    extraction: DocumentExtractionInfo
    counts: FactCounts
    facts: list[FactOut] = Field(description="Sorted by page, then position on the page")


class LawyerFactGroup(BaseModel):
    counts: FactCounts
    facts: list[FactOut]


class FactsByDocument(BaseModel):
    case_id: UUID
    documents: list[DocumentFactGroup]
    lawyer_entered: LawyerFactGroup = Field(description="Facts with no source document (manual entries)")


class BulkConfirmResponse(BaseModel):
    document_id: UUID
    confirmed: int
    fact_ids: list[UUID]
