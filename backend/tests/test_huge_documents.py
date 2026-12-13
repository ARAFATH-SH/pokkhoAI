"""Huge documents: 100 MB / 1,000-page / per-case limits, streaming, ETA, AI-quota pause, storage guard.

All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import asyncio
import io
import logging
import tempfile
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.datastructures import Headers

from app.admin.storage import check_database_size
from app.database import create_database_engine, user_transaction
from app.documents import repository as docs
from app.documents.schemas import DocumentResponse
from app.documents.upload_stream import spool_upload
from app.documents.validation import DocumentRejected
from app.facts import service as facts
from app.main import create_app
from tests.large_pdf import build_pdf, page_sentence
from tests.step_c_helpers import ORIGIN, lawyer_with_case, sample_pdf, upload
from tests.test_facts import facts_url
from tests.test_large_documents import chunk_extractor, db_as_postgres, ready_document

MB = 1024 * 1024


def clone_client(api_client, **overrides) -> TestClient:
    """A second app instance with changed settings, signed in as the same user."""
    settings = api_client.app.state.settings.model_copy(update=overrides)
    app = create_app(settings)
    app.state.llm_override = getattr(api_client.app.state, "llm_override", None)  # same test doubles
    app.state.fact_extractor = getattr(api_client.app.state, "fact_extractor", None)
    client = TestClient(app, base_url="https://testserver")
    client.__enter__()
    client.cookies.update(api_client.cookies)
    return client


def insert_filler(case_id: str, user_id: UUID, count: int, pages_each: int) -> None:
    """Documents rows straight into the database (superuser): fast way to fill a case."""
    organization = db_as_postgres(f"SELECT organization_id FROM cases WHERE id = '{case_id}'")[0][0]
    values = ",".join(
        f"('{uuid4()}','{case_id}','{organization}','SAMPLE_DATA_NOT_REAL_LAW filler {i}','filler{i}.pdf',"
        f"'application/pdf',1000,decode('{uuid4().hex}{uuid4().hex}','hex'),'cases/x/{uuid4()}',{pages_each},"
        f"'not_configured','ready','{user_id}')" for i in range(count))
    db_as_postgres(
        "INSERT INTO documents (id, case_id, organization_id, title, original_filename, mime_type, size_bytes, "
        "sha256, storage_key, page_count, scan_status, processing_status, uploaded_by) VALUES " + values)


# ------------------------------------------------------------------ limits
def test_101_mb_file_is_rejected(api_client):
    _, case_id = lawyer_with_case(api_client, "huge-101mb")
    response = upload(api_client, case_id, b"%PDF-" + b"0" * (101 * MB))
    assert response.status_code == 413


def test_file_just_under_the_limit_passes_the_size_check(api_client):
    """100 MB of junk is not refused for its size: it gets as far as the PDF check."""
    _, case_id = lawyer_with_case(api_client, "huge-100mb")
    response = upload(api_client, case_id, b"%PDF-" + b"0" * (99 * MB))
    assert response.status_code == 422 and "unreadable_pdf" in response.json()["detail"]


def test_1001_pages_is_rejected_and_1000_is_not(api_client):
    _, case_id = lawyer_with_case(api_client, "huge-pages")
    rejected = upload(api_client, case_id, build_pdf(1001))
    assert rejected.status_code == 422
    assert "too_many_pages" in rejected.json()["detail"] and "1001 pages" in rejected.json()["detail"]
    accepted = upload(api_client, case_id, build_pdf(1000))
    assert accepted.status_code == 201 and accepted.json()["document"]["page_count"] == 1000


def test_the_101st_document_in_a_case_is_rejected(api_client):
    user_id, case_id = lawyer_with_case(api_client, "huge-101docs")
    insert_filler(case_id, user_id, 100, 1)
    response = upload(api_client, case_id, sample_pdf(["SAMPLE_DATA_NOT_REAL_LAW one more"]))
    assert response.status_code == 409 and response.json()["detail"].startswith("CASE_DOCUMENT_LIMIT")
    assert len(api_client.get(f"/api/v1/lawyer/cases/{case_id}/documents").json()) == 100


def test_case_total_past_10000_pages_is_rejected(api_client):
    user_id, case_id = lawyer_with_case(api_client, "huge-10kpages")
    insert_filler(case_id, user_id, 10, 999)  # 9,990 pages used
    over = upload(api_client, case_id, build_pdf(11))
    assert over.status_code == 409 and over.json()["detail"].startswith("CASE_PAGE_LIMIT")
    fits = upload(api_client, case_id, build_pdf(10))  # 10,000 exactly is allowed
    assert fits.status_code == 201


def test_parallel_uploads_cannot_bypass_the_document_limit(api_client):
    _, case_id = lawyer_with_case(api_client, "huge-parallel-docs")
    clients = [clone_client(api_client, max_documents_per_case=3) for _ in range(8)]
    payloads = [sample_pdf(["SAMPLE_DATA_NOT_REAL_LAW parallel"]) for _ in clients]  # MuPDF: not in threads
    try:
        with ThreadPoolExecutor(8) as pool:
            codes = list(pool.map(lambda pair: upload(pair[0], case_id, pair[1]).status_code,
                                  zip(clients, payloads)))
    finally:
        for client in clients:
            client.__exit__(None, None, None)
    assert sorted(codes) == [201] * 3 + [409] * 5
    assert len(api_client.get(f"/api/v1/lawyer/cases/{case_id}/documents").json()) == 3


def test_parallel_uploads_cannot_bypass_the_page_limit(api_client):
    _, case_id = lawyer_with_case(api_client, "huge-parallel-pages")
    clients = [clone_client(api_client, max_case_pages=25) for _ in range(6)]
    payloads = [build_pdf(10) for _ in clients]
    try:
        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(lambda pair: upload(pair[0], case_id, pair[1]).status_code,
                                  zip(clients, payloads)))
    finally:
        for client in clients:
            client.__exit__(None, None, None)
    assert sorted(codes) == [201] * 2 + [409] * 4  # 10 + 10 = 20 fits, a third 10 would make 30


def test_anonymous_requests_keep_the_small_body_limit(api_client):
    url = "/api/v1/lawyer/cases/00000000-0000-0000-0000-000000000001/documents"
    anonymous = TestClient(create_app(api_client.app.state.settings), base_url="https://testserver")
    with anonymous:
        no_session = anonymous.post(url, headers=ORIGIN, content=b"0" * (5 * MB))
        assert no_session.status_code == 413  # 5 MB without a session: refused by the 2 MB default
        with_cookie = anonymous.post(url, headers={**ORIGIN, "Cookie": "lc_session=not-a-real-session"},
                                     content=b"0" * (5 * MB))
        assert with_cookie.status_code != 413  # the larger upload limit applies, auth refuses it next


# ------------------------------------------------------------------ streaming
def test_large_upload_is_streamed_with_bounded_memory():
    size = 90 * MB

    async def run():
        source = tempfile.SpooledTemporaryFile(max_size=MB)
        block = b"\x00" * MB
        for _ in range(90):
            source.write(block)
        source.seek(0)
        file = UploadFile(file=source, size=size, filename="big.pdf", headers=Headers({}))
        with tempfile.TemporaryDirectory() as folder:
            tracemalloc.start()
            spooled = await spool_upload(file, folder, 100 * MB)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            return spooled, peak

    spooled, peak = asyncio.run(run())
    import hashlib

    assert spooled.size == size and spooled.sha256 == hashlib.sha256(b"\x00" * size).digest()
    assert peak < 8 * MB  # a few chunks, never the 90 MB file


def test_streaming_aborts_past_the_limit_without_reading_on():
    async def run(declared):
        source = io.BytesIO(b"0" * (6 * MB))
        file = UploadFile(file=source, size=declared, filename="x.pdf", headers=Headers({}))
        with tempfile.TemporaryDirectory() as folder:
            with pytest.raises(DocumentRejected) as error:
                await spool_upload(file, folder, 2 * MB)
        return error.value, source.tell()

    lying, position = asyncio.run(run(None))  # no declared size: the running count stops it
    assert lying.status_code == 413 and position <= 3 * MB  # stopped at the first chunk past 2 MB
    declared, position = asyncio.run(run(6 * MB))  # declared size: refused before reading anything
    assert declared.status_code == 413 and position == 0


# ------------------------------------------------------------------ ETA
def test_eta_comes_from_the_measured_page_speed():
    base = dict(id=uuid4(), case_id=uuid4(), title="t", original_filename="f.pdf", mime_type="application/pdf",
                size_bytes=1, doc_type=None, language=None, page_count=1000, scan_status="clean",
                processing_error=None, uploaded_by=uuid4(), uploaded_at="2026-01-01T00:00:00Z",
                processing_started_at=None, processed_at=None, pages_total=1000)
    working = DocumentResponse(**base, processing_status="processing", pages_done=400, page_seconds=2.5)
    assert working.eta_seconds == 1500  # 600 pages left x 2.5 s
    assert "page_seconds" not in working.model_dump()
    assert DocumentResponse(**base, processing_status="processing", pages_done=0).eta_seconds is None
    assert DocumentResponse(**base, processing_status="ready", pages_done=1000, page_seconds=2.5).eta_seconds is None


def test_api_reports_an_eta_while_a_document_is_processing(api_client):
    _, case_id = lawyer_with_case(api_client, "huge-eta")
    document = upload(api_client, case_id, build_pdf(3)).json()["document"]
    db_as_postgres(f"UPDATE documents SET processing_status = 'processing', pages_total = 3, pages_done = 1, "
                   f"page_seconds = 4.0 WHERE id = '{document['id']}'")
    row = api_client.get(f"/api/v1/lawyer/cases/{case_id}/documents/{document['id']}").json()
    assert row["eta_seconds"] == 8


# ------------------------------------------------------------------ AI quota: pause, do not fail
def quota_extractor(log, quota_from_chunk: int):
    healthy = chunk_extractor(log)

    class Extractor:
        origin, provider, model = "ai_mock", "mock", None

        def extract_batch(self, pages):
            if len(log) >= quota_from_chunk:
                request = httpx.Request("POST", "https://llm.invalid")
                raise httpx.HTTPStatusError("429", request=request, response=httpx.Response(429, request=request))
            return healthy.extract_batch(pages)

    return Extractor()


def test_quota_exhaustion_pauses_the_extraction_and_it_resumes_by_itself(api_client, local_app_user_database_url):
    user_id, case_id, document_id = ready_document(api_client, "huge-quota", pages=100)
    first_log: list[list[int]] = []
    second_log: list[list[int]] = []
    api_client.app.state.fact_extractor = quota_extractor(first_log, quota_from_chunk=4)
    try:
        response = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    finally:
        del api_client.app.state.fact_extractor
    assert response.status_code == 201 and response.json()["status"] == "paused_quota"

    info = api_client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]
    assert info["state"] == "paused_quota"                      # not failed
    assert info["pages_done"] == 40 and info["pages_total"] == 100 and info["chunks_done"] == 4
    assert info["resume_at"] is not None
    assert len(api_client.get(facts_url(case_id)).json()) == 40  # the finished chunks are kept
    again = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    assert again.status_code == 409 and "paused" in again.json()["detail"]

    async def worker_step(healthy):
        engine = create_database_engine(local_app_user_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as session:
                claimed = await docs.claim_next_extraction(session, 300)
                await session.commit()
            if healthy is None or claimed is None:
                return claimed, None
            done = await facts.execute_extraction(
                factory, extraction_id=claimed["id"], user_id=claimed["requested_by"], extractor=healthy,
                chunk_pages=10, chunk_delay=0)
            return early, done
        finally:
            await engine.dispose()

    db_as_postgres(f"UPDATE fact_extractions SET status = 'failed' WHERE status = 'paused_quota' "
                   f"AND case_id <> '{case_id}'")               # leftovers of other tests are not this job
    early, _ = asyncio.run(worker_step(None))
    assert early is None                                         # not due yet: the worker leaves it paused
    db_as_postgres(f"UPDATE fact_extractions SET resume_at = now() - interval '1 minute' "
                   f"WHERE status = 'paused_quota' AND case_id = '{case_id}'")  # the quota window passed
    _, done = asyncio.run(worker_step(chunk_extractor(second_log)))
    assert done["status"] == "succeeded" and done["chunks_done"] == 10 and done["facts_created"] == 100
    assert [c[0] for c in second_log] == [41, 51, 61, 71, 81, 91]  # continued at chunk 5
    stored = api_client.get(facts_url(case_id)).json()
    assert len(stored) == 100 and len({f["statement"] for f in stored}) == 100
    final = api_client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]
    assert final["state"] == "done" and final["pages_done"] == 100


def test_pause_survives_days_without_being_expired(api_client):
    """A paused extraction is never swept as 'stale running' while it waits for the quota."""
    _, case_id, _ = ready_document(api_client, "huge-days", pages=20)
    api_client.app.state.fact_extractor = quota_extractor([], quota_from_chunk=0)
    try:
        assert api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN,
                               json={}).json()["status"] == "paused_quota"
    finally:
        del api_client.app.state.fact_extractor
    db_as_postgres("UPDATE fact_extractions SET created_at = now() - interval '5 days' "
                   "WHERE status = 'paused_quota'")
    info = api_client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]
    assert info["state"] == "paused_quota"
    assert api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 409


# ------------------------------------------------------------------ storage guard
def make_admin(user_id: UUID) -> None:
    db_as_postgres(f"UPDATE users SET role = 'admin' WHERE id = '{user_id}'")


def test_admin_storage_endpoint_reports_size_and_per_case_text(api_client):
    user_id, case_id = lawyer_with_case(api_client, "huge-admin")
    upload(api_client, case_id, build_pdf(5))
    assert api_client.get("/api/v1/admin/storage").status_code == 403  # a lawyer is not an admin
    make_admin(user_id)
    response = api_client.get("/api/v1/admin/storage?limit=500")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["database_bytes"] > 0 and body["limit_bytes"] == 512 * MB and body["warning"] is False
    mine = next(c for c in body["cases"] if c["case_id"] == case_id)
    assert mine["pages"] == 5 and mine["text_bytes"] > 100 and mine["documents"] == 1
    assert "text" not in mine  # sizes only, never document text
    small = clone_client(api_client, db_size_limit_mb=1)
    try:
        flagged = small.get("/api/v1/admin/storage").json()
    finally:
        small.__exit__(None, None, None)
    assert flagged["warning"] is True and flagged["usage_ratio"] > 0.8


def test_storage_stats_function_refuses_non_admins(api_client):
    from sqlalchemy import text as sql

    user_id, _ = lawyer_with_case(api_client, "huge-admin-fn")

    async def run():
        engine = create_database_engine(api_client.app.state.settings.database_url)
        try:
            async with user_transaction(async_sessionmaker(engine), user_id) as session:
                await session.execute(sql("SELECT * FROM app.storage_stats()"))
        finally:
            await engine.dispose()

    with pytest.raises(Exception, match="admin only"):
        asyncio.run(run())


def test_warning_is_logged_when_usage_passes_the_threshold(api_client, caplog):
    settings = api_client.app.state.settings

    async def run(limit_mb):
        engine = create_database_engine(settings.database_url)
        try:
            return await check_database_size(async_sessionmaker(engine),
                                             settings.model_copy(update={"db_size_limit_mb": limit_mb}))
        finally:
            await engine.dispose()

    with caplog.at_level(logging.WARNING, logger="app.storage"):
        assert asyncio.run(run(1_000_000)) is False
        assert not [r for r in caplog.records if r.name == "app.storage"]
        assert asyncio.run(run(1)) is True
    assert any(r.getMessage() == "storage.database_near_limit" for r in caplog.records)
