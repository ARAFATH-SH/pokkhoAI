"""Team members on cancel/resume, and soft delete of documents. All data is SAMPLE_DATA_NOT_REAL_LAW."""

import secrets

from fastapi.testclient import TestClient

from app.main import create_app
from tests.large_pdf import build_pdf
from tests.step_c_helpers import ORIGIN, lawyer_with_case, register_login, upload
from tests.test_cancel_extraction import ext_url, extraction_state, started_job  # noqa: F401
from tests.test_facts import facts_url
from tests.test_huge_documents import clone_client
from tests.test_large_documents import (  # noqa: F401  (fixtures)
    background_client,
    chunk_extractor,
    db_as_postgres,
    doc_url,
    queued_client,
    ready_document,
    wait_for,
)
from tests.test_phase2_exit import create_case, create_invite_and_accept


def second_lawyer(lead: TestClient, case_id: str, permissions: dict[str, bool], role="team_lawyer") -> TestClient:
    """A real second lawyer of the same organization, added to the case as an active member."""
    other = clone_client(lead)
    other.cookies.clear()
    user_id = register_login(other, f"team-{secrets.token_hex(3)}")
    organization = db_as_postgres(f"SELECT organization_id FROM cases WHERE id = '{case_id}'")[0][0]
    db_as_postgres(f"INSERT INTO organization_members (organization_id, user_id, org_role) "
                   f"VALUES ('{organization}', '{user_id}', 'lawyer')")
    added = lead.post(f"/api/v1/cases/{case_id}/members", headers=ORIGIN,
                      json={"user_id": user_id, "role": role, "permissions": permissions})
    assert added.status_code == 201, added.text
    return other


def outsider(lead: TestClient) -> TestClient:
    """A lawyer of another organization (and case)."""
    other = clone_client(lead)
    other.cookies.clear()
    lawyer_with_case(other, f"outsider-{secrets.token_hex(3)}")
    return other


# ---------------------------------------------------------------- real second lawyer
def test_a_second_lawyer_sees_the_status_and_cancels_and_resumes_with_can_run_ai(background_client):
    lead = background_client
    case_id, document_id, gate = started_job(lead, "team-ai")
    colleague = second_lawyer(lead, case_id, {"can_run_ai": True})
    try:
        assert extraction_state(colleague, case_id)["state"] == "running"
        cancel = colleague.post(ext_url(case_id, document_id, "cancel"), headers=ORIGIN)
        assert cancel.status_code == 200 and cancel.json()["extraction_state"] == "cancelling"
        assert extraction_state(lead, case_id)["state"] == "cancelling"      # the lead sees it too
        gate.release.set()
        wait_for(lambda: extraction_state(colleague, case_id), lambda e: e["state"] == "cancelled")
        assert extraction_state(lead, case_id)["state"] == "cancelled"
        resumed = colleague.post(ext_url(case_id, document_id, "resume"), headers=ORIGIN)
        assert resumed.status_code == 200
        wait_for(lambda: extraction_state(lead, case_id), lambda e: e["state"] == "done")
        who = db_as_postgres(
            f"SELECT a.actor_user_id = u.id FROM audit_logs a, users u WHERE a.case_id = '{case_id}' "
            f"AND a.action = 'facts.extraction_cancel_requested' AND u.id = a.actor_user_id")
        assert who == [(True,)]                                              # audit names the colleague
    finally:
        colleague.__exit__(None, None, None)


def test_a_member_without_the_permission_is_refused_and_an_outsider_gets_404(background_client):
    lead = background_client
    case_id, document_id, gate = started_job(lead, "team-noai")
    reader = second_lawyer(lead, case_id, {"can_run_ai": False, "can_upload": False})
    stranger = outsider(lead)
    try:
        assert extraction_state(reader, case_id)["state"] == "running"       # can read the status
        for action in ("cancel", "resume"):
            assert reader.post(ext_url(case_id, document_id, action), headers=ORIGIN).status_code == 403
            assert stranger.post(ext_url(case_id, document_id, action), headers=ORIGIN).status_code == 404
        assert reader.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 403
        assert stranger.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 404
        assert stranger.get(facts_url(case_id, "/by-document")).status_code == 404
        assert extraction_state(lead, case_id)["state"] == "running"         # nothing happened
    finally:
        gate.release.set()
        reader.__exit__(None, None, None)
        stranger.__exit__(None, None, None)


