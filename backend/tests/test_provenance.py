"""Analysis/strategy provenance: exact inputs stored per version, outdated detection, history, comparison."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.case_analysis.analyzer import clean_missing
from app.case_analysis.provenance import CurrentState, FactSelection, facts_hash, outdated_reasons, select_facts
from tests.step_c_helpers import ORIGIN, lawyer_with_case, sql_as
from tests.test_analysis import NEGLECT, WITHDRAW, add_fact
from tests.test_hearing_reassessment import make_hearing, update


def run_analysis(client, case_id, **body):
    response = client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def run_strategy(client, case_id, **body):
    response = client.post(f"/api/v1/lawyer/cases/{case_id}/strategy", headers=ORIGIN, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def get(client, case_id, path):
    response = client.get(f"/api/v1/lawyer/cases/{case_id}/{path}")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def case(api_client):
    user_id, case_id = lawyer_with_case(api_client, "provenance")
    add_fact(api_client, case_id, NEGLECT)
    return user_id, case_id


# ------------------------------------------------------------------ stored inputs
def test_each_analysis_version_stores_its_exact_inputs(api_client, case):
    user_id, case_id = case
    analysis = run_analysis(api_client, case_id)
    provenance = analysis["provenance"]
    assert provenance["fact_count"] == 1 and provenance["facts_hash"] == analysis["fact_set_hash"]
    assert (provenance["provider"], provenance["model"]) == ("fake", "fake-test-model")
    assert provenance["hearing"] is None  # no hearing recorded yet: never invented
    assert provenance["selection"] is None and provenance["documents"] == []
    assert provenance["outdated"] is False and provenance["outdated_reasons"] == []
    assert provenance["legacy_mock"] is False

    row = sql_as(api_client.app.state.settings.database_url, user_id,
                 "SELECT fact_ids, fact_set_hash, hearing_id, hearing_update_id, document_ids, selection "
                 "FROM public.case_analyses WHERE id = :i", i=analysis["id"])[0]
    assert [str(f) for f in row[0]] == analysis["fact_ids"] and row[1] == analysis["fact_set_hash"]
    assert row[2:] == (None, None, [], None)


def test_hearing_is_recorded_and_reassessment_links_the_versions_it_created(api_client, case):
    _, case_id = case
    first = run_analysis(api_client, case_id)
    run_strategy(api_client, case_id)
    hearing = make_hearing(api_client, case_id)
    result = update(api_client, case_id, hearing["id"])

    second = get(api_client, case_id, "analysis")
    assert result["analysis_id"] == second["id"] and result["analysis_version"] == second["version"] == 2
    strategy = get(api_client, case_id, "strategy")
    assert result["tree_id"] == strategy["id"] and strategy["analysis_id"] == second["id"]
    assert strategy["analysis_version"] == 2  # "Built from Analysis v2"

    shown = second["provenance"]["hearing"]
    assert shown["id"] == hearing["id"] and shown["number"] == 1 and shown["date"] == "2025-01-10"
    assert second["provenance"]["fact_count"] == 2  # the order text became a lawyer-entered fact
    assert strategy["provenance"]["hearing"]["id"] == hearing["id"]
    assert strategy["provenance"]["facts_hash"] == second["fact_set_hash"]
    assert first["provenance"]["hearing"] is None


# ------------------------------------------------------------------ outdated detection
def test_a_version_is_outdated_when_confirmed_facts_change_and_current_after_a_re_run(api_client, case):
    _, case_id = case
    run_analysis(api_client, case_id)
    run_strategy(api_client, case_id)
    assert get(api_client, case_id, "analysis")["provenance"]["outdated"] is False

    add_fact(api_client, case_id, WITHDRAW)  # a new confirmed fact
    latest = get(api_client, case_id, "analysis")["provenance"]
    assert latest["outdated"] is True and latest["outdated_reasons"] == ["facts_changed"]
    assert get(api_client, case_id, "strategy")["provenance"]["outdated_reasons"] == ["facts_changed"]
    versions = get(api_client, case_id, "analysis/versions")
    assert [v["outdated"] for v in versions] == [True]

    run_analysis(api_client, case_id)
    assert get(api_client, case_id, "analysis")["provenance"]["outdated"] is False
    old, new = get(api_client, case_id, "analysis/versions/1"), get(api_client, case_id, "analysis")
    assert old["provenance"]["outdated"] is True and new["version"] == 2  # history keeps its own verdict
    # The strategy was built from analysis v1: facts changed AND a newer analysis exists.
    reasons = get(api_client, case_id, "strategy")["provenance"]["outdated_reasons"]
    assert "analysis_newer" in reasons and "facts_changed" in reasons


def test_a_version_is_outdated_when_a_hearing_was_recorded_after_it(api_client, case):
    _, case_id = case
    run_analysis(api_client, case_id)
    hearing = make_hearing(api_client, case_id)
    update(api_client, case_id, hearing["id"])
    first = get(api_client, case_id, "analysis/versions/1")["provenance"]
    assert first["outdated"] is True and "hearing_changed" in first["outdated_reasons"]
    assert get(api_client, case_id, "analysis")["provenance"]["outdated"] is False


# ------------------------------------------------------------------ selection
def test_selected_hearings_filter_the_facts_and_the_selection_is_recorded(api_client, case):
    user_id, case_id = case
    hearing = make_hearing(api_client, case_id)
    update(api_client, case_id, hearing["id"])  # adds the order-text fact linked to this hearing
    selected = run_analysis(api_client, case_id, selection={"hearing_ids": [hearing["id"]]})
    provenance = selected["provenance"]
    assert provenance["fact_count"] == 1 and provenance["selection"]["hearing_ids"] == [hearing["id"]]
    assert provenance["selection"]["document_ids"] is None and provenance["outdated"] is False

    add_fact(api_client, case_id, WITHDRAW)  # outside the selection: this version is not outdated by it
    assert get(api_client, case_id, "analysis")["provenance"]["outdated"] is False
    stored = sql_as(api_client.app.state.settings.database_url, user_id,
                    "SELECT selection FROM public.case_analyses WHERE id = :i", i=selected["id"])[0][0]
    assert stored == {"document_ids": None, "hearing_ids": [hearing["id"]]}


def test_a_selection_without_matching_facts_is_refused_and_nothing_is_saved(api_client, case):
    _, case_id = case
    response = api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN,
                               json={"selection": {"document_ids": [str(uuid4())]}})
    assert response.status_code == 409
    assert api_client.get(f"/api/v1/lawyer/cases/{case_id}/analysis").status_code == 404


# ------------------------------------------------------------------ history and comparison
def test_versions_list_and_compare_added_removed_and_changed(api_client, case):
    _, case_id = case
    run_analysis(api_client, case_id)
    add_fact(api_client, case_id, WITHDRAW)
    run_analysis(api_client, case_id)
    versions = get(api_client, case_id, "analysis/versions")
    assert [v["version"] for v in versions] == [2, 1]
    assert versions[0]["model"] == "fake-test-model" and versions[0]["origin"] == "ai"
    comparison = get(api_client, case_id, "analysis/compare?base=1&target=2")
    assert (comparison["base_version"], comparison["target_version"]) == (1, 2)
    for key in ("added", "removed", "changed", "missing_added", "missing_removed"):
        assert isinstance(comparison[key], list)
    assert api_client.get(f"/api/v1/lawyer/cases/{case_id}/analysis/compare?base=1&target=9").status_code == 404

    run_strategy(api_client, case_id, analysis_version=1)
    run_strategy(api_client, case_id)
    trees = get(api_client, case_id, "strategy/versions")
    assert [t["version"] for t in trees] == [2, 1] and trees[0]["analysis_version"] == 2
    assert get(api_client, case_id, "strategy/compare?base=1&target=2")["target_version"] == 2


def test_old_mock_rows_are_kept_and_labelled(api_client, case):
    user_id, case_id = case
    first = run_analysis(api_client, case_id)
    sql_as(api_client.app.state.settings.database_url, user_id,
           """
           INSERT INTO public.case_analyses (case_id, organization_id, version, supersedes_id, trigger, status,
             fact_set_hash, fact_ids, provider, origin, result, created_by, document_ids)
           SELECT case_id, organization_id, 2, id, 'manual', status, fact_set_hash, fact_ids, 'mock', 'ai_mock',
                  result, created_by, '{}' FROM public.case_analyses WHERE id = :i RETURNING id
           """, i=first["id"])
    latest = get(api_client, case_id, "analysis")
    assert latest["origin"] == "ai_mock" and latest["provenance"]["legacy_mock"] is True
    assert get(api_client, case_id, "analysis/versions/1")["provenance"]["legacy_mock"] is False  # history intact


# ------------------------------------------------------------------ pure helpers
def _fact(fid, doc=None, hearing=None):
    return {"id": fid, "sources": [{"document_id": doc}] if doc else [],
            "attributes": {"hearing_id": str(hearing)} if hearing else {}}


def test_select_facts_by_document_or_hearing_and_default_all():
    d1, d2, h1 = uuid4(), uuid4(), uuid4()
    facts = [_fact(uuid4(), d1), _fact(uuid4(), d2), _fact(uuid4(), hearing=h1), _fact(uuid4())]
    assert select_facts(facts, None) == facts
    assert select_facts(facts, FactSelection()) == facts
    assert select_facts(facts, FactSelection(document_ids=[d1])) == [facts[0]]
    assert select_facts(facts, FactSelection(hearing_ids=[h1])) == [facts[2]]
    assert select_facts(facts, FactSelection(document_ids=[d2], hearing_ids=[h1])) == [facts[1], facts[2]]


def test_outdated_reasons_compare_facts_and_latest_hearing_update():
    facts, update_id = [_fact(uuid4()), _fact(uuid4())], uuid4()
    made = datetime(2026, 12, 1, tzinfo=UTC)
    state = CurrentState(facts, update_id, made)
    assert outdated_reasons(facts_hash(facts), None, update_id, made, state) == []
    assert outdated_reasons(facts_hash(facts[:1]), None, update_id, made, state) == ["facts_changed"]
    assert outdated_reasons("0" * 64, None, uuid4(), made, state) == ["facts_changed", "hearing_changed"]
    only_first = {"document_ids": None, "hearing_ids": None}
    assert outdated_reasons(facts_hash(facts), only_first, update_id, made, state) == []
    # No hearing recorded in the version (or an older row): outdated only by an update entered after it.
    assert outdated_reasons(facts_hash(facts), None, None, made - timedelta(days=1), state) == ["hearing_changed"]
    assert outdated_reasons(facts_hash(facts), None, None, made + timedelta(days=1), state) == []
    assert outdated_reasons(facts_hash(facts), None, None, made, CurrentState(facts, None, None)) == []


def test_documents_changed_when_a_used_document_is_deleted_or_a_new_one_is_added():
    facts, used, other = [_fact(uuid4())], uuid4(), uuid4()
    made = datetime(2026, 12, 1, tzinfo=UTC)
    earlier, later = made - timedelta(days=1), made + timedelta(days=1)

    def reasons(*documents):
        return outdated_reasons(facts_hash(facts), None, None, made, CurrentState(facts, None, None, documents),
                                [used])

    assert reasons((used, earlier, None), (other, earlier, None)) == []
    assert reasons((used, earlier, later)) == ["documents_changed"]  # a document the version used was deleted
    assert reasons((used, earlier, None), (other, later, None)) == ["documents_changed"]  # added afterwards
    assert reasons((used, earlier, None), (other, later, later)) == []  # added and deleted again: no change


# ------------------------------------------------------------------ missing information
def test_missing_information_is_short_clear_and_never_raw_statute_text():
    provision = ("Whoever, being a police officer, wilfully neglects his duty or withdraws from the duties of his "
                 "office without permission shall be punished with imprisonment.")
    items = [
        "Date the complaint was refused",
        "Date the complaint was refused.",  # duplicate
        provision,  # raw statute text
        "Whoever, being a police officer, wilfully neglects his duty or withdraws from the duties of his of…",  # truncated
        " ".join(["word"] * 40),  # far too long
        "",
        "Name of the officer on duty",
    ]
    assert clean_missing(items, [provision]) == ["Date the complaint was refused", "Name of the officer on duty"]
    assert len(clean_missing([f"Missing item {i}" for i in range(20)], [])) == 8
