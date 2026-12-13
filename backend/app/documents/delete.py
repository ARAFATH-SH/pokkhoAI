"""Delete a document (soft): hide it, stop its jobs, reject its drafts, revoke shares, remove the file.

Nothing is physically removed from the database: the row, its page versions and the audit trail stay, so an
analysis that cited the document remains explainable. Confirmed facts are kept (and reported as
"source document deleted"); only unconfirmed AI drafts that cite nothing but this document are rejected.
"""

import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.repository import write_audit_event
from app.database import user_transaction
from app.documents import repository as repo
from app.documents.storage import ObjectStore
from app.facts import cancel
from app.facts import repository as facts_repo
from app.facts.service import FactError

logger = logging.getLogger("app.documents")
REJECTION_NOTE = "source document deleted"


@dataclass
class DeleteOutcome:
    drafts_rejected: int
    shares_revoked: int
    object_deleted: bool


async def delete_document(
    session_factory: async_sessionmaker[AsyncSession], *, store: ObjectStore, case_id: UUID, document_id: UUID,
    user_id: UUID, ip: str | None, agent: str | None, request_id: str | None,
) -> DeleteOutcome:
    # A running extraction or OCR is cancelled first; "nothing to cancel" is fine.
    try:
        await cancel.cancel_document_work(session_factory, case_id=case_id, document_id=document_id,
                                          user_id=user_id, ip=ip, agent=agent, request_id=request_id)
    except FactError as error:
        if error.status_code == 404:
            raise
        if not error.detail.startswith("NOTHING_TO_CANCEL"):
            raise
    async with user_transaction(session_factory, user_id) as session:
        document = await repo.lock_document(session, case_id, document_id)
        if document is None:
            raise FactError(404, "Document was not found.")
        storage_key = await session.scalar(
            text("SELECT storage_key FROM public.documents WHERE id = :id"),
            {"id": document_id})
        await repo.soft_delete_document(session, document_id, user_id)
        rejected = await facts_repo.reject_document_drafts(session, case_id, document_id, user_id, REJECTION_NOTE)
        revoked = await repo.revoke_client_shares(session, case_id, document_id)
        await write_audit_event(
            session, action="document.deleted", actor_user_id=user_id, actor_role="lawyer",
            object_type="document", object_id=document_id, case_id=case_id, ip_address=ip, user_agent=agent,
            request_id=request_id,
            details={"previous_status": document["processing_status"], "drafts_rejected": len(rejected),
                     "shares_revoked": revoked})
    removed = False
    try:
        await asyncio.to_thread(store.delete, storage_key)
        async with user_transaction(session_factory, user_id) as session:
            await repo.mark_storage_deleted(session, document_id)
        removed = True
    except Exception as error:  # the worker retries until the object is gone
        logger.warning("document.object_delete_failed", extra={
            "event": "document.object_delete_failed", "document_id": str(document_id),
            "error_type": type(error).__name__})
    return DeleteOutcome(len(rejected), revoked, removed)
