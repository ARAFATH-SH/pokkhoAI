"""Background processing against an S3-level fake: multipart and presigned flows, and failure reporting.

The real minio client talks HTTP to tests/fake_s3.py, so object reads, temp files and renames in the
worker run as they do against B2. All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fake_s3 import FakeS3
from tests.large_pdf import build_pdf
from tests.step_c_helpers import ORIGIN, lawyer_with_case, upload
from tests.support.fake_llm import FakeLLM
from tests.support.mock_extractor import MockFactExtractor
from tests.test_large_documents import doc_url, wait_for
from app.config import Settings

TERMINAL = ("ready", "needs_review", "failed", "rejected")


@pytest.fixture
def s3():
    with FakeS3() as fake:
        yield fake


@pytest.fixture
def worker_client(local_app_user_database_url, s3):
    """A server like Render: background worker on, storage = the fake S3."""
    settings = Settings(
        app_env="test", database_url=local_app_user_database_url, app_origin="http://localhost:3000",
        session_cookie_secure=True, llm_provider="ollama", llm_approved_providers="ollama", llm_fallback_chain="ollama",
        extraction_chunk_delay_seconds=0, worker_poll_seconds=0.2, process_documents_inline=False,
        worker_enabled=True, minio_endpoint=s3.endpoint, minio_access_key="k", minio_secret_key="s",
        minio_bucket=s3.bucket, minio_secure=False, minio_region="us-east-1")
    app = create_app(settings)
    app.state.llm_override, app.state.fact_extractor = FakeLLM(), MockFactExtractor()
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def wait_processed(client, case_id, document_id):
    return wait_for(lambda: client.get(doc_url(case_id, document_id)).json(),
                    lambda d: d["processing_status"] in TERMINAL, timeout=90)[-1]


def test_multipart_upload_is_processed_in_the_background(worker_client, s3):
    _, case_id = lawyer_with_case(worker_client, "bg-multipart")
    response = upload(worker_client, case_id, build_pdf(5, scanned={2, 4}))
    assert response.status_code == 201 and response.json()["document"]["processing_status"] in ("queued", "processing")
    document = wait_processed(worker_client, case_id, response.json()["document"]["id"])
    assert document["processing_status"] in ("ready", "needs_review"), document
    assert document["pages_done"] == document["pages_total"] == 5 and document["processing_error"] is None
    assert ("GET", f"/{s3.bucket}/cases/{case_id}/documents/{document['id']}") in s3.requests  # read from storage


def test_storage_read_failure_is_stored_with_its_real_class_and_message(worker_client, s3, caplog):
    _, case_id = lawyer_with_case(worker_client, "bg-s3-fail")
    response = upload(worker_client, case_id, build_pdf(2))
    document_id = response.json()["document"]["id"]
    s3.fail["GET"] = (403, "AccessDenied")   # e.g. a B2 key without read permission (not retried by the client)
    s3.fail["HEAD"] = (403, "AccessDenied")
    with caplog.at_level("WARNING", logger="app.documents"):
        document = wait_processed(worker_client, case_id, document_id)
    assert document["processing_status"] == "failed" and document["processing_error"] == "extraction_error"
    assert document["pages_total"] is None                              # failed before the file could be opened
    detail = document["processing_error_detail"]
    assert detail.startswith("S3Error") and "AccessDenied" in detail  # the real exception, not a bare code
    record = next(r for r in caplog.records if r.getMessage() == "document.processing_failed")
    assert record.document_id == document_id and record.error_type == "S3Error"
    assert "SAMPLE_DATA_NOT_REAL_LAW" not in detail                     # never document text


def test_damaged_pdf_reports_the_pdf_error(worker_client, s3):
    _, case_id = lawyer_with_case(worker_client, "bg-damaged")
    document_id = upload(worker_client, case_id, build_pdf(3)).json()["document"]["id"]
    s3.objects[f"cases/{case_id}/documents/{document_id}"] = b"%PDF-1.7 truncated nonsense"
    document = wait_processed(worker_client, case_id, document_id)
    assert document["processing_status"] == "failed" and document["processing_error"] == "extraction_error"
    assert "no objects found" in document["processing_error_detail"] or "Error" in document["processing_error_detail"]
