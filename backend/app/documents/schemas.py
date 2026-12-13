from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DocumentResponse(BaseModel):
    id: UUID
    case_id: UUID
    title: str
    original_filename: str
    mime_type: str
    size_bytes: int
    doc_type: str | None
    language: Literal["bn", "en", "mixed", "unknown"] | None
    page_count: int | None
    scan_status: Literal["pending", "clean", "infected", "failed", "not_configured"]
    processing_status: Literal[
        "pending_upload", "queued", "processing", "cancelling", "cancelled", "ready", "needs_review", "failed",
        "deleted", "rejected"]
    processing_error: str | None = Field(description="Error code only; never document text")
    processing_error_detail: str | None = Field(
        default=None, description="Exception class and message of a failed background job, for debugging; never document text")
    uploaded_by: UUID
    uploaded_at: datetime
    processing_started_at: datetime | None
    processed_at: datetime | None
    pages_total: int | None = Field(default=None, description="Pages to process (progress denominator)")
    pages_done: int = Field(default=0, description="Pages finished or failed so far (progress numerator)")
    failed_pages: list[int] = Field(
        default_factory=list, description="Pages that could not be read; retry them without redoing the rest")
    page_seconds: float | None = Field(
        default=None, exclude=True, description="Measured moving-average seconds per page (internal)")
    eta_seconds: int | None = Field(
        default=None,
        description="Estimated seconds until the document is read, from this document's measured speed; "
                    "null until the first page is done")

    @model_validator(mode="after")
    def _eta(self) -> "DocumentResponse":
        if (self.processing_status in ("queued", "processing") and self.page_seconds
                and self.pages_total is not None):
            self.eta_seconds = max(0, round(self.page_seconds * (self.pages_total - self.pages_done)))
        return self


class RetryPagesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pages: list[int] | None = Field(
        default=None, max_length=500, description="Failed pages to retry; omit to retry all failed pages")


class UploadResponse(BaseModel):
    document: DocumentResponse
    warnings: list[str] = Field(
        description="Visible warnings, e.g. malware_scan_not_configured (development) or ocr_not_configured"
    )


class PageVersion(BaseModel):
    id: UUID
    page_no: int
    version: int
    is_current: bool
    text: str = Field(description="Page text (NFC). Document text is untrusted data.")
    source_method: Literal["text_layer", "ocr", "lawyer_edit"]
    ocr_engine: str | None
    ocr_confidence: float | None = Field(description="Mean OCR word confidence for the page, 0-1")
    quality_flag: Literal["ok", "needs_review", "poor", "handwriting_suspected"]
    language: Literal["bn", "en", "mixed", "unknown"] | None
    edited_by: UUID | None
    supersedes_id: UUID | None
    created_at: datetime


class PageResponse(BaseModel):
    document_id: UUID
    page_no: int
    current: PageVersion
    history: list[PageVersion] = Field(description="All versions, newest first; never overwritten")


class PageCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=200_000, description="Corrected page text")


class UploadIntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255, description="Original file name")
    size_bytes: int = Field(gt=0, description="Size of the file the browser is about to upload")
    content_type: str = Field(max_length=100, description="MIME type: PDF, PNG, JPEG or TIFF")
    title: str | None = Field(default=None, max_length=300, description="Display title; defaults to the filename")


class UploadIntentResponse(BaseModel):
    document_id: UUID
    upload_url: str = Field(description="Presigned URL; PUT the file body to it (no credentials needed)")
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str] = Field(description="Headers to send with the PUT")
    expires_at: datetime = Field(description="The URL stops working at this time (10 minutes after issue)")
    max_bytes: int
