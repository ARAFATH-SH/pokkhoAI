"""Cancel / resume / restart of fact extraction and OCR. All data is SAMPLE_DATA_NOT_REAL_LAW."""

import asyncio
import threading
import time

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database import create_database_engine
from app.documents import repository as docs
from app.documents.extraction import PageSource
from tests.large_pdf import build_pdf
from tests.step_c_helpers import ORIGIN, lawyer_with_case, upload
from tests.test_facts import facts_url
from tests.test_huge_documents import clone_client, quota_extractor
from tests.test_large_documents import (  # noqa: F401  (fixtures)
    background_client,
    chunk_extractor,
    db_as_postgres,
    doc_url,
    queued_client,
    ready_document,
    wait_for,
)


def ext_url(case_id, document_id, action) -> str:
    return doc_url(case_id, f"{document_id}/extraction/{action}")


def extraction_state(client, case_id) -> dict:
    return client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]


class Gate:
    """An extractor that holds chunk number `hold_at` until released, so a test can cancel mid-run."""

    def __init__(self, hold_at: int):
        self.log: list[list[int]] = []
        self.hold_at = hold_at
        self.release = threading.Event()
        self.entered = threading.Event()
        self.inner = chunk_extractor(self.log)
        self.origin, self.provider, self.model = "ai_mock", "mock", None

    def extract_batch(self, pages):
        if len(self.log) == self.hold_at and not self.release.is_set():
            self.entered.set()
            self.release.wait(30)
        return self.inner.extract_batch(pages)


def started_job(client, label, pages=50, hold_at=1):
    """A document of `pages` pages whose extraction is held inside chunk `hold_at` (0-based)."""
    user_id, case_id = lawyer_with_case(client, label)
    document = upload(client, case_id, build_pdf(pages)).json()["document"]
    wait_for(lambda: client.get(doc_url(case_id, document["id"])).json()["processing_status"],
             lambda s: s == "ready")
    gate = Gate(hold_at)
    client.app.state.fact_extractor = gate
    assert client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 201
    assert gate.entered.wait(20), "the extraction never reached the held chunk"
    return case_id, document["id"], gate


def audit_actions(case_id) -> list[str]:
    return [r[0] for r in db_as_postgres(
        f"SELECT action FROM audit_logs WHERE case_id = '{case_id}' ORDER BY occurred_at")]


def test_cancel_stops_between_chunks_keeps_drafts_releases_the_lock_and_is_idempotent(background_client):
    client = background_client
    case_id, document_id, gate = started_job(client, "cancel-run")

    first = client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    assert first.status_code == 200, first.text
    assert first.json()["extraction_state"] == "cancelling" and first.json()["already_requested"] is False
    assert extraction_state(client, case_id)["state"] == "cancelling"
    # a second click while it is stopping is harmless, and a new extraction is still refused (lock held)
    again = client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    assert again.status_code == 200 and again.json()["already_requested"] is True
    assert client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 409

    gate.release.set()                                   # the chunk in flight finishes and is stored whole
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "cancelled")
    info = extraction_state(client, case_id)
    assert info["chunks_done"] == 2 and info["chunks_total"] == 5 and info["facts_created"] == 20
    assert len(gate.log) == 2                            # chunk 3 never began
    facts = client.get(facts_url(case_id)).json()
    assert len(facts) == 20 and all(f["review_status"] == "draft" and f["from_cancelled_extraction"] for f in facts)
    assert client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN).json()["already_requested"] is True
    actions = audit_actions(case_id)
    assert "facts.extraction_cancel_requested" in actions and "facts.extraction_cancelled" in actions
    who = db_as_postgres(f"SELECT actor_user_id IS NOT NULL, actor_role FROM audit_logs WHERE case_id = '{case_id}' "
                         "AND action = 'facts.extraction_cancel_requested'")
    assert who == [(True, "lawyer")]
    # a plain extraction would silently redo work: it is refused with the way forward
    plain = client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    assert plain.status_code == 409 and plain.json()["detail"].startswith("EXTRACTION_CANCELLED")


