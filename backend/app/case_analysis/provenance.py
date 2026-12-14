"""What an analysis (or strategy) version was built from, and whether that is still the current state.

Stored per analysis version: the confirmed fact ids and their hash, the documents those facts came
from, the latest hearing (and its update) taken into account, and the lawyer's optional selection.
"Outdated" means the confirmed facts (under the same selection), the case's documents (one it used was deleted,
or a new one was added after the version) or the latest hearing differ now.
A strategy version reads all of this through its analysis_id.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.facts import repository as facts_repo


class FactSelection(BaseModel):
    """Optional filter: analyse only facts from these documents and/or these hearings."""

    model_config = ConfigDict(extra="forbid")

    document_ids: list[UUID] | None = Field(default=None, max_length=100,
                                            description="Only facts with a source page in these documents")
    hearing_ids: list[UUID] | None = Field(default=None, max_length=100,
                                           description="Only facts entered from these hearings' orders")

    @property
    def active(self) -> bool:
        return bool(self.document_ids) or bool(self.hearing_ids)


def select_facts(rows: list[dict], selection: FactSelection | None) -> list[dict]:
    """All confirmed facts by default; with a selection, those from the chosen documents or hearings."""
    if selection is None or not selection.active:
        return rows
    docs = {str(d) for d in selection.document_ids or []}
    hearings = {str(h) for h in selection.hearing_ids or []}
    return [r for r in rows
            if any(str(s.get("document_id")) in docs for s in r.get("sources", []))
            or str((r.get("attributes") or {}).get("hearing_id")) in hearings]


def document_ids_of(rows: list[dict]) -> list[UUID]:
    return sorted({s["document_id"] for r in rows for s in r.get("sources", []) if s.get("document_id")},
                  key=str)


def facts_hash(rows: list[dict]) -> str:
    return hashlib.sha256(",".join(sorted(str(f["id"]) for f in rows)).encode()).hexdigest()


async def latest_hearing_basis(session: AsyncSession, case_id: UUID,
                               update_id: UUID | None = None) -> tuple[UUID, UUID] | None:
    """(hearing_id, hearing_update_id) of the newest recorded hearing update, or of `update_id`."""
    found = await _latest_update(session, case_id, update_id)
    return (found[0], found[1]) if found else None


async def _latest_update(session: AsyncSession, case_id: UUID, update_id: UUID | None = None):
    return (await session.execute(text(
        "SELECT hearing_id, id, created_at FROM public.hearing_updates WHERE case_id = :c "
        "AND (CAST(:u AS uuid) IS NULL OR id = :u) ORDER BY created_at DESC, version DESC LIMIT 1"),
        {"c": case_id, "u": update_id})).first()


@dataclass(frozen=True)
class CurrentState:
    """The case's confirmed facts and latest hearing update now, for outdated checks."""

    facts: list[dict]
    hearing_update_id: UUID | None
    hearing_update_at: datetime | None = None
    documents: tuple[tuple[UUID, datetime, datetime | None], ...] = ()  # (id, uploaded_at, deleted_at)


async def current_state(session: AsyncSession, case_id: UUID) -> CurrentState:
    latest = await _latest_update(session, case_id)
    documents = await session.execute(text(
        "SELECT id, uploaded_at, deleted_at FROM public.documents WHERE case_id = :c AND uploaded_at IS NOT NULL"),
        {"c": case_id})  # an upload that never finished is not a document of the case yet
    return CurrentState(await facts_repo.facts_for_analysis(session, case_id),
                        latest[1] if latest else None, latest[2] if latest else None,
                        tuple((r[0], r[1], r[2]) for r in documents))


def documents_changed(stored_document_ids, created_at: datetime | None, now: CurrentState) -> bool:
    """A document the version used was deleted, or a document was added after the version was made."""
    used = {str(d) for d in stored_document_ids or []}
    if any(deleted is not None and str(doc_id) in used for doc_id, _, deleted in now.documents):
        return True
    return created_at is not None and any(deleted is None and added > created_at
                                          for _, added, deleted in now.documents)


def outdated_reasons(stored_hash: str, stored_selection: dict | None, stored_update_id: UUID | None,
                     created_at: datetime | None, now: CurrentState, document_ids=None) -> list[str]:
    """Why a version no longer matches the case: facts_changed, documents_changed and/or hearing_changed.

    A version that recorded no hearing update (none existed then, or it predates this record) is
    outdated by a hearing only if an update was entered after the version was created.
    """
    reasons = []
    selection = FactSelection(**stored_selection) if stored_selection else None
    if facts_hash(select_facts(now.facts, selection)) != stored_hash:
        reasons.append("facts_changed")
    if documents_changed(document_ids, created_at, now):
        reasons.append("documents_changed")
    if stored_update_id is not None:
        changed = now.hearing_update_id != stored_update_id
    else:
        changed = (now.hearing_update_at is not None and created_at is not None
                   and now.hearing_update_at > created_at)
    if changed:
        reasons.append("hearing_changed")
    return reasons


async def hearing_labels(session: AsyncSession, case_id: UUID) -> dict[UUID, dict]:
    """hearing id -> {number, date}; numbered in hearing order (scheduled date, then creation)."""
    rows = await session.execute(text(
        "SELECT id, scheduled_at, row_number() OVER (ORDER BY scheduled_at NULLS LAST, created_at, id) AS n "
        "FROM public.hearings WHERE case_id = :c"), {"c": case_id})
    return {r["id"]: {"number": r["n"], "date": r["scheduled_at"].date() if r["scheduled_at"] else None}
            for r in rows.mappings()}


async def document_names(session: AsyncSession, case_id: UUID, ids: list[UUID]) -> list[dict]:
    if not ids:
        return []
    rows = await session.execute(text(
        "SELECT id, original_filename FROM public.documents WHERE case_id = :c AND id = ANY(CAST(:i AS uuid[])) "
        "ORDER BY original_filename"), {"c": case_id, "i": ids})
    return [{"id": r["id"], "name": r["original_filename"]} for r in rows.mappings()]
