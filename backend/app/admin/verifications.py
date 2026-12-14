"""Admin review of lawyer verification submissions (platform admins only).

Every read and decision goes through SECURITY DEFINER functions that check for an active admin again in the
database (app.require_active_admin), so the check holds even if a route forgot it. An admin never reviews their
own submission. Decisions and evidence views are audit-logged. Verified items expire after
LAWYER_VERIFICATION_VALID_MONTHS (default 12) and then need re-verification.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.admin.router import require_admin
from app.auth.dependencies import UserSessionDep, request_ip, require_same_origin
from app.auth.repository import write_audit_event
from app.errors import problem_responses
from app.lawyer.verification import FILE_RESPONSE, EvidenceFile, ItemType, evidence_response

router = APIRouter(prefix="/api/v1/admin/lawyer-verifications", tags=["admin"])
AdminDep = Annotated[object, Depends(require_admin)]


class QueueItem(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str
    email: str
    item_type: ItemType
    status: Literal["pending", "verified", "rejected"]
    submitted_at: datetime
    reviewed_at: datetime | None
    review_note: str | None
    verified_at: datetime | None
    expires_at: datetime | None
    file_count: int


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["verified", "rejected", "revoked"] = Field(
        description="verified/rejected decide a pending submission; revoked withdraws a verified one")
    note: str | None = Field(default=None, max_length=500,
                             description="Shown to the lawyer; required to reject or revoke")


class ReviewResult(BaseModel):
    user_id: UUID
    item_type: ItemType
    status: Literal["verified", "rejected"]
    verified_at: datetime | None
    expires_at: datetime | None


def _sqlstate(error: DBAPIError) -> str | None:
    orig = getattr(error, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(getattr(orig, "__cause__", None), "sqlstate", None)


def _raise_db(error: DBAPIError) -> None:
    state = _sqlstate(error)
    mapping = {"42501": (403, "Admin access is required, and admins cannot review their own submission."),
               "P0002": (404, "Submission was not found."), "55000": (409, "This submission was already reviewed."),
               "22023": (422, "Invalid decision.")}
    if state in mapping:
        status, detail = mapping[state]
        raise HTTPException(status_code=status, detail=detail) from error
    raise error


async def _audit(session, request: Request, admin, action: str, object_id: UUID, details: dict) -> None:
    await write_audit_event(
        session, action=action, actor_user_id=admin.id, actor_role=admin.role, object_type="lawyer_verification",
        object_id=object_id, ip_address=request_ip(request),
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        request_id=getattr(request.state, "request_id", None), details=details)


@router.get("", summary="Verification queue", response_model=list[QueueItem],
            description="Admin only. Submissions, oldest first; pending by default.",
            responses=problem_responses(401, 403, 422))
async def queue(admin: AdminDep, session: UserSessionDep,
                status: Annotated[Literal["pending", "verified", "rejected", "all"],
                                  Query(description="Which submissions to list")] = "pending") -> list[QueueItem]:
    rows = await session.execute(text("SELECT * FROM app.lawyer_verification_queue(:s)"),
                                 {"s": None if status == "all" else status})
    return [QueueItem(**r) for r in rows.mappings()]


@router.get("/{verification_id}/files", summary="Evidence files of a submission", response_model=list[EvidenceFile],
            description="Admin only. File names and sizes; download each through the file endpoint. Audit-logged.",
            responses=problem_responses(401, 403, 404))
async def files(request: Request, admin: AdminDep, session: UserSessionDep,
                verification_id: Annotated[UUID, Path(description="Submission ID")]) -> list[EvidenceFile]:
    rows = await session.execute(text("SELECT * FROM app.lawyer_verification_files_for_admin(:v)"),
                                 {"v": verification_id})
    result = [EvidenceFile(**r) for r in rows.mappings()]
    await _audit(session, request, admin, "admin.verification_files_listed", verification_id, {"files": len(result)})
    return result


@router.get("/{verification_id}/files/{file_id}", summary="Download an evidence file",
            description="Admin only. Audit-logged. Evidence is never available to clients.",
            response_class=Response, responses={**FILE_RESPONSE, **problem_responses(401, 403, 404, 503)})
async def download(request: Request, admin: AdminDep, session: UserSessionDep,
                   verification_id: Annotated[UUID, Path(description="Submission ID")],
                   file_id: Annotated[UUID, Path(description="Evidence file ID")]) -> Response:
    row = (await session.execute(text("SELECT * FROM app.lawyer_verification_file_for_admin(:v, :f)"),
                                 {"v": verification_id, "f": file_id})).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="File was not found.")
    await _audit(session, request, admin, "admin.verification_evidence_viewed", verification_id,
                 {"file_id": str(file_id)})
    return await evidence_response(request, dict(row))


@router.post(
    "/{verification_id}/review",
    summary="Approve or reject a submission",
    description=("Admin only (checked again in the database). Sets a pending submission verified (with the "
                 "verification date and an expiry LAWYER_VERIFICATION_VALID_MONTHS later) or rejected (a note is "
                 "required), or revokes a verified one at once (a note is required; the badge disappears). 409 "
                 "when the submission is not in the right state; never one's own (403). Audit-logged."),
    response_model=ReviewResult,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def review(request: Request, admin: AdminDep, session: UserSessionDep,
                 verification_id: Annotated[UUID, Path(description="Submission ID")],
                 payload: Annotated[Review, Body(description="The decision")]) -> ReviewResult:
    if payload.decision in ("rejected", "revoked") and not payload.note:
        raise HTTPException(status_code=422, detail="Give the lawyer a reason when rejecting.")
    months = request.app.state.settings.lawyer_verification_valid_months
    try:
        async with session.begin_nested():
            row = (await session.execute(text("SELECT * FROM app.review_lawyer_verification(:i, :d, :n, :m)"),
                                         {"i": verification_id, "d": payload.decision, "n": payload.note,
                                          "m": months})).mappings().one()
    except DBAPIError as error:
        _raise_db(error)
    await _audit(session, request, admin, "admin.lawyer_verification_reviewed", verification_id,
                 {"decision": payload.decision, "item_type": row["item_type"], "lawyer_id": str(row["user_id"]),
                  "valid_months": months})
    return ReviewResult(**row)