# ---------------------------------------------------------------- delete a document
def make_facts(client, case_id, pages=12):
    client.app.state.fact_extractor = chunk_extractor([])
    try:
        assert client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json={}).status_code == 201
    finally:
        del client.app.state.fact_extractor


def test_delete_hides_the_document_and_the_same_file_can_be_uploaded_again(api_client):
    _, case_id = lawyer_with_case(api_client, "del-reupload")
    data = build_pdf(4)
    first = upload(api_client, case_id, data).json()["document"]
    assert upload(api_client, case_id, data).status_code == 409                  # duplicate while it exists
    gone = api_client.delete(doc_url(case_id, first["id"]), headers=ORIGIN)
    assert gone.status_code == 204
    assert api_client.get(doc_url(case_id)).json() == []
    assert api_client.get(doc_url(case_id, first["id"])).status_code == 404
    assert api_client.delete(doc_url(case_id, first["id"]), headers=ORIGIN).status_code == 404
    again = upload(api_client, case_id, data)
    assert again.status_code == 201 and again.json()["document"]["id"] != first["id"]
    assert [d["id"] for d in api_client.get(doc_url(case_id)).json()] == [again.json()["document"]["id"]]
    row = db_as_postgres(f"SELECT deleted_at IS NOT NULL, deleted_by IS NOT NULL, storage_deleted_at IS NOT NULL, "
                         f"processing_status FROM documents WHERE id = '{first['id']}'")
    assert row == [(True, True, True, "deleted")]                                # soft delete, object removed


def test_delete_rejects_drafts_keeps_confirmed_facts_marked_and_keeps_history(api_client):
    _, case_id, document_id = ready_document(api_client, "del-facts", pages=12)
    make_facts(api_client, case_id)
    facts = api_client.get(facts_url(case_id)).json()
    assert len(facts) == 12
    kept = facts[0]
    assert api_client.post(facts_url(case_id, f"/{kept['id']}/confirm"), headers=ORIGIN, json={}).status_code == 200
    assert not kept["source_document_deleted"]

    assert api_client.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 204
    current = api_client.get(facts_url(case_id)).json()
    assert [f["id"] for f in current] == [kept["id"]]                       # only the confirmed fact is left
    assert current[0]["review_status"] == "lawyer_reviewed" and current[0]["source_document_deleted"] is True
    assert current[0]["usable_in_analysis"] is True                          # still explains past analyses
    rejected = [f for f in api_client.get(facts_url(case_id), params={"include_rejected": True}).json()
                if f["review_status"] == "lawyer_rejected"]
    assert len(rejected) == 11
    assert {f["review_note"] for f in rejected} == {"source document deleted"}
    assert db_as_postgres(f"SELECT count(*) FROM case_facts WHERE case_id = '{case_id}'") == [(12,)]  # nothing removed
    assert db_as_postgres(f"SELECT count(*) > 0 FROM extracted_pages WHERE document_id = '{document_id}'") == [(True,)]
    # the grouped view still shows the document, but only for its confirmed fact, and flags it
    group = api_client.get(facts_url(case_id, "/by-document")).json()
    doc_group = next(g for g in group["documents"] if g["document"]["id"] == document_id)
    assert doc_group["document"]["deleted"] is True and sum(1 for f in doc_group["facts"] if f["review_status"] != "lawyer_rejected") == 1
    assert group["lawyer_entered"]["facts"] == []                            # not moved to "lawyer entered"
    assert "document.deleted" in [r[0] for r in db_as_postgres(
        f"SELECT action FROM audit_logs WHERE case_id = '{case_id}'")]


def test_delete_cancels_a_running_extraction_first(background_client):
    lead = background_client
    case_id, document_id, gate = started_job(lead, "del-running")
    assert lead.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 204
    gate.release.set()                                                       # the chunk in flight finishes
    wait_for(lambda: db_as_postgres(f"SELECT status FROM fact_extractions WHERE case_id = '{case_id}'"),
             lambda rows: rows == [("cancelled",)])
    assert len(gate.log) == 2                                                # and no further chunk began
    live = [f for f in lead.get(facts_url(case_id)).json()]
    assert live == []                                                        # nothing from the deleted document
    assert lead.get(doc_url(case_id)).json() == []


