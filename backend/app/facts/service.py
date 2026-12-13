"""Fact extraction runs and lawyer review.

Extraction: pages -> batches -> extractor JSON -> Pydantic validation (one retry
per batch; a second failure marks the run extraction_failed and stores nothing)
-> deterministic quote check against the exact page version -> draft facts.
AI output is always a draft (Rule 5). Prompts, outputs, and page text are never
logged or stored on the run; the run keeps an input hash only.
"""

import asyncio
import hashlib
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.repository import write_audit_event
from app.database import user_transaction
from app.documents import repository as docs
from app.facts import repository as repo
from app.facts.dedupe import DuplicateIndex, statement_hash
from app.facts.extractor import PROMPT_VERSION, FactExtractor, PageInput, batch_pages
from app.facts.schemas import ExtractionOutput, FactSourceIn
from app.rag.quote_locator import locate_normalized
from app.rag.text import normalize_for_match

MAX_ATTEMPTS = 2  # first try plus one retry
MAX_PAGES_PER_DOCUMENT = 500
MIN_QUOTE_CHARS = 20
MIN_QUOTE_WORDS = 4
MAX_QUOTE_CHARS = 2000
QUOTE_NOT_FOUND = "QUOTE_NOT_FOUND"  # stable prefix of the confirm error, read by the frontend


class FactError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class ExtractionResult:
    run_id: UUID
    status: str
    attempts: int
    pages_read: int
    fact_ids: list[UUID]
    source_check_failed: int
    skipped_duplicates: int = 0
    documents_extracted: int = 0
    documents_already_done: int = 0
    drafts_replaced: int = 0


def _input_hash(pages: list[PageInput]) -> bytes:
    digest = hashlib.sha256(PROMPT_VERSION.encode())
    for page in sorted(pages, key=lambda p: str(p.page_id)):
        digest.update(f"{page.page_id}:{page.version}".encode())
    return digest.digest()


def substantive_quote(quote: str) -> bool:
    """A quote must be long enough to support a fact (stops trivial quotes such as "the")."""
    normalized = normalize_for_match(quote)
    return len(normalized) >= MIN_QUOTE_CHARS and len(normalized.split()) >= MIN_QUOTE_WORDS


def check_quote(quote: str, page: PageInput | None) -> dict:
    """Find the quote on the page with the citation verifier's normalization (no fuzzy match).

    Found: quote_check passed, and the stored quote becomes the exact page span
    page.text[start:end]. Not found (or too short to support a fact): failed,
    shown as unverified; the quote is kept as given so the lawyer can fix it.
    """
    located = locate_normalized(quote, page.text) if page is not None else None
    if (located is None or not substantive_quote(located.text)
            or len(located.text) > MAX_QUOTE_CHARS):
        return {"quote": quote, "quote_check": "failed", "quote_start": None, "quote_end": None,
                "quote_match": None}
    return {"quote": located.text, "quote_check": "passed", "quote_start": located.start,
            "quote_end": located.end, "quote_match": located.method}


def check_sources(statement_type: str, sources: list[dict], pages: dict[tuple[UUID, int], PageInput]) -> tuple[str, list[dict]]:
    """Attach page ids, quote_check and the exact span to each source; return (fact source_check, sources)."""
    checked = []
    for source in sources:
        page = pages.get((UUID(str(source["document_id"])), source["page_no"]))
        checked.append({**source, "page_id": page.page_id if page else None, **check_quote(source["quote"], page)})
    if not checked:
        return ("failed" if statement_type == "document_says" else "not_applicable"), checked
    return ("passed" if all(s["quote_check"] == "passed" for s in checked) else "failed"), checked


async def _run_extractor(extractor: FactExtractor, batch: list[PageInput]) -> tuple[ExtractionOutput | None, int]:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = await asyncio.to_thread(extractor.extract_batch, batch)
            return ExtractionOutput.model_validate_json(raw), attempt
        except (ValidationError, ValueError):
            continue
    return None, MAX_ATTEMPTS


def document_content_hash(pages: list[PageInput]) -> bytes:
    """Identifies one document version: its current page numbers and page versions."""
    digest = hashlib.sha256()
    for page in sorted(pages, key=lambda p: p.page_no):
        digest.update(f"{page.page_no}:{page.version};".encode())
    return digest.digest()


def _already_done(extraction: dict) -> FactError:
    when = (extraction["finished_at"] or extraction["created_at"]).date().isoformat()
    if extraction["status"] == "running":
        return FactError(409, "EXTRACTION_IN_PROGRESS: An extraction is already running for this document.")
    return FactError(409, f"EXTRACTION_ALREADY_DONE: Facts were already extracted from this document on {when}.")


