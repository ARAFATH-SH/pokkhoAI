"""Lawyer verification: the lawyer submits evidence; only a platform admin decides (app.admin.verifications).

Item types: Bar Council enrollment, identity, professional credentials (degree/certificate), chamber information.
Each submission is a new row (history kept) with its evidence files in private storage at
users/{user_id}/verification/{verification_id}/{file_id}. Files are served only to their owner (here) and to an
admin (admin router); never to clients. The lawyer cannot set a status: the API has no such endpoint, row level
security allows only PENDING inserts, and app_user has no UPDATE grant on the table.

Status per item: not_submitted, pending, verified, rejected, or expired (verified but past expires_at, so it
needs re-verification). Badges only for verified, unexpired items; "Verified lawyer" needs both Bar Council
enrollment and identity.
"""

import asyncio
import hashlib
import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import LawyerDep, SessionFactoryDep, UserSessionDep, request_ip, require_same_origin
from app.auth.repository import write_audit_event
from app.documents.processing import ScannerNotConfigured, scan_status_for
from app.documents.storage import StorageNotConfigured, get_store
from app.documents.validation import DocumentRejected, validate_upload
from app.errors import problem_responses
from app.rate_limit import RateLimit, enforce_user_quota

router = APIRouter(prefix="/api/v1/lawyer/profile/verifications", tags=["lawyer-verification"])

ItemType = Literal["bar_enrollment", "identity", "credentials", "chamber"]
ITEM_TYPES: tuple[ItemType, ...] = ("bar_enrollment", "identity", "credentials", "chamber")
ItemStatus = Literal["not_submitted", "pending", "verified", "rejected", "expired"]
MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
EVIDENCE_TYPES = {"application/pdf", "image/png", "image/jpeg"}
SUBMIT_LIMIT = RateLimit("verification_submit", limit=20, window_seconds=86400)
FILE_RESPONSE = {200: {"content": {"application/octet-stream": {}}, "description": "The evidence file"}}