def test_resume_continues_from_the_last_finished_chunk_without_duplicates(background_client):
    client = background_client
    case_id, document_id, gate = started_job(client, "cancel-resume")
    client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    gate.release.set()
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "cancelled")

    resumed = client.post(ext_url(case_id, document_id, "resume"), headers=ORIGIN)
    assert resumed.status_code == 200 and resumed.json()["resumed"] == "extraction"
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "done")
    assert [c[0] for c in gate.log] == [1, 11, 21, 31, 41]   # chunks 1-2 once, the rest after the resume
    facts = client.get(facts_url(case_id)).json()
    assert len(facts) == 50 and len({f["statement"] for f in facts}) == 50
    assert not any(f["from_cancelled_extraction"] for f in facts)  # the extraction completed: no longer "cancelled"
    assert "facts.extraction_resumed" in audit_actions(case_id)
    assert client.post(ext_url(case_id, document_id, "resume"), headers=ORIGIN).status_code == 409


def test_restart_replaces_only_unconfirmed_drafts_and_keeps_confirmed_ones(background_client):
    client = background_client
    case_id, document_id, gate = started_job(client, "cancel-restart")
    client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    gate.release.set()
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "cancelled")
    drafts = client.get(facts_url(case_id)).json()
    kept = drafts[0]
    confirmed = client.post(facts_url(case_id, f"/{kept['id']}/confirm"), headers=ORIGIN, json={})
    assert confirmed.status_code == 200, confirmed.text

    client.app.state.fact_extractor = chunk_extractor([])
    restart = client.post(facts_url(case_id, "/extractions"), headers=ORIGIN,
                          json={"document_ids": [document_id], "replace_drafts": True})
    assert restart.status_code == 201, restart.text
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "done")
    current = client.get(facts_url(case_id)).json()
    by_id = {f["id"]: f for f in current}
    assert by_id[kept["id"]]["review_status"] == "lawyer_reviewed"       # confirmed: untouched
    assert len(current) == 50 and len({f["statement"] for f in current}) == 50   # dedup: no copy of the confirmed one
    rejected = client.get(facts_url(case_id), params={"include_rejected": True}).json()
    assert sum(1 for f in rejected if f["review_status"] == "lawyer_rejected") == 19  # the old unconfirmed drafts


def test_paused_quota_job_is_cancelled_at_once_and_never_auto_resumes(api_client, local_app_user_database_url):
    _, case_id, document_id = ready_document(api_client, "cancel-paused", pages=50)
    api_client.app.state.fact_extractor = quota_extractor([], quota_from_chunk=2)
    try:
        run = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    finally:
        del api_client.app.state.fact_extractor
    assert run.json()["status"] == "paused_quota"
    cancelled = api_client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    assert cancelled.status_code == 200 and cancelled.json()["extraction_state"] == "cancelled"
    assert extraction_state(api_client, case_id)["state"] == "cancelled"
    db_as_postgres(f"UPDATE fact_extractions SET resume_at = now() - interval '1 hour' WHERE case_id = '{case_id}'")

    async def claim():
        engine = create_database_engine(local_app_user_database_url)
        try:
            async with async_sessionmaker(engine)() as session:
                row = await docs.claim_next_extraction(session, 300)
                await session.commit()
                return row
        finally:
            await engine.dispose()

    claimed = asyncio.run(claim())
    assert claimed is None or str(claimed["case_id"]) != case_id        # the worker does not pick it up
    assert db_as_postgres(f"SELECT status FROM fact_extractions WHERE case_id = '{case_id}'") == [("cancelled",)]
    assert len(api_client.get(facts_url(case_id)).json()) == 20          # finished chunks kept as drafts


def test_cancel_after_completion_and_for_foreign_documents_is_refused(api_client):
    _, case_id, document_id = ready_document(api_client, "cancel-done", pages=12)
    api_client.app.state.fact_extractor = chunk_extractor([])
    try:
        assert api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 201
    finally:
        del api_client.app.state.fact_extractor
    done = api_client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
    assert done.status_code == 409 and done.json()["detail"].startswith("NOTHING_TO_CANCEL")
    # this document id under another case is not found, and the facts stay untouched
    other = clone_client(api_client)
    other.cookies.clear()
    try:
        _, other_case = lawyer_with_case(other, "cancel-foreign")
        assert other.post(ext_url(other_case, document_id, "cancel"), headers=ORIGIN).status_code == 404
        assert other.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN).status_code in (403, 404)
    finally:
        other.__exit__(None, None, None)
    assert len(api_client.get(facts_url(case_id)).json()) == 12


