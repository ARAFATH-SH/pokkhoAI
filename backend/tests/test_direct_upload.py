"""Direct-to-storage uploads: intent -> PUT to storage -> finalize. Storage is a real MinIO (S3 API) in tests.

All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import asyncio
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database import create_database_engine
from app.documents.storage import MinioStore
from app.jobs import sweep_pending_uploads
from tests.large_pdf import build_pdf
from tests.step_c_helpers import ORIGIN, lawyer_with_case
from tests.test_huge_documents import clone_client, insert_filler
from tests.test_large_documents import db_as_postgres, doc_url
from tests.test_phase2_exit import create_case


def intent(client, case_id, data: bytes, content_type="application/pdf", filename="deed.pdf", **extra):
    return client.post(doc_url(case_id, "upload-intent"), headers=ORIGIN, json={
        "filename": filename, "size_bytes": len(data), "content_type": content_type, **extra})


def put(url: str, data: bytes, content_type="application/pdf") -> httpx.Response:
    return httpx.put(url, content=data, headers={"Content-Type": content_type}, timeout=30)


def finalize(client, case_id, document_id):
    return client.post(doc_url(case_id, f"{document_id}/finalize"), headers=ORIGIN)


def store_for(client) -> MinioStore:
    return MinioStore(client.app.state.settings)


def upload_directly(client, case_id, data: bytes, **kwargs):
    issued = intent(client, case_id, data, **kwargs)
    assert issued.status_code == 201, issued.text
    body = issued.json()
    assert put(body["upload_url"], data, kwargs.get("content_type", "application/pdf")).status_code == 200
    return body, finalize(client, case_id, body["document_id"])


def test_intent_put_finalize_happy_path(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-happy")
    data = build_pdf(6)
    issued = intent(api_client, case_id, data)
    assert issued.status_code == 201, issued.text
    body = issued.json()
    parsed = urlparse(body["upload_url"])
    document_id = body["document_id"]
    assert parsed.path.endswith(f"/cases/{case_id}/documents/{document_id}")   # the exact object key
    assert parse_qs(parsed.query)["X-Amz-Expires"] == ["600"]                  # ten minutes
    assert body["headers"] == {"Content-Type": "application/pdf"} and body["max_bytes"] == 100 * 1024 * 1024
    # a pending document is not listed and does not need any file yet
    assert api_client.get(doc_url(case_id)).json() == []
    assert finalize(api_client, case_id, document_id).status_code == 409        # nothing uploaded yet
    assert finalize(api_client, case_id, document_id).json()["code"] == "UPLOAD_NOT_FOUND"

    assert put(body["upload_url"], data).status_code == 200                     # straight to storage
    done = finalize(api_client, case_id, document_id)
    assert done.status_code == 200, done.text
    document = done.json()["document"]
    assert document["id"] == document_id and document["page_count"] == 6
    assert document["processing_status"] == "ready" and document["pages_done"] == 6
    assert db_as_postgres(f"SELECT encode(sha256, 'hex'), size_bytes FROM documents WHERE id = '{document_id}'") == [
        (hashlib.sha256(data).hexdigest(), len(data))]
    assert [d["id"] for d in api_client.get(doc_url(case_id)).json()] == [document_id]
    assert finalize(api_client, case_id, document_id).json()["document"]["id"] == document_id  # idempotent


def test_intent_refuses_bad_declarations(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-intent")
    data = build_pdf(1)
    too_big = api_client.post(doc_url(case_id, "upload-intent"), headers=ORIGIN, json={
        "filename": "x.pdf", "size_bytes": 101 * 1024 * 1024, "content_type": "application/pdf"})
    assert too_big.status_code == 413 and too_big.json()["code"] == "file_too_large"
    assert intent(api_client, case_id, data, content_type="text/plain").json()["code"] == "unsupported_type"
    closed = create_case(api_client, f"SAMPLE-direct-closed-{secrets.token_hex(3)}")
    db_as_postgres(f"UPDATE cases SET status = 'closed' WHERE id = '{closed}'")
    assert intent(api_client, closed, data).json()["code"] == "CASE_CLOSED"


def test_pending_uploads_count_toward_the_document_limit(api_client):
    user_id, case_id = lawyer_with_case(api_client, "direct-limit")
    insert_filler(case_id, user_id, 99, 1)
    assert intent(api_client, case_id, build_pdf(1)).status_code == 201          # the 100th
    refused = intent(api_client, case_id, build_pdf(1))
    assert refused.status_code == 409 and refused.json()["code"] == "CASE_DOCUMENT_LIMIT"


def test_oversize_object_is_rejected_at_finalize_and_deleted(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-oversize")
    small = clone_client(api_client, max_upload_mb=1)
    try:
        honest = b"%PDF-" + b"0" * 1000
        body = intent(small, case_id, honest).json()                              # declares 1 KB: allowed
        assert put(body["upload_url"], b"%PDF-" + b"0" * (2 * 1024 * 1024)).status_code == 200  # sends 2 MB
        refused = finalize(small, case_id, body["document_id"])
        assert refused.status_code == 413 and refused.json()["code"] == "file_too_large"
        store = store_for(small)
        key = f"cases/{case_id}/documents/{body['document_id']}"
        assert store.stat_size(key) is None                                       # the object was deleted
        assert db_as_postgres(f"SELECT processing_status, rejection_code FROM documents "
                              f"WHERE id = '{body['document_id']}'") == [("rejected", "file_too_large")]
        assert small.get(doc_url(case_id)).json() == []
        again = finalize(small, case_id, body["document_id"])
        assert again.status_code == 409 and again.json()["code"] == "UPLOAD_REJECTED"
    finally:
        small.__exit__(None, None, None)


def test_announced_size_must_match_the_object(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-mismatch")
    data = build_pdf(2)
    body = intent(api_client, case_id, data).json()
    put(body["upload_url"], data + b"\n% extra bytes")
    refused = finalize(api_client, case_id, body["document_id"])
    assert refused.status_code == 422 and refused.json()["code"] == "size_mismatch"


def test_wrong_type_is_rejected_at_finalize(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-type")
    junk = b"this is a text file pretending to be a pdf " * 20
    body, refused = upload_directly(api_client, case_id, junk)
    assert refused.status_code == 415 and refused.json()["code"] == "unsupported_type"
    assert store_for(api_client).stat_size(f"cases/{case_id}/documents/{body['document_id']}") is None


def test_too_many_pages_and_page_limit_are_enforced_at_finalize(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-pages")
    tiny = clone_client(api_client, max_pdf_pages=3, max_case_pages=5)
    try:
        _, long_pdf = upload_directly(tiny, case_id, build_pdf(4))
        assert long_pdf.status_code == 422 and long_pdf.json()["code"] == "too_many_pages"
        assert upload_directly(tiny, case_id, build_pdf(3))[1].status_code == 200
        _, over = upload_directly(tiny, case_id, build_pdf(3))                   # 3 + 3 > 5
        assert over.status_code == 409 and over.json()["code"] == "CASE_PAGE_LIMIT"
    finally:
        tiny.__exit__(None, None, None)


def test_duplicates_are_per_case_and_a_failed_document_is_replaced(api_client):
    _, first_case = lawyer_with_case(api_client, "direct-dup")
    second_case = create_case(api_client, f"SAMPLE-direct-dup-b-{secrets.token_hex(3)}")
    data = build_pdf(3)
    _, ok = upload_directly(api_client, first_case, data)
    assert ok.status_code == 200
    _, again = upload_directly(api_client, first_case, data)
    assert again.status_code == 409 and again.json()["code"] == "DUPLICATE_DOCUMENT"
    assert again.json()["params"]["document_id"] == ok.json()["document"]["id"]
    assert upload_directly(api_client, second_case, data)[1].status_code == 200   # another case: fine

    db_as_postgres(f"UPDATE documents SET processing_status = 'failed' WHERE id = '{ok.json()['document']['id']}'")
    _, replaced = upload_directly(api_client, first_case, data)
    assert replaced.status_code == 200 and replaced.json()["document"]["id"] == ok.json()["document"]["id"]
    assert replaced.json()["document"]["processing_status"] == "ready"
    assert len(api_client.get(doc_url(first_case)).json()) == 1


def test_deleted_document_can_be_uploaded_again(api_client):
    _, case_id = lawyer_with_case(api_client, "direct-delete-reupload")
    data = build_pdf(2)
    original, uploaded = upload_directly(api_client, case_id, data)
    assert uploaded.status_code == 200, uploaded.text

    deleted = api_client.delete(doc_url(case_id, original["document_id"]), headers=ORIGIN)
    assert deleted.status_code == 204

    replacement, uploaded = upload_directly(api_client, case_id, data)
    assert uploaded.status_code == 200, uploaded.text
    assert replacement["document_id"] != original["document_id"]


def test_expired_link_and_expired_pending_uploads(api_client, local_app_user_database_url):
    _, case_id = lawyer_with_case(api_client, "direct-expired")
    data = build_pdf(2)
    body = intent(api_client, case_id, data).json()
    db_as_postgres(f"UPDATE documents SET upload_expires_at = now() - interval '1 minute' "
                   f"WHERE id = '{body['document_id']}'")
    expired = finalize(api_client, case_id, body["document_id"])                  # the file never arrived
    assert expired.status_code == 410 and expired.json()["code"] == "UPLOAD_EXPIRED"

    # the storage really refuses a URL after its time
    store = store_for(api_client)
    key = f"cases/{case_id}/documents/{secrets.token_hex(8)}"
    url = store.presigned_put(key, 1)
    time.sleep(2.5)
    assert put(url, data).status_code == 403
    assert store.stat_size(key) is None

    # an upload that was never finalized is removed after an hour, object included
    stale = intent(api_client, case_id, build_pdf(1)).json()
    stale_key = f"cases/{case_id}/documents/{stale['document_id']}"
    assert put(stale["upload_url"], build_pdf(1)).status_code == 200
    assert store.stat_size(stale_key) is not None
    db_as_postgres(f"UPDATE documents SET uploaded_at = now() - interval '2 hours' "
                   f"WHERE id = '{stale['document_id']}'")

    class App:
        class state:
            settings = api_client.app.state.settings

    async def run():
        engine = create_database_engine(api_client.app.state.settings.database_url)
        try:
            App.state.session_factory = async_sessionmaker(engine)
            return await sweep_pending_uploads(App)
        finally:
            await engine.dispose()

    assert asyncio.run(run()) >= 1
    assert store.stat_size(stale_key) is None
    assert db_as_postgres(f"SELECT processing_status, rejection_code FROM documents "
                          f"WHERE id = '{stale['document_id']}'") == [("rejected", "upload_expired")]


def test_another_cases_document_id_is_refused(api_client):
    _, case_a = lawyer_with_case(api_client, "direct-iso-a")
    case_b = create_case(api_client, f"SAMPLE-direct-iso-b-{secrets.token_hex(3)}")
    data = build_pdf(2)
    body = intent(api_client, case_a, data).json()
    put(body["upload_url"], data)
    assert finalize(api_client, case_b, body["document_id"]).status_code == 404   # wrong case in the path
    assert finalize(api_client, case_b, str(UUID(int=1))).status_code == 404
    assert finalize(api_client, case_a, body["document_id"]).status_code == 200   # still fine in its own case

    # a different lawyer cannot use it at all
    stranger = clone_client(api_client)
    stranger.cookies.clear()
    try:
        from tests.step_c_helpers import lawyer_with_case as other_lawyer

        other_lawyer(stranger, "direct-iso-stranger")
        refused = finalize(stranger, case_a, body["document_id"])
        assert refused.status_code in (403, 404)
        assert intent(stranger, case_a, data).status_code in (403, 404)
    finally:
        stranger.__exit__(None, None, None)