async def _plan_extraction(session, case_id, organization_id, user_id, document_ids, replace_drafts, extractor):
    """Phase 1 (one transaction): pick documents, claim per-document locks, create the run."""
    rows = await docs.current_pages(session, case_id, document_ids)
    pages = [PageInput(r["id"], r["document_id"], r["page_no"], r["version"], r["text"])
             for r in rows if r["text"].strip()]
    if not pages:
        raise FactError(409, "No processed page text to read in the selected documents.")
    by_document: dict[UUID, list[PageInput]] = {}
    for page in pages:
        by_document.setdefault(page.document_id, []).append(page)
    too_long = [d for d, doc_pages in by_document.items() if len(doc_pages) > MAX_PAGES_PER_DOCUMENT]
    if too_long:
        raise FactError(422, f"A document has more than {MAX_PAGES_PER_DOCUMENT} pages; split it before extraction.")

    await repo.expire_stale_extractions(session, case_id)
    active = {e["document_id"]: e for e in await repo.active_extractions(session, case_id, list(by_document))}
    hashes = {d: document_content_hash(p) for d, p in by_document.items()}
    targets: list[UUID] = []
    blocked: list[dict] = []
    for document_id in by_document:
        current = active.get(document_id)
        if current is not None and current["status"] == "running":
            raise _already_done(current)  # in progress: never replace, never run twice
        if current is not None and bytes(current["content_hash"]) == hashes[document_id] and not replace_drafts:
            blocked.append(current)
            continue
        targets.append(document_id)
    if not targets:
        raise _already_done(blocked[0])

    claims: dict[UUID, UUID] = {}
    for document_id in targets:
        if replace_drafts:
            await repo.supersede_extractions(session, case_id, document_id)
        claim = await repo.claim_extraction(session, {
            "case_id": case_id, "organization_id": organization_id, "document_id": document_id,
            "content_hash": hashes[document_id], "pages_read": len(by_document[document_id]),
            "requested_by": user_id,
        })
        if claim is None:  # lost the race to a concurrent request
            raise FactError(409, "EXTRACTION_IN_PROGRESS: An extraction is already running for this document.")
        claims[document_id] = claim

    target_pages = [p for d in targets for p in by_document[d]]
    replaced: set[UUID] = set()
    if replace_drafts:
        for document_id in targets:
            replaced.update(await repo.draft_ids_for_document(session, case_id, document_id))
    existing = [f for f in await repo.list_facts(session, case_id, None, None, False) if f["id"] not in replaced]
    run_id = await repo.create_run(session, {
        "case_id": case_id, "organization_id": organization_id, "requested_by": user_id,
        "provider": extractor.provider, "model": extractor.model, "prompt_version": PROMPT_VERSION,
        "input_hash": _input_hash(target_pages),
        "settings": {"document_ids": [str(d) for d in targets], "pages": len(target_pages),
                     "origin": extractor.origin, "replace_drafts": replace_drafts},
    })
    return run_id, {d: by_document[d] for d in targets}, claims, existing, len(blocked)


async def _fail_extraction(session_factory, user_id, case_id, run_id, claims, extractor, attempts, pages) -> None:
    async with user_transaction(session_factory, user_id) as session:
        await repo.finish_run(session, run_id, "extraction_failed", attempts, "invalid_model_output")
        for claim in claims.values():
            await repo.finish_extraction(session, claim, status="failed", run_id=run_id,
                                         provider=extractor.provider, model=extractor.model, created=0, skipped=0)
        await write_audit_event(
            session, action="facts.extraction_failed", actor_user_id=user_id, actor_role="lawyer",
            object_type="ai_run", object_id=run_id, case_id=case_id, ip_address=None, user_agent=None,
            request_id=None, details={"attempts": attempts, "pages": pages},
        )


