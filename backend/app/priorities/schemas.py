from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ReasonCode = Literal["hearing_soon", "deadline_overdue", "deadline_soon", "facts_to_confirm", "documents_failed",
                     "documents_processing", "analysis_missing", "analysis_outdated", "strategy_missing",
                     "strategy_outdated", "open_tasks", "client_not_updated", "inactive"]
ActionCode = Literal["review_deadlines", "retry_documents", "confirm_facts", "run_analysis", "run_strategy",
                     "review_tasks", "update_client", "check_documents", "set_hearing_date", "prepare_hearing",
                     "open_matter"]
MatterTab = Literal["hearings", "documents", "facts", "analysis", "summary"]


class CaseRef(BaseModel):
    case_id: UUID
    reference_no: str
    title: str
    court: str | None
    case_type: str


class ClientRef(BaseModel):
    id: UUID
    name: str


class PriorityReason(BaseModel):
    code: ReasonCode = Field(description="Stable code; the UI renders it in Bangla or English")
    points: int = Field(description="Points this reason adds (weights from configuration)")
    count: int | None = Field(default=None, description="How many items, e.g. facts to confirm")
    days: int | None = Field(default=None, description="Days until (or, for inactive, since) the event")


class PriorityRow(CaseRef):
    score: int = Field(description="Sum of the reasons' points; deterministic, never an LLM output")
    urgent: bool
    reasons: list[PriorityReason] = Field(description="Highest points first")
    next_action: ActionCode
    next_action_tab: MatterTab = Field(description="Matter page tab where the next action is done")
    next_hearing_at: datetime | None = Field(description="Next lawyer-confirmed hearing")
    clients: list[ClientRef]
    last_activity: datetime | None


class UpcomingHearing(CaseRef):
    hearing_id: UUID
    scheduled_at: datetime
    court_room: str | None
    purpose: str | None
    bucket: Literal["today", "tomorrow", "this_week", "later"] = Field(
        description="Dhaka-day bucket: today, tomorrow, within 7 days, or later in the range")


class DeadlineItem(CaseRef):
    id: UUID
    kind: Literal["deadline", "task"] = Field(description="A court-order deadline or a task with a due date")
    title: str
    due_date: date
    days_remaining: int = Field(description="Negative when overdue (Dhaka days)")
    overdue: bool
    source: str
    status: Literal["draft", "confirmed", "open"] = Field(
        description="draft = found in order text by code, not counted until the lawyer confirms it")


class TaskItem(CaseRef):
    id: UUID
    title: str
    due_date: date | None
    source: Literal["reassessment", "manual"]
    status: Literal["open", "done"]
    overdue: bool
    completed_at: datetime | None


class FilterOptions(BaseModel):
    courts: list[str]
    case_types: list[str]
    clients: list[ClientRef]


class PriorityDashboard(BaseModel):
    today: date = Field(description="Today in Asia/Dhaka")
    month: str = Field(description="Calendar month shown, YYYY-MM")
    generated_at: datetime
    priorities: list[PriorityRow]
    hearings: list[UpcomingHearing] = Field(description="Confirmed hearings: next 7 days and the chosen month")
    deadlines: list[DeadlineItem] = Field(description="Confirmed deadlines and dated open tasks, soonest first")
    draft_deadlines: list[DeadlineItem] = Field(description="Dates found in order text; confirm or dismiss")
    tasks: list[TaskItem] = Field(description="Open tasks, and tasks done in the last 7 days (for undo)")
    filters: FilterOptions
    total_cases: int = Field(description="Active cases before filters")


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    due_date: date | None = None


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: bool = Field(description="true marks the task done; false undoes it")


class DeadlineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300, description="The court's direction, as the lawyer enters it")
    due_date: date


class DeadlineAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["confirm", "dismiss", "done", "reopen"]
    title: str | None = Field(default=None, min_length=1, max_length=300, description="Optional, on confirm")
    due_date: date | None = Field(default=None, description="Optional corrected date, on confirm")


class TaskOut(BaseModel):
    id: UUID
    case_id: UUID
    title: str
    due_date: date | None
    source: Literal["reassessment", "manual"]
    status: Literal["open", "done", "superseded"]
    completed_at: datetime | None


class DeadlineOut(BaseModel):
    id: UUID
    case_id: UUID
    title: str
    due_date: date
    source: Literal["court_order", "order_text_suggestion"]
    status: Literal["draft", "confirmed", "done", "dismissed"]


class NotificationOut(BaseModel):
    id: UUID
    kind: str
    title: str
    body: str | None
    data: dict
    case_id: UUID | None
    read_at: datetime | None
    created_at: datetime


class NotificationList(BaseModel):
    unread_count: int
    items: list[NotificationOut]
