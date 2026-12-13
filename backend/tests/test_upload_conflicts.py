"""Upload conflicts: duplicates are per case, a failed document never blocks the same file, 409s carry codes.

All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import importlib.util
import secrets
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from tests.large_pdf import build_pdf
from tests.step_c_helpers import ORIGIN, lawyer_with_case, upload
from tests.test_huge_documents import insert_filler
from tests.test_large_documents import db_as_postgres, doc_url
from tests.test_phase2_exit import create_case


def test_duplicate_in_the_same_case_is_409_with_code_and_existing_name(api_client):
    _, case_id = lawyer_with_case(api_client, "dup-same")
    data = build_pdf(3)
    first = upload(api_client, case_id, data, "deed.pdf").json()["document"]
    second = upload(api_client, case_id, data, "copy.pdf")
    assert second.status_code == 409
    body = second.json()
    assert body["code"] == "DUPLICATE_DOCUMENT" and body["detail"].startswith("DUPLICATE_DOCUMENT:")
    assert body["params"]["name"] == first["title"] and body["params"]["document_id"] == first["id"]
    assert second.headers["content-type"] == "application/problem+json"


def test_same_file_in_a_different_case_is_accepted(api_client):
    _, first_case = lawyer_with_case(api_client, "dup-case-a")
    second_case = create_case(api_client, f"SAMPLE-dup-b-{secrets.token_hex(3)}")  # same lawyer, second case
    data = build_pdf(3)
    assert upload(api_client, first_case, data).status_code == 201
    assert upload(api_client, second_case, data).status_code == 201


def test_failed_document_does_not_block_the_same_file(api_client):
    _, case_id = lawyer_with_case(api_client, "dup-failed")
    data = build_pdf(4)
    document = upload(api_client, case_id, data).json()["document"]
    assert document["processing_status"] == "ready"
    db_as_postgres(f"UPDATE documents SET processing_status = 'failed', processing_error = 'storage_error' "
                   f"WHERE id = '{document['id']}'")
    again = upload(api_client, case_id, data)
    assert again.status_code == 201, again.text
    replaced = again.json()["document"]
    assert replaced["id"] == document["id"]                       # replaced, not duplicated
    assert replaced["processing_status"] == "ready" and replaced["processing_error"] is None
    assert len(api_client.get(doc_url(case_id)).json()) == 1
    assert db_as_postgres(f"SELECT count(*), count(DISTINCT page_no) FROM extracted_pages "
                          f"WHERE document_id = '{document['id']}'") == [(4, 4)]  # pages kept, not read twice
    # it is a normal duplicate again once it is healthy
    assert upload(api_client, case_id, data).json()["code"] == "DUPLICATE_DOCUMENT"


def test_storage_failure_leaves_a_replaceable_document_not_a_dead_end(api_client):
    _, case_id = lawyer_with_case(api_client, "dup-storage")
    data = build_pdf(2)
    with patch("app.documents.storage.MinioStore.put_file", side_effect=RuntimeError("storage down")):
        failed = upload(api_client, case_id, data)
    assert failed.status_code == 503
    assert [d["processing_status"] for d in api_client.get(doc_url(case_id)).json()] == ["failed"]
    retry = upload(api_client, case_id, data)  # the same file again, storage back
    assert retry.status_code == 201 and retry.json()["document"]["processing_status"] == "ready"
    assert len(api_client.get(doc_url(case_id)).json()) == 1


def test_limit_and_closed_case_conflicts_carry_codes(api_client):
    user_id, case_id = lawyer_with_case(api_client, "dup-codes")
    insert_filler(case_id, user_id, 100, 1)
    full = upload(api_client, case_id, build_pdf(1)).json()
    assert full["code"] == "CASE_DOCUMENT_LIMIT" and full["params"]["max"] == "100"
    pages_case = create_case(api_client, f"SAMPLE-dup-pages-{secrets.token_hex(3)}")
    insert_filler(pages_case, user_id, 10, 999)
    over = upload(api_client, pages_case, build_pdf(11)).json()
    assert over["code"] == "CASE_PAGE_LIMIT" and over["params"]["used"] == "9990"
    closed_case = create_case(api_client, f"SAMPLE-dup-closed-{secrets.token_hex(3)}")
    db_as_postgres(f"UPDATE cases SET status = 'closed' WHERE id = '{closed_case}'")
    closed = upload(api_client, closed_case, build_pdf(1))
    assert closed.status_code == 409 and closed.json()["code"] == "CASE_CLOSED"


def test_validation_errors_carry_their_code_too(api_client):
    _, case_id = lawyer_with_case(api_client, "dup-validation")
    response = upload(api_client, case_id, b"not a document at all")
    assert response.status_code == 415 and response.json()["code"] == "unsupported_type"


def test_migration_drops_a_legacy_global_unique_index_and_keeps_the_per_case_one(api_client):
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0034_documents_unique_per_case.py"
    spec = importlib.util.spec_from_file_location("migration_0034", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fix = module.FIX_SQL
    _, first_case = lawyer_with_case(api_client, "dup-legacy-a")
    second_case = create_case(api_client, f"SAMPLE-dup-legacy-b-{secrets.token_hex(3)}")
    data = build_pdf(2)
    tag = f"legacy-{secrets.token_hex(4)}"
    # partial, so rows of other tests do not matter; still a unique index on sha256 without case_id
    db_as_postgres("CREATE UNIQUE INDEX IF NOT EXISTS legacy_documents_sha ON documents (sha256) "
                   f"WHERE original_filename LIKE '{tag}%'")
    try:
        assert upload(api_client, first_case, data, f"{tag}-a.pdf").status_code == 201
        drifted = upload(api_client, second_case, data, f"{tag}-b.pdf")  # the drifted index blocks it
        assert drifted.status_code == 409 and drifted.json()["code"] == "DUPLICATE_DOCUMENT"
        db_as_postgres(fix)
        db_as_postgres(fix)  # idempotent
        assert db_as_postgres("SELECT count(*) FROM pg_indexes WHERE indexname = 'legacy_documents_sha'") == [(0,)]
        assert upload(api_client, second_case, data, f"{tag}-b.pdf").status_code == 201
        assert db_as_postgres(
            "SELECT count(*) FROM pg_indexes WHERE tablename = 'documents' AND indexdef ILIKE '%UNIQUE%' "
            "AND indexdef ILIKE '%(case_id, sha256)%'")[0][0] >= 1
    finally:
        db_as_postgres("DROP INDEX IF EXISTS legacy_documents_sha")