async def run_extraction(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    case_id: UUID,
    organization_id: UUID,
    user_id: UUID,
    document_ids: list[UUID] | None,
    extractor: FactExtractor,
    replace_drafts: bool = False,
) -> ExtractionResult:
    """Extract every fact from each selected document, once per document version.

    A document that already has a running or successful extraction for its current page
    versions is skipped (409 when nothing is left to do). replace_drafts is the explicit
    lawyer action: it re-reads the document and, once the new facts are ready, rejects only
    that document's unconfirmed AI drafts; confirmed and edited facts stay and are not repeated.
    """
    async with user_transaction(session_factory, user_id) as session:
        run_id, targets, claims, existing, already_done = await _plan_extraction(
            session, case_id, organization_id, user_id, document_ids, replace_drafts, extractor)
    pages_total = sum(len(p) for p in targets.values())

    index = DuplicateIndex()
    for fact in existing:
        index.add(fact["category"], fact["statement"], fact["sources"])
    by_page = {(p.document_id, p.page_no): p for doc_pages in targets.values() for p in doc_pages}
    planned: list[dict[str, Any]] = []
    skipped: dict[UUID, int] = {d: 0 for d in targets}
    attempts_total = 0
    for document_id, doc_pages in targets.items():
        for batch in batch_pages(doc_pages):  # the whole document, in order, merged below
            output, attempts = await _run_extractor(extractor, batch)
            attempts_total += attempts
            if output is None:
                await _fail_extraction(session_factory, user_id, case_id, run_id, claims, extractor,
                                       attempts_total, pages_total)
                return ExtractionResult(run_id, "extraction_failed", attempts_total, pages_total, [], 0)
            batch_origin = getattr(extractor, "last_origin", extractor.origin)
            batch_by_page = {(p.document_id, p.page_no): p for p in batch}
            for fact in output.facts:
                sources = [s.model_dump() for s in fact.sources]
                if index.is_duplicate(fact.category, fact.statement, sources):
                    skipped[document_id] += 1
                    continue
                index.add(fact.category, fact.statement, sources)
                source_check, checked = check_sources(fact.statement_type, sources, batch_by_page)
                planned.append({"fact": fact, "source_check": source_check, "sources": checked,
                                "origin": batch_origin, "document_id": document_id})

    fact_ids: list[UUID] = []
    created: dict[UUID, int] = {d: 0 for d in targets}
    replaced_total = 0
    async with user_transaction(session_factory, user_id) as session:
        if replace_drafts:
            for document_id in targets:
                rejected = await repo.reject_document_drafts(
                    session, case_id, document_id, user_id, "superseded by re-extraction")
                replaced_total += len(rejected)
        for item in planned:
            fact = item["fact"]
            fact_id = await repo.insert_fact(session, {
                "case_id": case_id, "organization_id": organization_id, "lineage_id": uuid4(), "version": 1,
                "supersedes_id": None, "category": fact.category, "statement": fact.statement,
                "attributes": fact.attributes.model_dump(exclude_none=True),
                "statement_type": fact.statement_type, "fact_status": "undisputed", "origin": item["origin"],
                "source_check": item["source_check"], "extraction_run_id": run_id, "created_by": user_id,
                "normalized_hash": statement_hash(fact.statement, item["sources"]),
            })
            for source in item["sources"]:
                await _insert_page_source(session, fact_id, case_id, organization_id, source, by_page)
            fact_ids.append(fact_id)
            created[item["document_id"]] += 1
        await repo.finish_run(session, run_id, "succeeded", attempts_total, None)
        for document_id, claim in claims.items():
            await repo.finish_extraction(session, claim, status="succeeded", run_id=run_id,
                                         provider=extractor.provider, model=extractor.model,
                                         created=created[document_id], skipped=skipped[document_id])
        failed = sum(1 for i in planned if i["source_check"] == "failed")
        await write_audit_event(
            session, action="facts.extracted", actor_user_id=user_id, actor_role="lawyer", object_type="ai_run",
            object_id=run_id, case_id=case_id, ip_address=None, user_agent=None, request_id=None,
            details={"facts": len(fact_ids), "source_check_failed": failed, "pages": pages_total,
                     "attempts": attempts_total, "origin": extractor.origin,
                     "documents": len(targets), "duplicates_skipped": sum(skipped.values()),
                     "replace_drafts": replace_drafts, "drafts_replaced": replaced_total,
                     "fallback_batches": getattr(extractor, "fallbacks", 0)},
        )
    return ExtractionResult(run_id, "succeeded", attempts_total, pages_total, fact_ids, failed,
                            sum(skipped.values()), len(targets), already_done, replaced_total)


async def _insert_page_source(session, fact_id, case_id, organization_id, source, by_page) -> None:
    page = by_page.get((UUID(str(source["document_id"])), source["page_no"]))
    if page is None:
        # The page is not in this case's processed pages: keep the claim visible but unverifiable.
        await repo.insert_source(session, {
            "fact_id": fact_id, "case_id": case_id, "organization_id": organization_id,
            "source_kind": "lawyer_note", "document_id": None, "page_id": None, "page_no": None,
            "quote": source["quote"][:2000], "quote_check": "not_applicable",
            "quote_start": None, "quote_end": None, "quote_match": None,
        })
        return
    await repo.insert_source(session, {
        "fact_id": fact_id, "case_id": case_id, "organization_id": organization_id,
        "source_kind": "document_page", "document_id": page.document_id, "page_id": page.page_id,
        "page_no": page.page_no, "quote": source["quote"][:2000], "quote_check": source["quote_check"],
        "quote_start": source.get("quote_start"), "quote_end": source.get("quote_end"),
        "quote_match": source.get("quote_match"),
    })