class EvidenceFile(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class VerificationItem(BaseModel):
    item_type: ItemType
    status: ItemStatus
    verification_id: UUID | None = Field(description="The latest submission; null when never submitted")
    submitted_at: datetime | None
    reviewed_at: datetime | None
    review_note: str | None = Field(description="The admin's note (shown to the lawyer, e.g. why it was rejected)")
    verified_at: datetime | None = Field(description="Last verification date")
    expires_at: datetime | None = Field(description="Re-verification is due after this date")
    files: list[EvidenceFile]


class VerificationOverview(BaseModel):
    items: list[VerificationItem]
    badges: list[ItemType] = Field(description="Verified, unexpired items: the only badges ever shown")
    verified_lawyer: bool = Field(description="True only when Bar Council enrollment and identity are verified")


def item_status(row: dict | None, now: datetime | None = None) -> ItemStatus:
    if row is None:
        return "not_submitted"
    if row["status"] == "verified" and row["expires_at"] is not None and row["expires_at"] <= (now or datetime.now(UTC)):
        return "expired"
    return row["status"]


def is_verified_lawyer(badges: set[str]) -> bool:
    return {"bar_enrollment", "identity"} <= badges


async def latest_rows(session: AsyncSession, user_id: UUID) -> dict[str, dict]:
    rows = await session.execute(text(
        "SELECT DISTINCT ON (item_type) id, item_type, status, submitted_at, reviewed_at, review_note, verified_at, "
        "expires_at FROM public.lawyer_verifications WHERE user_id = :u ORDER BY item_type, submitted_at DESC, id"),
        {"u": user_id})
    return {r["item_type"]: dict(r) for r in rows.mappings()}


async def verified_items(session: AsyncSession, user_id: UUID) -> set[str]:
    return {t for t, row in (await latest_rows(session, user_id)).items() if item_status(row) == "verified"}


async def overview(session: AsyncSession, user_id: UUID) -> VerificationOverview:
    latest = await latest_rows(session, user_id)
    ids = [row["id"] for row in latest.values()]
    files: dict[UUID, list[dict]] = {}
    if ids:
        for f in (await session.execute(text(
                "SELECT id, verification_id, filename, content_type, size_bytes, created_at "
                "FROM public.lawyer_verification_files WHERE verification_id = ANY(CAST(:i AS uuid[])) "
                "ORDER BY created_at"), {"i": ids})).mappings():
            files.setdefault(f["verification_id"], []).append(dict(f))
    items = []
    for item_type in ITEM_TYPES:
        row = latest.get(item_type)
        items.append(VerificationItem(
            item_type=item_type, status=item_status(row), verification_id=row["id"] if row else None,
            **{k: (row or {}).get(k) for k in ("submitted_at", "reviewed_at", "review_note", "verified_at",
                                               "expires_at")},
            files=[EvidenceFile(**f) for f in files.get(row["id"], [])] if row else []))
    badges = [i.item_type for i in items if i.status == "verified"]
    return VerificationOverview(items=items, badges=badges, verified_lawyer=is_verified_lawyer(set(badges)))


def _safe_name(name: str | None) -> str:
    name = unicodedata.normalize("NFC", (name or "evidence").replace("\\", "/").rsplit("/", 1)[-1]).strip()
    name = "".join(c for c in name if c.isprintable() and c not in '"<>|:*?')
    return (name or "evidence")[:200]


async def _audit(session, request: Request, user, action: str, object_id: UUID, details: dict) -> None:
    await write_audit_event(
        session, action=action, actor_user_id=user.id, actor_role=user.role, object_type="lawyer_verification",
        object_id=object_id, ip_address=request_ip(request),
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        request_id=getattr(request.state, "request_id", None), details=details)


@router.get("", summary="My verification status",
            description=("Status of each verification item (Bar Council enrollment, identity, professional "
                         "credentials, chamber information) with the last verification and re-verification dates, "
                         "the badges earned and whether the profile is a 'Verified lawyer'."),
            response_model=VerificationOverview, responses=problem_responses(401, 403))
async def my_verifications(user: LawyerDep, session: UserSessionDep) -> VerificationOverview:
    return await overview(session, user.id)


@router.post(
    "/{item_type}",
    summary="Submit evidence for verification",
    description=("Uploads 1-5 evidence files (PDF, PNG or JPEG, at most 10 MB each; the type is checked by its "
                 "bytes) and creates a new PENDING submission for an admin to review. Files are stored privately "
                 "and are never shown to clients. 409 while a submission of this item is already pending. The "
                 "lawyer cannot set a status. At most 20 submissions a day. Audit-logged (no file contents)."),
    response_model=VerificationOverview,
    status_code=201,
    responses=problem_responses(401, 403, 409, 413, 415, 422, 429, 503),
    dependencies=[Depends(require_same_origin)],
)
async def submit(request: Request, user: LawyerDep, session: UserSessionDep, session_factory: SessionFactoryDep,
                 item_type: Annotated[ItemType, Path(description="What is being verified")],
                 files: Annotated[list[UploadFile], File(description="Evidence files (1-5)")],
                 note: Annotated[str | None, Form(max_length=500, description="Optional note for the reviewer")] = None,
                 ) -> VerificationOverview:
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(status_code=422, detail=f"Send between 1 and {MAX_FILES} files.")
    await enforce_user_quota(session_factory, user.id, SUBMIT_LIMIT)
    try:
        settings = request.app.state.settings
        scan_status = scan_status_for(settings)
        store = get_store(settings)
    except (StorageNotConfigured, ScannerNotConfigured) as error:
        raise HTTPException(status_code=503, detail=f"NOT_CONFIGURED: {error}") from error
    checked = []
    for upload in files:
        data = await upload.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Each file may be at most 10 MB.")
        try:
            valid = await asyncio.to_thread(validate_upload, data, 50, MAX_FILE_BYTES)  # parsing off the loop
        except DocumentRejected as error:  # its message and status are safe to return
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if valid.mime_type not in EVIDENCE_TYPES:
            raise HTTPException(status_code=415, detail="Evidence must be a PDF, PNG or JPEG file.")
        checked.append((data, valid.mime_type, _safe_name(upload.filename)))
    verification_id = uuid4()
    try:
        async with session.begin_nested():
            await session.execute(text(
                "INSERT INTO public.lawyer_verifications (id, user_id, item_type, lawyer_note) "
                "VALUES (:i, :u, :t, :n)"), {"i": verification_id, "u": user.id, "t": item_type,
                                              "n": (note or "").strip()[:500] or None})
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="A submission for this item is already waiting for review.") \
            from error
    stored = []
    try:
        for data, mime, name in checked:
            file_id = uuid4()
            key = f"users/{user.id}/verification/{verification_id}/{file_id}"
            await asyncio.to_thread(store.put, key, data, mime)
            stored.append(key)
            await session.execute(text(
                "INSERT INTO public.lawyer_verification_files (id, verification_id, user_id, storage_key, filename, "
                "content_type, size_bytes, sha256, scan_status) VALUES (:i, :v, :u, :k, :f, :c, :s, :h, :scan)"),
                {"i": file_id, "v": verification_id, "u": user.id, "k": key, "f": name, "c": mime,
                 "s": len(data), "h": hashlib.sha256(data).hexdigest(), "scan": scan_status})
        await _audit(session, request, user, "lawyer.verification_submitted", verification_id,
                     {"item_type": item_type, "files": len(checked)})
        await session.flush()  # surface database errors here, while cleanup is still possible
    except BaseException:  # includes a client disconnect (CancelledError)
        for key in stored:  # the transaction rolls back; do not leave identity documents behind
            try:
                await asyncio.to_thread(store.delete, key)
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass
        raise
    return await overview(session, user.id)


@router.get(
    "/files/{file_id}",
    summary="Download my own evidence file",
    description="Only the lawyer who uploaded it (another user's file is 404). Never available to clients.",
    response_class=Response,
    responses={**FILE_RESPONSE, **problem_responses(401, 403, 404, 503)},
)
async def my_file(request: Request, user: LawyerDep, session: UserSessionDep,
                  file_id: Annotated[UUID, Path(description="Evidence file ID")]) -> Response:
    row = (await session.execute(text(
        "SELECT storage_key, filename, content_type FROM public.lawyer_verification_files WHERE id = :i"),
        {"i": file_id})).mappings().first()
    if row is None:  # RLS: only the owner's rows are visible
        raise HTTPException(status_code=404, detail="File was not found.")
    return await evidence_response(request, dict(row))


async def evidence_response(request: Request, row: dict) -> Response:
    try:
        data = await asyncio.to_thread(get_store(request.app.state.settings).get, row["storage_key"])
    except StorageNotConfigured as error:
        raise HTTPException(status_code=503, detail=f"NOT_CONFIGURED: {error}") from error
    except Exception as error:  # missing object or outage; never leak the key
        raise HTTPException(status_code=404, detail="File was not found.") from error
    ascii_name = "".join(c if c.isascii() and c.isalnum() or c in "._-" else "_" for c in row["filename"])
    return Response(content=data, media_type=row["content_type"], headers={
        "Content-Disposition": f'attachment; filename="{ascii_name or "evidence"}"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
