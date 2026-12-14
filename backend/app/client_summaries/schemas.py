from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.client_summaries.sections import SummarySections


class NumberCheck(BaseModel):
    ok: bool | None = Field(default=None, description="Every number in the text appears in the structured input")
    unmatched_numbers: list[str] = Field(default_factory=list, description="Numbers not found in the input")
    forbidden: list[str] = Field(default_factory=list, description="Prediction or percentage wording found")
    regenerated: bool = Field(default=False, description="The first answer failed the check and was regenerated once")
    en: dict | None = Field(default=None, description="The same check for the English text, when generated")


class ClientSummaryOut(BaseModel):
    id: UUID
    case_id: UUID
    version: int
    supersedes_id: UUID | None
    status: Literal["draft", "shared"] = Field(description="draft: never visible to the client (Rule 8)")
    title_bn: str
    body_bn: str = Field(description="The summary as plain text (built from sections_bn when present)")
    sections_bn: SummarySections | None = Field(
        default=None, description="Structured Bangla sections; null for a summary in the old single-text format "
                                  "(show it as written and suggest regenerating)")
    sections_en: SummarySections | None = Field(default=None, description="Structured English sections, if generated")
    title_en: str | None = Field(description="English text, generated only on request from the same input")
    body_en: str | None
    origin: Literal["ai", "lawyer_edit"]
    provider: str | None
    model: str | None
    en_provider: str | None
    en_model: str | None
    number_check: NumberCheck
    input: dict = Field(description="The structured input the model saw (no documents, no statute text)")
    analysis_id: UUID
    analysis_version: int | None
    strategy_tree_id: UUID | None
    strategy_version: int | None
    hearing_id: UUID | None
    hearing_update_id: UUID | None
    share_english: bool
    approved_by: UUID | None
    approved_at: datetime | None
    client_update_id: UUID | None
    created_by: UUID
    created_at: datetime
    review_status: Literal["draft"] = Field(default="draft", description="AI output is a draft (Rule 5)")
    outdated: bool = Field(default=False, description="The case changed since the analysis/strategy this was built from")
    outdated_reasons: list[Literal["facts_changed", "documents_changed", "hearing_changed", "analysis_newer",
                                   "strategy_newer"]] = Field(
        default_factory=list, description="Why it is outdated; re-run analysis and strategy, then regenerate")


class SummaryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    base_version: int = Field(ge=1, description="The version being edited; it must still be the latest")
    title_bn: str = Field(min_length=1, max_length=300)
    sections_bn: SummarySections | None = Field(
        default=None, description="Edited sections (structured summaries). Hearing dates are kept from the record.")
    body_bn: str | None = Field(default=None, min_length=1, max_length=20000,
                                description="Edited text, only for a summary in the old single-text format")

    @model_validator(mode="after")
    def one_format(self) -> "SummaryEdit":
        if (self.sections_bn is None) == (self.body_bn is None):
            raise ValueError("Send either sections_bn or body_bn.")
        return self


class SummaryApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    share_english: bool = Field(default=False, description="Also show the generated English text to the client")
    confirm_outdated: bool = Field(
        default=False, description="Share even though the case changed since this summary was built (audit-logged)")