def test_cancel_needs_the_same_origin_header(api_client):
    _, case_id, document_id = ready_document(api_client, "cancel-csrf", pages=3)
    assert api_client.post(ext_url(case_id, document_id, "cancel")).status_code in (400, 403)


def test_cancel_that_no_worker_finishes_is_settled_after_a_restart(queued_client, local_app_user_database_url):
    client = queued_client
    user_id, case_id = lawyer_with_case(client, "cancel-restart-server")
    document = upload(client, case_id, build_pdf(20)).json()["document"]
    cancelled = client.post(ext_url(case_id, document["id"], "cancel"), headers=ORIGIN)
    assert cancelled.json()["processing_state"] == "cancelled"            # queued: nothing runs, stops at once
    db_as_postgres(f"UPDATE documents SET processing_status = 'cancelling', processing_heartbeat_at = "
                   f"now() - interval '1 hour' WHERE id = '{document['id']}'")   # as if the server died mid-cancel

    async def settle():
        engine = create_database_engine(local_app_user_database_url)
        try:
            async with async_sessionmaker(engine)() as session:
                n = await docs.settle_cancelling(session, 300)
                await session.commit()
                return n
        finally:
            await engine.dispose()

    assert asyncio.run(settle()) >= 1
    assert client.get(doc_url(case_id, document["id"])).json()["processing_status"] == "cancelled"


def test_a_stuck_cancelling_extraction_is_settled_by_the_worker(background_client):
    client = background_client
    case_id, document_id, gate = started_job(client, "cancel-stuck")
    gate.release.set()
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] in ("done", "running"))
    # a leftover 'cancelling' row whose worker died long ago
    db_as_postgres(f"UPDATE fact_extractions SET status = 'cancelling', heartbeat_at = now() - interval '1 hour' "
                   f"WHERE case_id = '{case_id}' AND status IN ('running','succeeded')")
    wait_for(lambda: extraction_state(client, case_id), lambda e: e["state"] == "cancelled", timeout=30)


def test_ocr_cancel_stops_after_the_current_page_and_resume_finishes_the_rest(background_client, monkeypatch):
    client = background_client
    release, entered = threading.Event(), threading.Event()
    real_extract = PageSource.extract

    def held(self, page_no):
        if page_no == 3:
            entered.set()
            release.wait(30)
        return real_extract(self, page_no)

    monkeypatch.setattr(PageSource, "extract", held)
    user_id, case_id = lawyer_with_case(client, "cancel-ocr")
    document = upload(client, case_id, build_pdf(8)).json()["document"]
    assert entered.wait(20)
    cancel = client.post(ext_url(case_id, document["id"], "cancel"), headers=ORIGIN)
    assert cancel.status_code == 200 and cancel.json()["processing_state"] == "cancelling"
    assert client.get(doc_url(case_id, document["id"])).json()["processing_status"] == "cancelling"
    release.set()
    doc = wait_for(lambda: client.get(doc_url(case_id, document["id"])).json(),
                   lambda d: d["processing_status"] == "cancelled")[-1]
    assert doc["pages_done"] == 3                         # page 3 was stored whole, page 4 never began
    assert "document.processing_cancelled" in audit_actions(case_id)
    assert db_as_postgres(f"SELECT count(*) FROM extracted_pages WHERE document_id = '{document['id']}'") == [(3,)]

    assert client.post(ext_url(case_id, document["id"], "resume"), headers=ORIGIN).json()["resumed"] == "processing"
    done = wait_for(lambda: client.get(doc_url(case_id, document["id"])).json(),
                    lambda d: d["processing_status"] in ("ready", "needs_review"))[-1]
    assert done["pages_done"] == 8
    assert db_as_postgres(f"SELECT count(*), count(DISTINCT page_no) FROM extracted_pages "
                          f"WHERE document_id = '{document['id']}'") == [(8, 8)]


def test_another_session_of_the_case_sees_the_new_status(background_client):
    client = background_client
    case_id, document_id, gate = started_job(client, "cancel-visible")
    colleague = clone_client(client)          # a second browser session on the same case
    try:
        client.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
        assert extraction_state(colleague, case_id)["state"] == "cancelling"
        gate.release.set()
        wait_for(lambda: extraction_state(colleague, case_id), lambda e: e["state"] == "cancelled")
    finally:
        colleague.__exit__(None, None, None)