async def _pages_for_sources(session: AsyncSession, case_id: UUID, sources: list[FactSourceIn]) -> dict:
    ids = list({s.document_id for s in sources}) or None
    rows = await docs.current_pages(session, case_id, ids) if sources else []
    return {(r["document_id"], r["page_no"]): PageInput(r["id"], r["document_id"], r["page_no"], r["version"], r["text"])
            for r in rows}


async def create_lawyer_fact(session: AsyncSession, *, case_id: UUID, organization_id: UUID, user_id: UUID,
                             payload, lineage_id: UUID | None = None, version: int = 1,
                             supersedes_id: UUID | None = None) -> UUID:
    pages = await _pages_for_sources(session, case_id, payload.sources)
    missing = [(str(src.document_id), src.page_no) for src in payload.sources
               if (src.document_id, src.page_no) not in pages]
    if missing:
        raise FactError(422, f"Cited pages are not processed pages of this case: {missing}")
    source_check, sources = check_sources(payload.statement_type, [s.model_dump() for s in payload.sources], pages)
    fact_id = await repo.insert_fact(session, {
        "case_id": case_id, "organization_id": organization_id, "lineage_id": lineage_id or uuid4(),
        "version": version, "supersedes_id": supersedes_id, "category": payload.category,
        "statement": payload.statement, "attributes": payload.attributes.model_dump(exclude_none=True),
        "statement_type": payload.statement_type, "fact_status": payload.fact_status, "origin": "lawyer",
        "source_check": source_check, "extraction_run_id": None, "created_by": user_id,
        "normalized_hash": statement_hash(payload.statement, sources),
    })
    for source in sources:
        await _insert_page_source(session, fact_id, case_id, organization_id, source, pages)
    return fact_id


async def edit_fact(session: AsyncSession, *, case_id: UUID, organization_id: UUID, user_id: UUID,
                    current: dict, payload) -> UUID:
    """Insert version n+1. Statement or source changes make it a lawyer fact."""
    if not current["is_current"]:
        raise FactError(409, "Only the current version can be edited.")
    changes = payload.model_dump(exclude_unset=True)
    content_changed = any(k in changes for k in ("statement", "sources", "statement_type"))
    if not await repo.retire_fact(session, current["id"]):
        raise FactError(409, "The fact was changed by someone else; reload and try again.")

    if content_changed:
        from app.facts.schemas import FactAttributes, FactCreateRequest

        base_sources = [FactSourceIn(document_id=s["document_id"], page_no=s["page_no"], quote=s["quote"])
                        for s in current["sources"] if s["source_kind"] == "document_page"]
        merged = FactCreateRequest(
            category=changes.get("category", current["category"]),
            statement=changes.get("statement", current["statement"]),
            statement_type=changes.get("statement_type", "lawyer_entered"),
            attributes=payload.attributes if "attributes" in changes else FactAttributes(**current["attributes"]),
            fact_status=changes.get("fact_status", current["fact_status"]),
            sources=payload.sources if "sources" in changes else base_sources,
        )
        return await create_lawyer_fact(
            session, case_id=case_id, organization_id=organization_id, user_id=user_id, payload=merged,
            lineage_id=current["lineage_id"], version=current["version"] + 1, supersedes_id=current["id"],
        )

    # Metadata-only edit: provenance, statement type and sources carry over unchanged.
    fact_id = await repo.insert_fact(session, {
        "case_id": case_id, "organization_id": organization_id, "lineage_id": current["lineage_id"],
        "version": current["version"] + 1, "supersedes_id": current["id"],
        "category": changes.get("category", current["category"]), "statement": current["statement"],
        "attributes": (payload.attributes.model_dump(exclude_none=True) if "attributes" in changes
                       else current["attributes"]),
        "statement_type": current["statement_type"], "fact_status": changes.get("fact_status", current["fact_status"]),
        "origin": current["origin"], "source_check": current["source_check"],
        "extraction_run_id": current["extraction_run_id"], "created_by": user_id,
    })
    for source in current["sources"]:
        await repo.insert_source(session, {
            "fact_id": fact_id, "case_id": case_id, "organization_id": organization_id,
            "source_kind": source["source_kind"], "document_id": source["document_id"],
            "page_id": source["page_id"], "page_no": source["page_no"], "quote": source["quote"],
            "quote_check": source["quote_check"], "quote_start": source.get("quote_start"),
            "quote_end": source.get("quote_end"), "quote_match": source.get("quote_match"),
        })
    return fact_id