def test_delete_a_processing_document_stops_ocr_and_it_stays_deleted(background_client, monkeypatch):
    import threading

    from app.documents.extraction import PageSource

    lead = background_client
    release, entered = threading.Event(), threading.Event()
    real_extract = PageSource.extract

    def held(self, page_no):
        if page_no == 2:
            entered.set()
            release.wait(30)
        return real_extract(self, page_no)

    monkeypatch.setattr(PageSource, "extract", held)
    _, case_id = lawyer_with_case(lead, "del-ocr")
    document = upload(lead, case_id, build_pdf(6)).json()["document"]
    assert entered.wait(20)
    assert lead.delete(doc_url(case_id, document["id"]), headers=ORIGIN).status_code == 204
    release.set()
    import time

    time.sleep(1.5)
    assert db_as_postgres(f"SELECT processing_status FROM documents WHERE id = '{document['id']}'") == [("deleted",)]
    assert lead.get(doc_url(case_id)).json() == []


def test_another_cases_document_is_404_and_a_closed_case_is_read_only(api_client):
    _, case_a, document_a = ready_document(api_client, "del-iso-a", pages=3)
    case_b = create_case(api_client, f"SAMPLE-del-iso-b-{secrets.token_hex(3)}")
    assert api_client.delete(doc_url(case_b, document_a), headers=ORIGIN).status_code == 404  # wrong case in the path
    assert db_as_postgres(f"SELECT processing_status FROM documents WHERE id = '{document_a}'") == [("ready",)]
    assert api_client.delete(doc_url(case_a, document_a)).status_code in (400, 403)            # CSRF header missing
    db_as_postgres(f"UPDATE cases SET status = 'closed' WHERE id = '{case_a}'")
    assert api_client.delete(doc_url(case_a, document_a), headers=ORIGIN).status_code == 409


def test_the_client_never_sees_a_deleted_document_and_its_share_stops_working(api_client):
    _, case_id, document_id = ready_document(api_client, "del-client", pages=3)
    client = clone_client(api_client)
    client.cookies.clear()
    try:
        create_invite_and_accept(api_client, client, case_id, "del-client-user")
        shared = api_client.post(f"/api/v1/cases/{case_id}/shared-documents", headers=ORIGIN,
                                 json={"document_id": document_id})
        assert shared.status_code == 201
        assert [d["document_id"] for d in client.get(f"/api/v1/client/cases/{case_id}/documents").json()] == [document_id]
        assert client.get(f"/api/v1/client/documents/{document_id}/download").status_code == 200

        assert api_client.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 204
        assert client.get(f"/api/v1/client/cases/{case_id}/documents").json() == []
        assert client.get(f"/api/v1/client/documents/{document_id}/download").status_code == 404
        listed = api_client.get(f"/api/v1/cases/{case_id}/shared-documents").json()
        assert listed and listed[0]["revoked_at"] is not None                # the share was revoked, history kept
        assert api_client.post(f"/api/v1/cases/{case_id}/shared-documents", headers=ORIGIN,
                               json={"document_id": document_id}).status_code == 404
    finally:
        client.__exit__(None, None, None)


def test_a_failed_storage_delete_is_retried_by_the_worker(api_client, monkeypatch):
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.database import create_database_engine
    from app.documents.storage import MinioStore
    from app.jobs import sweep_deleted_objects

    _, case_id, document_id = ready_document(api_client, "del-retry", pages=2)
    real_delete = MinioStore.delete
    monkeypatch.setattr(MinioStore, "delete", lambda self, key: (_ for _ in ()).throw(OSError("storage down")))
    assert api_client.delete(doc_url(case_id, document_id), headers=ORIGIN).status_code == 204
    assert db_as_postgres(f"SELECT storage_deleted_at IS NULL FROM documents WHERE id = '{document_id}'") == [(True,)]
    assert api_client.get(doc_url(case_id)).json() == []                     # hidden even though the file remains

    monkeypatch.setattr(MinioStore, "delete", real_delete)

    class App:
        class state:
            settings = api_client.app.state.settings

    async def run():
        engine = create_database_engine(api_client.app.state.settings.database_url)
        try:
            App.state.session_factory = async_sessionmaker(engine)
            return await sweep_deleted_objects(App, App.state.settings)
        finally:
            await engine.dispose()

    assert asyncio.run(run()) >= 1
    assert db_as_postgres(f"SELECT storage_deleted_at IS NOT NULL FROM documents WHERE id = '{document_id}'") == [(True,)]
