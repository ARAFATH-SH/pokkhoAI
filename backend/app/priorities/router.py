"""Lawyer Today / Priorities workspace: dashboard, tasks, deadlines, in-app notifications."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy import text

from app.auth.dependencies import LawyerDep, UserSessionDep, request_ip, require_same_origin
from app.auth.repository import write_audit_event
from app.cases.dependencies import CaseAccessDep, require_case_permission
from app.cases.repository import get_case_membership
from app.errors import problem_responses
from app.priorities import tasks as repo
from app.priorities.schemas import (DeadlineAction, DeadlineCreate, DeadlineOut, NotificationList, NotificationOut,
                                    PriorityDashboard, TaskCreate, TaskOut, TaskPatch)
from app.priorities.service import Filters, TaskFilters, load_dashboard

router = APIRouter(prefix="/api/v1/lawyer", tags=["priorities"])


async def _audit(request: Request, session, user, action: str, object_type: str, row: dict, details: dict) -> None:
    await write_audit_event(session, action=action, actor_user_id=user.id, actor_role="lawyer",
                            object_type=object_type, object_id=row["id"], case_id=row["case_id"],
                            ip_address=request_ip(request), user_agent=None,
                            request_id=getattr(request.state, "request_id", None), details=details)


async def _open_case_org(session, case_id: UUID) -> UUID:
    found = (await session.execute(text(
        "SELECT status, organization_id, archived_at FROM public.cases WHERE id = :c"), {"c": case_id})).first()
    if found is None:
        raise HTTPException(status_code=404, detail="Case was not found.")
    if found[0] == "closed" or found[2] is not None:
        raise HTTPException(status_code=409, detail="Closed or archived cases are read-only.")
    return found[1]


async def _require_edit(session, user, case_id: UUID) -> None:
    """Deadlines change what the case is due to do: lead lawyers, or members with can_edit_case."""
    access = await get_case_membership(session, acting_user_id=user.id, case_id=case_id)
    if access is None:
        raise HTTPException(status_code=404, detail="Deadline was not found.")
    require_case_permission(access, "can_edit_case")


@router.get(
    "/priorities",
    summary="Today / Priorities dashboard",
    description=(
        "Everything across the lawyer's active cases (only cases they are an active member of; row level security "
        "applies) in one aggregated query: upcoming lawyer-confirmed hearings (today, tomorrow, this week and the "
        "chosen calendar month), one priority row per case sorted by a deterministic, explainable score (each point "
        "comes from a named reason; weights in configuration; no LLM), confirmed deadlines and dated tasks with days "
        "remaining, draft deadlines found in order text (not counted until confirmed), and the cross-case task "
        "list. Dates are Asia/Dhaka days."
    ),
    response_model=PriorityDashboard,
    responses=problem_responses(401, 403, 422),
)
async def get_priorities(
    request: Request, user: LawyerDep, session: UserSessionDep,
    court: Annotated[str | None, Query(max_length=200, description="Only cases in this court")] = None,
    case_type: Annotated[str | None, Query(max_length=100, description="Only this case type")] = None,
    client_id: Annotated[UUID | None, Query(description="Only cases of this client profile")] = None,
    urgent: Annotated[bool, Query(description="Only cases at or above the urgent score")] = False,
    q: Annotated[str | None, Query(max_length=200, description="Search case number, court case number or title")]
    = None,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$", description="Calendar month YYYY-MM")] = None,
    task_case_id: Annotated[UUID | None, Query(description="Task groups: only this case")] = None,
    task_status: Annotated[Literal["open", "done"], Query(description="Task groups: open (default) or done")]
    = "open",
    task_due: Annotated[Literal["week", "overdue"] | None, Query(
        description="Task groups: due within 7 days, or overdue")] = None,
    show_done: Annotated[bool, Query(description="Task groups: also list done tasks (last in each group)")] = False,
) -> PriorityDashboard:
    filters = Filters(court=court or None, case_type=case_type or None, client_id=client_id, urgent_only=urgent,
                      q=(q or "").strip() or None)
    data = await load_dashboard(session, user_id=user.id, now=datetime.now(UTC),
                                weights=request.app.state.settings.priority_weights, filters=filters, month=month,
                                task_filters=TaskFilters(case_id=task_case_id, status=task_status, due=task_due,
                                                         show_done=show_done))
    return PriorityDashboard(**data)


@router.post(
    "/cases/{case_id}/tasks",
    summary="Add a task",
    description=("A manual task on the case, optionally with a due date and a description (kept only when it adds "
                 "to the title). Audit-logged."),
    response_model=TaskOut, status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def add_task(request: Request, access: CaseAccessDep, user: LawyerDep, session: UserSessionDep,
                   payload: Annotated[TaskCreate, Body(description="Task text and optional due date")]) -> TaskOut:
    organization_id = await _open_case_org(session, access.case_id)
    row = await repo.create_task(session, case_id=access.case_id, organization_id=organization_id, user_id=user.id,
                                 title=payload.title, due_date=payload.due_date, description=payload.description)
    await _audit(request, session, user, "task.created", "lawyer_task", row,
                 {"due_date": row["due_date"].isoformat() if row["due_date"] else None})
    return TaskOut(**row)


@router.patch(
    "/tasks/{task_id}",
    summary="Mark a task done, or undo",
    description=("done=true marks the task done; done=false reopens it. Audit-logged. Tasks of closed or archived "
                 "cases are read-only (404)."),
    response_model=TaskOut,
    responses=problem_responses(401, 403, 404, 422),
    dependencies=[Depends(require_same_origin)],
)
async def patch_task(request: Request, user: LawyerDep, session: UserSessionDep,
                     task_id: Annotated[UUID, Path(description="Task ID")],
                     payload: Annotated[TaskPatch, Body(description="Done or undo")]) -> TaskOut:
    row = await repo.set_task_done(session, task_id=task_id, user_id=user.id, done=payload.done)
    if row is None:
        raise HTTPException(status_code=404, detail="Task was not found.")
    await _audit(request, session, user, "task.done" if payload.done else "task.reopened", "lawyer_task", row, {})
    return TaskOut(**row)


@router.post(
    "/cases/{case_id}/deadlines",
    summary="Add a court-order deadline",
    description=("A deadline the lawyer enters from a court order; confirmed by that lawyer. The system never "
                 "computes limitation periods. Requires can_edit_case (lead lawyers have it). Audit-logged."),
    response_model=DeadlineOut, status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def add_deadline(request: Request, access: CaseAccessDep, user: LawyerDep, session: UserSessionDep,
                       payload: Annotated[DeadlineCreate, Body(description="Direction and due date")]) -> DeadlineOut:
    require_case_permission(access, "can_edit_case")
    organization_id = await _open_case_org(session, access.case_id)
    row = await repo.create_deadline(session, case_id=access.case_id, organization_id=organization_id,
                                     user_id=user.id, title=payload.title, due_date=payload.due_date)
    await _audit(request, session, user, "deadline.created", "case_deadline", row,
                 {"due_date": row["due_date"].isoformat()})
    return DeadlineOut(**row)


@router.post(
    "/deadlines/{deadline_id}/actions",
    summary="Confirm, dismiss, complete or reopen a deadline",
    description=("confirm turns a draft (a date found in order text) into a confirmed deadline, optionally with a "
                 "corrected title and date; dismiss drops it; done / reopen track completion. Requires "
                 "can_edit_case. Closed or archived cases are read-only (409). The previous title, date and status "
                 "are kept in the audit log."),
    response_model=DeadlineOut,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def deadline_action(request: Request, user: LawyerDep, session: UserSessionDep,
                          deadline_id: Annotated[UUID, Path(description="Deadline ID")],
                          payload: Annotated[DeadlineAction, Body(description="The action")]) -> DeadlineOut:
    case_id = await repo.deadline_case(session, deadline_id)
    if case_id is None:
        raise HTTPException(status_code=404, detail="Deadline was not found.")
    await _require_edit(session, user, case_id)
    row, previous = await repo.act_on_deadline(session, deadline_id=deadline_id, user_id=user.id,
                                               action=payload.action, title=payload.title, due_date=payload.due_date)
    if previous is None:
        raise HTTPException(status_code=404, detail="Deadline was not found.")
    if row is None:
        raise HTTPException(status_code=409, detail=f"This deadline cannot be changed with {payload.action} "
                                                    "(its status, or the case is closed or archived).")
    await _audit(request, session, user, f"deadline.{payload.action}", "case_deadline", row,
                 {"from": previous["status"], "to": row["status"], "previous_title": previous["title"],
                  "previous_due_date": previous["due_date"].isoformat(), "title": row["title"],
                  "due_date": row["due_date"].isoformat()})
    return DeadlineOut(**row)


@router.get(
    "/notifications",
    summary="List in-app notifications",
    description="The lawyer's own notifications (daily digest and others), newest first, with the unread count.",
    response_model=NotificationList,
    responses=problem_responses(401, 403, 422),
)
async def list_notifications(user: LawyerDep, session: UserSessionDep,
                             limit: Annotated[int, Query(ge=1, le=100, description="Most items to return")] = 20,
                             ) -> NotificationList:
    rows = await session.execute(text(
        "SELECT id, kind, title, body, data, case_id, read_at, created_at FROM public.notifications "
        "WHERE user_id = :u AND audience = 'lawyer' ORDER BY created_at DESC, id LIMIT :l"),
        {"u": user.id, "l": limit})
    unread = await session.scalar(text(
        "SELECT count(*) FROM public.notifications WHERE user_id = :u AND audience = 'lawyer' AND read_at IS NULL"),
        {"u": user.id})
    return NotificationList(unread_count=unread or 0, items=[NotificationOut(**r) for r in rows.mappings()])


@router.post(
    "/notifications/read",
    summary="Mark notifications read",
    description="Marks one notification (id) or, without id, all of the lawyer's notifications as read.",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 403, 422),
    dependencies=[Depends(require_same_origin)],
)
async def mark_read(user: LawyerDep, session: UserSessionDep,
                    notification_id: Annotated[UUID | None, Query(description="One notification; omit for all")]
                    = None) -> None:
    await session.execute(text(
        "UPDATE public.notifications SET read_at = now() WHERE user_id = :u AND audience = 'lawyer' "
        "AND read_at IS NULL AND (CAST(:i AS uuid) IS NULL OR id = :i)"), {"u": user.id, "i": notification_id})