async def review(session: AsyncSession, *, current: dict, status: str, user_id: UUID, note: str | None) -> None:
    if not current["is_current"]:
        raise FactError(409, "Only the current version can be reviewed.")
    if current["review_status"] != "draft":
        raise FactError(409, "This version was already reviewed; edit it to create a new draft version.")
    if (status == "lawyer_reviewed" and current["statement_type"] == "document_says"
            and current["source_check"] != "passed"):
        raise FactError(409, QUOTE_NOT_FOUND + ": The quote was not found on the cited page; "
                             "edit the fact or its source first.")
    if not await repo.review_fact(session, current["id"], status, user_id, note):
        raise FactError(409, "The fact was changed by someone else; reload and try again.")


def fact_set_hash(facts: list[dict]) -> str:
    return hashlib.sha256(",".join(sorted(str(f["id"]) for f in facts)).encode()).hexdigest()


def _counts(facts: list[dict]) -> dict:
    return {
        "total": len(facts),
        "draft": sum(f["review_status"] == "draft" for f in facts),
        "confirmed": sum(f["review_status"] == "lawyer_reviewed" for f in facts),
        "rejected": sum(f["review_status"] == "lawyer_rejected" for f in facts),
        "verified": sum(
            f["source_check"] == "passed" and any(s["quote_check"] == "passed" for s in f["sources"])
            for f in facts
        ),
    }


def _home_document(fact: dict) -> UUID | None:
    for source in fact["sources"]:
        if source["source_kind"] == "document_page" and source["document_id"]:
            return source["document_id"]
    return None


def _position(fact: dict, document_id: UUID) -> tuple:
    cited = [s for s in fact["sources"] if s["document_id"] == document_id and s["page_no"] is not None]
    first = min(cited, key=lambda s: (s["page_no"], s["quote_start"] if s["quote_start"] is not None else 10**9))
    return (first["page_no"], first["quote_start"] if first["quote_start"] is not None else 10**9,
            fact["created_at"], str(fact["id"]))


def _extraction_info(extraction: dict | None, current_hash: bytes | None) -> dict:
    if extraction is None:
        state = "none"
    elif extraction["status"] == "running":
        state = "running"
    else:
        state = "done" if current_hash is not None and bytes(extraction["content_hash"]) == current_hash else "outdated"
    return {
        "state": state,
        "extracted_at": (extraction["finished_at"] or extraction["created_at"]) if extraction else None,
        "provider": extraction["provider"] if extraction else None,
        "model": extraction["model"] if extraction else None,
        "facts_created": extraction["facts_created"] if extraction else 0,
        "facts_skipped": extraction["facts_skipped"] if extraction else 0,
    }


async def facts_by_document(session: AsyncSession, case_id: UUID) -> dict:
    """Every current fact grouped under the document it cites; manual facts in their own group."""
    documents = await repo.case_documents(session, case_id)
    facts = await repo.list_facts(session, case_id, None, None, True)
    extractions = await repo.latest_extractions(session, case_id)
    page_rows = await docs.current_pages(session, case_id, None)
    hashes = {d: document_content_hash([PageInput(r["id"], r["document_id"], r["page_no"], r["version"], r["text"])
                                        for r in page_rows if r["document_id"] == d and r["text"].strip()])
              for d in {r["document_id"] for r in page_rows if r["text"].strip()}}
    known = {d["id"] for d in documents}
    by_doc: dict[UUID, list[dict]] = {d["id"]: [] for d in documents}
    manual: list[dict] = []
    for fact in facts:
        home = _home_document(fact)
        (by_doc[home] if home in known else manual).append(fact)
    groups = []
    for doc in documents:
        doc_facts = sorted(by_doc[doc["id"]], key=lambda f: _position(f, doc["id"]))
        groups.append({
            "document": {**{k: doc[k] for k in ("id", "title", "uploaded_at", "page_count", "processing_status")},
                         "filename": doc["original_filename"], "ready": doc["id"] in hashes},
            "extraction": _extraction_info(extractions.get(doc["id"]), hashes.get(doc["id"])),
            "counts": _counts(doc_facts),
            "facts": doc_facts,
        })
    manual.sort(key=lambda f: (f["created_at"], str(f["id"])))
    return {"case_id": case_id, "documents": groups,
            "lawyer_entered": {"counts": _counts(manual), "facts": manual}}
