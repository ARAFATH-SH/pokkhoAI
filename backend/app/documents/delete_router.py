"""DELETE a case document (soft delete)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status

from app.auth.dependencies import LawyerDep, SessionFactoryDep, request_ip, require_same_origin
from app.cases.dependencies import CaseAccessDep, require_case_permission
from app.documents import delete as deletion
from app.documents.router import NOT_CONFIGURED, _writable_case
from app.documents.storage import StorageNotConfigured, get_store
from app.database import user_transaction
from app.errors import problem_responses
from app.facts.service import FactError

router = APIRouter(prefix="/api/v1/lawyer/cases/{case_id}/documents", tags=["case-documents"])


@router.delete(
    "/{document_id}",
    summary="Delete a case document",
    description=(
        "Soft delete for any status (needs `can_upload` or the lead lawyer; audit-logged). A running extraction "
        "or OCR is cancelled first. The document disappears from lists and its stored file is removed (retried by "
        "the worker if storage is down). Unconfirmed AI drafts that cite only this document are rejected with the "
        "note \"source document deleted\"; confirmed facts stay and are reported with `source_document_deleted`, so "
        "earlier analyses remain explainable. Client shares are revoked at once. The same file may be uploaded "
        "again. 404 for a document of another case; 409 on a closed case."
    ),
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=problem_responses(401, 403, 404, 409, 503),
    dependencies=[Depends(require_same_origin)],
)
async def delete_case_document(
    request: Request, access: CaseAccessDep, user: LawyerDep, session_factory: SessionFactoryDep,
    document_id: Annotated[UUID, Path(description="Document ID")],
) -> Response:
    require_case_permission(access, "can_upload")
    try:
        store = get_store(request.app.state.settings)
    except StorageNotConfigured as error:
        raise HTTPException(status_code=NOT_CONFIGURED, detail=f"NOT_CONFIGURED: {error}") from error
    async with user_transaction(session_factory, user.id) as session:
        await _writable_case(session, access.case_id)
    try:
        await deletion.delete_document(
            session_factory, store=store, case_id=access.case_id, document_id=document_id, user_id=user.id,
            ip=request_ip(request), agent=request.headers.get("user-agent", "")[:512] or None,
            request_id=getattr(request.state, "request_id", None))
    except FactError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
