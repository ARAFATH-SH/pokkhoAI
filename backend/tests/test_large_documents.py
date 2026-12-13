"""Large documents: limits, background OCR with progress, resume after a restart, chunked extraction.

All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg2 import connect
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.database import create_database_engine, user_transaction
from app.documents import repository as docs
from app.documents.extraction import PageSource
from app.documents.processing import process_document
from app.documents.storage import get_store
from app.documents.validation import DocumentRejected, validate_upload
from app.facts import service as facts
from app.main import create_app
from tests.large_pdf import SAMPLE, build_pdf, marker, page_sentence
from tests.step_c_helpers import ORIGIN, lawyer_with_case, upload
from tests.support.fake_llm import FakeLLM
from tests.support.mock_extractor import MockFactExtractor
from tests.test_facts import facts_url


class SimulatedCrash(BaseException):
    """Stands in for a killed process: not an Exception, so no handler swallows it."""


def settings_for(database_url: str, **overrides) -> Settings:
    import os

    return Settings(
        app_env="test", database_url=database_url, app_origin="http://localhost:3000",
        session_cookie_secure=True, minio_bucket=os.getenv("TEST_MINIO_BUCKET") or None,
        llm_provider="ollama", llm_approved_providers="ollama", llm_fallback_chain="ollama", extraction_chunk_delay_seconds=0,
        worker_poll_seconds=0.2, **overrides)


@pytest.fixture
def background_client(local_app_user_database_url):
    """A server like production: upload returns at once and the in-process worker does the work."""
    app = create_app(settings_for(local_app_user_database_url, process_documents_inline=False,
                                  worker_enabled=True))
    app.state.llm_override, app.state.fact_extractor = FakeLLM(), MockFactExtractor()
    with TestClient(app, base_url="https://testserver") as client:
        yield client


@pytest.fixture
def queued_client(local_app_user_database_url):
    """Uploads stay 'queued': tests drive process_document / the worker steps by hand."""
    app = create_app(settings_for(local_app_user_database_url, process_documents_inline=False,
                                  worker_enabled=False))
    app.state.llm_override, app.state.fact_extractor = FakeLLM(), MockFactExtractor()
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def doc_url(case_id, document_id="") -> str:
    return f"/api/v1/lawyer/cases/{case_id}/documents/{document_id}".rstrip("/")


def wait_for(fetch, done, timeout=240.0, interval=0.15):
    seen, started = [], time.time()
    while time.time() - started < timeout:
        value = fetch()
        seen.append(value)
        if done(value):
            return seen
        time.sleep(interval)
    raise AssertionError(f"timed out; last value {seen[-1]!r}")


def db_as_postgres(sql: str):
    with connect(host="localhost", port=5433, user="postgres", password="local-development-placeholder",
                 dbname="legal_copilot_test") as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall() if cur.description else None


# ------------------------------------------------------------- limits
def test_limits_300_pages_and_50_mb_with_clear_messages():
    assert validate_upload(build_pdf(300), 300).page_count == 300
    with pytest.raises(DocumentRejected) as pages:
        validate_upload(build_pdf(301), 300)
    assert pages.value.code == "too_many_pages" and "301 pages" in str(pages.value) and "300" in str(pages.value)
    big = b"%PDF-" + b"0" * (50 * 1024 * 1024)
    with pytest.raises(DocumentRejected) as size:
        validate_upload(big, 300, 50 * 1024 * 1024)
    assert size.value.status_code == 413 and "50 MB" in str(size.value)
    with pytest.raises(DocumentRejected):  # the limit is configurable
        validate_upload(build_pdf(5), 300, 100)
    assert Settings().max_pdf_pages == 1000 and Settings().max_upload_mb == 100


# ------------------------------------------------------------- background OCR with progress
def test_100_page_mixed_pdf_processes_in_background_with_progress(background_client):
    client = background_client
    _, case_id = lawyer_with_case(client, "large-100")
    scanned = set(range(5, 101, 5))  # 20 scanned pages among 80 text-layer pages
    started = time.time()
    response = upload(client, case_id, build_pdf(100, scanned))
    assert response.status_code == 201, response.text
    assert time.time() - started < 10  # returns at once, not after OCR
    document = response.json()["document"]
    assert document["processing_status"] in ("queued", "processing")

    seen = wait_for(lambda: client.get(doc_url(case_id, document["id"])).json(),
                    lambda d: d["processing_status"] in ("ready", "needs_review", "failed"))
    final = seen[-1]
    assert final["processing_status"] in ("ready", "needs_review"), final
    assert final["pages_total"] == 100 and final["pages_done"] == 100 and final["page_count"] == 100
    assert final["failed_pages"] == []
    counters = [d["pages_done"] for d in seen]
    assert counters == sorted(counters)                       # never goes backwards
    assert len(set(counters)) >= 4 and 0 < min(c for c in counters if c) < 100  # visible in between
    assert any(d.get("eta_seconds") is not None for d in seen)  # an ETA from the measured speed

    late_text = client.get(doc_url(case_id, f"{document['id']}/pages/87")).json()["current"]
    assert late_text["source_method"] == "text_layer" and marker(87) in late_text["text"]
    ocr_page = client.get(doc_url(case_id, f"{document['id']}/pages/85")).json()["current"]
    assert ocr_page["source_method"] == "ocr" and "0085" in ocr_page["text"].replace(" ", "")


# ------------------------------------------------------------- restart resumes at the last page
def test_restart_mid_document_resumes_at_the_last_finished_page(queued_client, local_app_user_database_url):
    client = queued_client
    user_id, case_id = lawyer_with_case(client, "large-resume")
    document = upload(client, case_id, build_pdf(100)).json()["document"]
    assert document["processing_status"] == "queued"
    document_id = UUID(document["id"])
    settings = client.app.state.settings
    calls: list[int] = []
    real_extract = PageSource.extract

    def crashing(self, page_no):
        calls.append(page_no)
        if page_no == 40:
            raise SimulatedCrash
        return real_extract(self, page_no)

    async def run(extract_patch):
        engine = create_database_engine(local_app_user_database_url)
        try:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            with patch.object(PageSource, "extract", extract_patch):
                return await process_document(factory, document_id=document_id, case_id=UUID(case_id),
                                              acting_user_id=user_id, store=get_store(settings), settings=settings)
        finally:
            await engine.dispose()

    with pytest.raises(SimulatedCrash):
        asyncio.run(run(crashing))
    state = client.get(doc_url(case_id, document["id"])).json()
    assert state["processing_status"] == "processing" and state["pages_done"] == 39  # nothing lost

    db_as_postgres(f"UPDATE documents SET processing_heartbeat_at = now() - interval '1 hour' "
                   f"WHERE id = '{document_id}'")  # the lease expired: the worker takes it over
    claimed = asyncio.run(_claim(local_app_user_database_url, settings))
    assert claimed and claimed["id"] == document_id

    resumed_calls: list[int] = []

    def counting(self, page_no):
        resumed_calls.append(page_no)
        return real_extract(self, page_no)

    result = asyncio.run(run(counting))
    assert result.processing_status == "ready" and result.page_count == 100
    assert resumed_calls == list(range(40, 101))  # pages 1-39 were not read again
    final = client.get(doc_url(case_id, document["id"])).json()
    assert final["pages_done"] == final["pages_total"] == 100
    assert db_as_postgres(f"SELECT count(*), count(DISTINCT page_no) FROM extracted_pages "
                          f"WHERE document_id = '{document_id}'") == [(100, 100)]


async def _claim(database_url, settings):
    engine = create_database_engine(database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            row = await docs.claim_next_document(session, settings.job_lease_seconds)
            await session.commit()
            return row
    finally:
        await engine.dispose()


# ------------------------------------------------------------- failed pages are listed and retried
def test_failed_page_is_listed_and_retried_without_redoing_the_rest(api_client):
    _, case_id = lawyer_with_case(api_client, "large-retry")
    real_extract = PageSource.extract
    state = {"fail": True}

    def flaky(self, page_no):
        if page_no == 7 and state["fail"]:
            raise RuntimeError("render failed")
        return real_extract(self, page_no)

    with patch.object(PageSource, "extract", flaky):
        document = upload(api_client, case_id, build_pdf(12)).json()["document"]
    assert document["processing_status"] == "needs_review"
    assert document["failed_pages"] == [7] and document["pages_done"] == 12 and document["pages_total"] == 12
    assert api_client.get(doc_url(case_id, f"{document['id']}/pages/7")).status_code == 404

    state["fail"] = False
    retried_pages: list[int] = []

    def counting(self, page_no):
        retried_pages.append(page_no)
        return real_extract(self, page_no)

    with patch.object(PageSource, "extract", counting):
        response = api_client.post(doc_url(case_id, f"{document['id']}/retry-pages"), headers=ORIGIN, json={})
    assert response.status_code == 200, response.text
    assert retried_pages == [7]                                # only the failed page was read again
    again = response.json()
    assert again["processing_status"] == "ready" and again["failed_pages"] == [] and again["pages_done"] == 12
    assert marker(7) in api_client.get(doc_url(case_id, f"{document['id']}/pages/7")).json()["current"]["text"]
    assert api_client.post(doc_url(case_id, f"{document['id']}/retry-pages"), headers=ORIGIN,
                           json={}).status_code == 409   # nothing left to retry


# ------------------------------------------------------------- chunked fact extraction
def chunk_extractor(log: list[list[int]], crash_at: int | None = None, fail_chunks: set[int] | None = None):
    class Extractor:
        origin, provider, model = "ai_mock", "mock", None

        def extract_batch(self, pages):
            numbers = [p.page_no for p in pages]
            log.append(numbers)
            index = len(log) - 1
            if crash_at is not None and index == crash_at:
                raise SimulatedCrash
            if fail_chunks and index in fail_chunks:
                raise RuntimeError("all providers rate limited")
            return json.dumps({"facts": [{
                "category": "act_or_omission", "statement": f"{SAMPLE} payment recorded on page {p.page_no}.",
                "statement_type": "document_says", "attributes": {},
                "sources": [{"document_id": str(p.document_id), "page_no": p.page_no,
                             "quote": page_sentence(p.page_no)}]} for p in pages]})

    return Extractor()


def ready_document(client, label, pages=100):
    user_id, case_id = lawyer_with_case(client, label)
    document = upload(client, case_id, build_pdf(pages)).json()["document"]
    assert document["processing_status"] == "ready", document
    return user_id, case_id, document["id"]


def test_one_click_extracts_the_whole_document_in_chunks_and_cites_late_pages(api_client):
    _, case_id, document_id = ready_document(api_client, "large-chunks")
    log: list[list[int]] = []
    api_client.app.state.fact_extractor = chunk_extractor(log)
    try:
        response = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    finally:
        del api_client.app.state.fact_extractor
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "succeeded" and run["facts_created"] == 100 and run["pages_read"] == 100
    assert len(log) == 10 and all(len(chunk) <= 10 for chunk in log)         # chunks of at most 10 pages
    assert [p for chunk in log for p in chunk] == list(range(1, 101))         # in order, nothing missed
    late = next(f for f in run["facts"] if f["statement"].endswith("page 87."))
    assert late["sources"][0]["page_no"] == 87 and late["sources"][0]["quote_check"] == "passed"
    assert late["source_check"] == "passed" and marker(87) in late["sources"][0]["quote"]
    grouped = api_client.get(facts_url(case_id, "/by-document")).json()["documents"][0]
    assert grouped["extraction"]["state"] == "done" and grouped["extraction"]["chunks_done"] == 10
    assert api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 409


def test_extraction_resumes_from_the_last_finished_chunk(api_client, local_app_user_database_url):
    user_id, case_id, document_id = ready_document(api_client, "large-xresume")
    settings = api_client.app.state.settings
    first_log: list[list[int]] = []
    second_log: list[list[int]] = []

    async def scenario():
        engine = create_database_engine(local_app_user_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with user_transaction(factory, user_id) as session:
                organization_id = (await docs.case_status(session, UUID(case_id)))[1]
            crashing = chunk_extractor(first_log, crash_at=5)
            started = await facts.start_extraction(
                factory, case_id=UUID(case_id), organization_id=organization_id, user_id=user_id,
                document_ids=None, extractor=crashing, replace_drafts=False, inline=True, chunk_pages=10)
            with pytest.raises(SimulatedCrash):
                await facts.execute_extraction(factory, extraction_id=started.extraction_ids[0], user_id=user_id,
                                               extractor=crashing, chunk_pages=10, chunk_delay=0)
            async with user_transaction(factory, user_id) as session:
                from app.facts import repository as repo
                mid = await repo.get_extraction(session, started.extraction_ids[0])
            done = await facts.execute_extraction(
                factory, extraction_id=started.extraction_ids[0], user_id=user_id,
                extractor=chunk_extractor(second_log), chunk_pages=10, chunk_delay=0)
            return mid, done
        finally:
            await engine.dispose()

    mid, done = asyncio.run(scenario())
    assert mid["status"] == "running" and mid["chunks_done"] == 5 and mid["facts_created"] == 50
    assert done["status"] == "succeeded" and done["chunks_done"] == 10 and done["facts_created"] == 100
    assert [c[0] for c in second_log] == [51, 61, 71, 81, 91]   # chunks 0-4 were not extracted again
    stored = api_client.get(facts_url(case_id)).json()
    assert len(stored) == 100 and len({f["statement"] for f in stored}) == 100  # no duplicates after resume
    assert any(f["sources"][0]["page_no"] == 87 for f in stored)


def test_failed_chunk_makes_the_run_partial_and_re_extract_completes_it(api_client):
    _, case_id, _ = ready_document(api_client, "large-partial", pages=40)
    log: list[list[int]] = []
    api_client.app.state.fact_extractor = chunk_extractor(log, fail_chunks={1, 2, 3, 4})  # chain exhausted
    try:
        partial = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).json()
    finally:
        del api_client.app.state.fact_extractor
    assert partial["status"] == "partial"
    info = api_client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]
    assert info["state"] == "partial" and info["failed_chunks"] and info["chunks_done"] == info["chunks_total"] == 4

    repeat = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    assert repeat.status_code == 409 and "Re-extract" in repeat.json()["detail"]
    api_client.app.state.fact_extractor = chunk_extractor([])
    try:
        again = api_client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={"replace_drafts": True})
    finally:
        del api_client.app.state.fact_extractor
    assert again.status_code == 201 and again.json()["status"] == "succeeded" and again.json()["facts_created"] == 40


def test_calls_are_paced_between_chunks(api_client, local_app_user_database_url):
    user_id, case_id, _ = ready_document(api_client, "large-pace", pages=30)
    sleeps: list[float] = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    async def scenario():
        engine = create_database_engine(local_app_user_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with user_transaction(factory, user_id) as session:
                organization_id = (await docs.case_status(session, UUID(case_id)))[1]
            with patch("app.facts.service.asyncio.sleep", fake_sleep):
                return await facts.run_extraction(
                    factory, case_id=UUID(case_id), organization_id=organization_id, user_id=user_id,
                    document_ids=None, extractor=chunk_extractor([]), inline=True, chunk_pages=10,
                    chunk_delay=2.5)
        finally:
            await engine.dispose()

    result = asyncio.run(scenario())
    assert result.status == "succeeded" and sleeps == [2.5, 2.5]  # between 3 chunks, not after the last


# ------------------------------------------------------------- the worker runs extraction in the background
def test_background_extraction_runs_in_the_worker_and_blocks_a_second_click(background_client):
    client = background_client
    _, case_id = lawyer_with_case(client, "large-bgx")
    document = upload(client, case_id, build_pdf(30)).json()["document"]
    wait_for(lambda: client.get(doc_url(case_id, document["id"])).json()["processing_status"],
             lambda status: status == "ready")

    gate = {"hold": True}

    class Slow:
        origin, provider, model = "ai_mock", "mock", None

        def extract_batch(self, pages):
            while gate["hold"]:
                time.sleep(0.05)
            return chunk_extractor([]).extract_batch(pages)

    client.app.state.fact_extractor = Slow()
    response = client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    assert response.status_code == 201 and response.json()["status"] == "running"  # returned at once
    state = client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"]
    assert state["state"] == "running"
    second = client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={})
    assert second.status_code == 409 and second.json()["detail"].startswith("EXTRACTION_IN_PROGRESS")
    gate["hold"] = False
    wait_for(lambda: client.get(facts_url(case_id, "/by-document")).json()["documents"][0]["extraction"],
             lambda e: e["state"] == "done")
    assert len(client.get(facts_url(case_id)).json()) == 30


# ------------------------------------------------------------- memory
def test_scanned_pdf_ocr_memory_stays_bounded():
    """25 dense scanned pages through PageSource in a fresh process (the 100-page run is in the report)."""
    script = Path(__file__).resolve().parents[1] / "scripts" / "measure_ocr_memory.py"
    run = subprocess.run([sys.executable, str(script), "--pages", "25", "--dpi", "200"],
                         capture_output=True, text=True, check=True, timeout=300)
    report = json.loads(run.stdout)
    assert report["ocr_pages"] == 25
    assert report["combined_peak_mb"] < 400
    assert report["growth_first_to_last_quarter_mb"] < 20  # memory is freed after every page
