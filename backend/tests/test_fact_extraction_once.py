"""One extraction per document version, duplicate skipping, grouping by document, bulk confirm.

All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import json
import threading
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.facts.cleanup import plan_duplicate_rejections
from app.facts.dedupe import DuplicateIndex, is_near_duplicate, normalize_statement
from tests.step_c_helpers import ORIGIN, SAMPLE, lawyer_with_case, new_client, sample_pdf, sql_as, upload
from tests.test_facts import BN_DATE, EN_DATE, ScriptedExtractor, case_with_document, extract, facts_url

SECOND_LINE = f"{SAMPLE} seller delivered the goods on 20 April 2024."


def fact_json(document_id: str, statement: str, quote: str, page: int = 1, category: str = "date") -> dict:
    return {"category": category, "statement": statement, "statement_type": "document_says", "attributes": {},
            "sources": [{"document_id": document_id, "page_no": page, "quote": quote}]}


def scripted(*facts: dict) -> ScriptedExtractor:
    return ScriptedExtractor([json.dumps({"facts": list(facts)})])


def use_extractor(client, extractor) -> None:
    client.app.state.fact_extractor = extractor


def clear_extractor(client) -> None:
    client.app.state.fact_extractor = None
    del client.app.state.fact_extractor


def post_extraction(client, case_id, **payload):
    return client.post(facts_url(case_id, "/extractions"), headers=ORIGIN, json=payload)


# ------------------------------------------------------------- one extraction per document version
def test_second_extraction_of_the_same_document_is_409(api_client):
    _, case_id, _ = case_with_document(api_client, "once-409")
    first = extract(api_client, case_id)
    assert first["documents_extracted"] == 1 and first["facts_created"] >= 2

    second = post_extraction(api_client, case_id)
    assert second.status_code == 409, second.text
    assert second.json()["detail"].startswith("EXTRACTION_ALREADY_DONE")
    assert len(api_client.get(facts_url(case_id)).json()) == first["facts_created"]  # nothing duplicated


def test_double_click_runs_only_one_extraction(api_client):
    _, case_id, document_id = case_with_document(api_client, "once-double")

    class Slow(ScriptedExtractor):
        def extract_batch(self, pages):
            time.sleep(1.0)
            return super().extract_batch(pages)

    slow = Slow([json.dumps({"facts": [fact_json(document_id, EN_DATE, EN_DATE)]})])
    use_extractor(api_client, slow)
    other = new_client(api_client, 0)
    other.cookies.update(api_client.cookies)
    use_extractor(other, slow)
    other.__enter__()  # start the app lifespan (database engine)
    results: dict[str, object] = {}

    def first():
        results["first"] = post_extraction(api_client, case_id)

    thread = threading.Thread(target=first)
    thread.start()
    time.sleep(0.4)
    try:
        second = post_extraction(other, case_id)
        thread.join()
    finally:
        clear_extractor(api_client)
        other.__exit__(None, None, None)
    assert results["first"].status_code == 201
    assert second.status_code == 409, second.text
    assert second.json()["detail"].startswith(("EXTRACTION_IN_PROGRESS", "EXTRACTION_ALREADY_DONE"))
    assert slow.calls == 1
    assert len(api_client.get(facts_url(case_id)).json()) == 1


def test_new_document_version_can_be_extracted_again(api_client):
    _, case_id, document_id = case_with_document(api_client, "once-version")
    extract(api_client, case_id)
    assert post_extraction(api_client, case_id).status_code == 409

    corrected = api_client.post(
        f"/api/v1/lawyer/cases/{case_id}/documents/{document_id}/pages/1/versions", headers=ORIGIN,
        json={"text": f"{SAMPLE} corrected page. {SECOND_LINE}"})
    assert corrected.status_code == 201
    grouped = api_client.get(facts_url(case_id, "/by-document")).json()
    assert grouped["documents"][0]["extraction"]["state"] == "outdated"
    third = post_extraction(api_client, case_id)
    assert third.status_code == 201, third.text


# ------------------------------------------------------------- re-extract keeps confirmed facts
def test_re_extract_replaces_only_unconfirmed_drafts_and_skips_duplicates_of_confirmed(api_client):
    _, case_id, document_id = case_with_document(api_client, "once-replace")
    run = extract(api_client, case_id)
    by_statement = {f["statement"]: f for f in run["facts"]}
    confirmed = api_client.post(facts_url(case_id, f"/{by_statement[EN_DATE]['id']}/confirm"),
                                headers=ORIGIN, json={}).json()
    draft_id = by_statement[BN_DATE]["id"]

    again = post_extraction(api_client, case_id, replace_drafts=True)
    assert again.status_code == 201, again.text
    body = again.json()
    assert body["drafts_replaced"] == 1
    assert body["facts_skipped_duplicates"] == 1  # the confirmed EN fact is not extracted twice
    assert body["facts_created"] == 1

    current = {f["id"]: f for f in api_client.get(facts_url(case_id, "?include_rejected=true")).json()}
    assert current[confirmed["id"]]["review_status"] == "lawyer_reviewed"
    assert current[draft_id]["review_status"] == "lawyer_rejected"
    assert current[draft_id]["review_note"] == "superseded by re-extraction"
    live = [f for f in current.values() if f["review_status"] != "lawyer_rejected"]
    assert sorted(f["statement"] for f in live) == sorted([EN_DATE, BN_DATE])  # one of each, no duplicates


def test_re_extract_keeps_lawyer_edited_facts(api_client):
    _, case_id, _ = case_with_document(api_client, "once-edited")
    run = extract(api_client, case_id)
    original = next(f for f in run["facts"] if f["statement"] == EN_DATE)
    edited = api_client.patch(facts_url(case_id, f"/{original['id']}"), headers=ORIGIN,
                              json={"statement": f"{SAMPLE} buyer paid in full on 12 March 2024."}).json()
    post_extraction(api_client, case_id, replace_drafts=True)
    still = api_client.get(facts_url(case_id)).json()
    assert edited["id"] in {f["id"] for f in still}  # a lawyer-edited draft is never replaced


# ------------------------------------------------------------- duplicates
def test_duplicates_within_one_extraction_are_skipped_and_counted(api_client):
    _, case_id, document_id = case_with_document(api_client, "once-dupes")
    use_extractor(api_client, scripted(
        fact_json(document_id, EN_DATE, EN_DATE),
        fact_json(document_id, EN_DATE.upper().rstrip(".") + "  ", EN_DATE),          # case/space/punctuation
        fact_json(document_id, EN_DATE.replace("12 March 2024", "12/03/2024"), EN_DATE),  # same date, other format
        fact_json(document_id, SECOND_LINE, EN_DATE),                                  # genuinely different
    ))
    try:
        run = extract(api_client, case_id)
    finally:
        clear_extractor(api_client)
    assert run["facts_created"] == 2 and run["facts_skipped_duplicates"] == 2


def test_facts_with_different_dates_are_not_near_duplicates():
    a = normalize_statement("Buyer paid the seller on 12 March 2024 in full.")
    b = normalize_statement("Buyer paid the seller on 13 March 2024 in full.")
    assert not is_near_duplicate(a, b)
    assert normalize_statement("মূল্য ১২/০৩/২০২৪ তারিখে") == normalize_statement("মূল্য 2024-03-12 তারিখে")
    index = DuplicateIndex()
    index.add("date", "The buyer paid on 12 March 2024", [{"document_id": uuid4(), "page_no": 1}])
    assert index.is_duplicate("date", "the  buyer paid on 12 march 2024.", [])


def test_cleanup_plan_keeps_earliest_and_confirmed_and_rejects_later_drafts():
    def fact(n, status, statement, minute):
        return {"id": f"f{n}", "review_status": status, "statement": statement, "category": "date",
                "sources": [{"document_id": "d", "page_no": 1}],
                "created_at": datetime(2026, 1, 1, 0, minute, tzinfo=UTC)}

    facts = [
        fact(1, "draft", "Buyer paid on 12 March 2024", 1),
        fact(2, "draft", "buyer paid on 12 March 2024.", 2),
        fact(3, "lawyer_reviewed", "Buyer paid on 12 March 2024", 3),   # confirmed wins over earlier drafts
        fact(4, "draft", "Seller delivered on 20 April 2024", 4),
    ]
    rejected = {r["id"] for r in plan_duplicate_rejections(facts)}
    assert rejected == {"f1", "f2"} and all(r["reason"] == "duplicate" for r in plan_duplicate_rejections(facts))
    assert plan_duplicate_rejections([fact(5, "lawyer_reviewed", "x same", 1), fact(6, "lawyer_reviewed", "x same", 2)]) == []


# ------------------------------------------------------------- grouping and bulk confirm
def test_facts_by_document_groups_sorts_and_counts(api_client):
    user_id, case_id = lawyer_with_case(api_client, "once-group")
    docs = []
    for label in ("A", "B"):
        response = upload(api_client, case_id, sample_pdf([f"{SAMPLE} doc {label} first page {EN_DATE}"],
                                                         [BN_DATE]))
        assert response.status_code == 201, response.text
        docs.append(response.json()["document"]["id"])
    first, second = docs
    manual = api_client.post(facts_url(case_id), headers=ORIGIN, json={
        "category": "party", "statement": f"{SAMPLE} client is the buyer."}).json()

    use_extractor(api_client, scripted(
        fact_json(first, BN_DATE, BN_DATE, page=1),
        fact_json(first, EN_DATE, EN_DATE, page=1),
    ))
    try:
        post_extraction(api_client, case_id, document_ids=[first])  # only doc A is read
    finally:
        clear_extractor(api_client)

    grouped = api_client.get(facts_url(case_id, "/by-document")).json()
    by_id = {g["document"]["id"]: g for g in grouped["documents"]}
    group_a, group_b = by_id[first], by_id[second]
    assert group_a["extraction"]["state"] == "done" and group_a["extraction"]["extracted_at"]
    assert group_b["extraction"]["state"] == "none" and group_b["document"]["ready"]
    # Sorted by page, then position on the page (the extractor returned them in the opposite order).
    assert [f["statement"] for f in group_a["facts"]] == [EN_DATE, BN_DATE]
    assert group_a["counts"]["total"] == group_a["counts"]["draft"] == len(group_a["facts"])
    assert group_a["document"]["filename"] and group_a["document"]["page_count"] == 1
    assert [f["id"] for f in grouped["lawyer_entered"]["facts"]] == [manual["id"]]
    assert grouped["lawyer_entered"]["counts"]["total"] == 1


def test_confirm_verified_confirms_only_verified_facts_and_audits_them(api_client, local_app_user_database_url):
    user_id, case_id, document_id = case_with_document(api_client, "once-bulk")
    use_extractor(api_client, scripted(
        fact_json(document_id, EN_DATE, EN_DATE),
        fact_json(document_id, f"{SAMPLE} invented fact.", "text that is not on the page at all"),
    ))
    try:
        run = extract(api_client, case_id)
    finally:
        clear_extractor(api_client)
    good = next(f for f in run["facts"] if f["source_check"] == "passed")
    bad = next(f for f in run["facts"] if f["source_check"] == "failed")

    response = api_client.post(facts_url(case_id, f"/documents/{document_id}/confirm-verified"),
                               headers=ORIGIN, json={})
    assert response.status_code == 200
    assert response.json()["confirmed"] == 1 and response.json()["fact_ids"] == [good["id"]]
    facts = {f["id"]: f for f in api_client.get(facts_url(case_id)).json()}
    assert facts[good["id"]]["review_status"] == "lawyer_reviewed"
    assert facts[bad["id"]]["review_status"] == "draft"

    audit = sql_as(local_app_user_database_url, user_id,
                   "SELECT details::text FROM public.audit_logs WHERE case_id = :c AND action = 'fact.confirmed'",
                   c=case_id)
    assert len(audit) == 1 and '"bulk": true' in audit[0][0]
    again = api_client.post(facts_url(case_id, f"/documents/{document_id}/confirm-verified"), headers=ORIGIN, json={})
    assert again.json()["confirmed"] == 0
    assert api_client.post(facts_url(case_id, f"/documents/{uuid4()}/confirm-verified"),
                           headers=ORIGIN, json={}).status_code == 404


# ------------------------------------------------------------- case isolation of the one-extraction rule
def test_same_file_in_two_cases_extracts_in_each_and_nothing_crosses(api_client):
    from tests.test_phase2_exit import create_case

    user_id, case_a = lawyer_with_case(api_client, "iso-a")
    case_b = create_case(api_client, f"SAMPLE-iso-b-{uuid4().hex[:6]}")
    pdf = sample_pdf([EN_DATE], [BN_DATE])
    doc_a = upload(api_client, case_a, pdf)
    assert doc_a.status_code == 201, doc_a.text
    assert upload(api_client, case_a, pdf).status_code == 409  # duplicate in the SAME case is refused
    doc_b = upload(api_client, case_b, pdf)                    # the same file in ANOTHER case is allowed
    assert doc_b.status_code == 201, doc_b.text
    id_a, id_b = doc_a.json()["document"]["id"], doc_b.json()["document"]["id"]
    assert id_a != id_b

    run_a = extract(api_client, case_a)
    run_b = extract(api_client, case_b)  # must not be treated as already extracted
    assert run_a["facts_created"] == run_b["facts_created"] >= 2
    assert run_b["facts_skipped_duplicates"] == 0 and run_b["documents_extracted"] == 1

    assert post_extraction(api_client, case_a).status_code == 409   # repeat in A: refused
    assert post_extraction(api_client, case_b).status_code == 409   # and in B, independently

    ids_a = {f["id"] for f in api_client.get(facts_url(case_a)).json()}
    ids_b = {f["id"] for f in api_client.get(facts_url(case_b)).json()}
    assert ids_a and ids_b and not ids_a & ids_b
    for case_id, own_doc, other_doc in ((case_a, id_a, id_b), (case_b, id_b, id_a)):
        grouped = api_client.get(facts_url(case_id, "/by-document")).json()
        assert [g["document"]["id"] for g in grouped["documents"]] == [own_doc]
        cited = {s["document_id"] for g in grouped["documents"] for f in g["facts"] for s in f["sources"]}
        assert cited == {own_doc} and other_doc not in cited

    # explicit re-extract in A touches only A
    assert post_extraction(api_client, case_a, replace_drafts=True).status_code == 201
    assert {f["id"] for f in api_client.get(facts_url(case_b)).json()} == ids_b


def test_same_file_for_two_different_lawyers_extracts_independently(api_client):
    pdf = sample_pdf([EN_DATE], [BN_DATE])
    _, case_a = lawyer_with_case(api_client, "iso-l1")
    assert upload(api_client, case_a, pdf).status_code == 201
    run_a = extract(api_client, case_a)

    other = new_client(api_client, 0)
    other.app.state.fact_extractor = api_client.app.state.fact_extractor  # a new app has no test double
    with other:
        _, case_b = lawyer_with_case(other, "iso-l2")
        assert upload(other, case_b, pdf).status_code == 201
        run_b = extract(other, case_b)
        assert run_b["facts_created"] == run_a["facts_created"] and run_b["facts_skipped_duplicates"] == 0
        assert post_extraction(other, case_b).status_code == 409
        assert {f["id"] for f in other.get(facts_url(case_b)).json()}.isdisjoint(
            {f["id"] for f in run_a["facts"]})
    assert post_extraction(api_client, case_a).status_code == 409
