"""Priority score, reasons, filters and digest content: pure functions. SAMPLE_DATA_NOT_REAL_LAW."""

from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import uuid4

from app.config import PriorityWeights
from app.priorities.digest import digest_content, digest_due
from app.priorities.scoring import CaseSignals, score_case, sort_key
from app.priorities.service import Filters, build_dashboard, dhaka_today, matches, month_bounds

W = PriorityWeights()
QUIET = CaseSignals(reference_no="SAMPLE-0", days_to_hearing=None, days_to_deadline=None, overdue_deadlines=0,
                    facts_to_confirm=0, documents_processing=0, documents_failed=0, has_analysis=True,
                    analysis_outdated=False, has_strategy=True, strategy_outdated=False, open_tasks=0,
                    client_not_updated=False, days_inactive=0)


def codes(signals: CaseSignals) -> list[str]:
    return [r.code for r in score_case(signals, W).reasons]


def test_hearing_proximity_tiers():
    points = [score_case(replace(QUIET, days_to_hearing=d), W).score for d in (0, 1, 2, 3, 5, 7, 10, 14, 15)]
    assert points == [100, 100, 70, 70, 45, 45, 25, 25, 0]
    reason = score_case(replace(QUIET, days_to_hearing=2), W).reasons[0]
    assert (reason.code, reason.days, reason.points) == ("hearing_soon", 2, 70)


def test_quiet_case_scores_zero_and_opens_matter():
    p = score_case(QUIET, W)
    assert (p.score, p.reasons, p.next_action, p.urgent) == (0, (), "open_matter", False)


def test_reasons_carry_counts_and_sort_by_points():
    s = replace(QUIET, days_to_hearing=2, facts_to_confirm=3, analysis_outdated=True, strategy_outdated=True,
                open_tasks=4, documents_failed=1)
    p = score_case(s, W)
    assert [r.code for r in p.reasons] == ["hearing_soon", "documents_failed", "facts_to_confirm",
                                           "analysis_outdated", "strategy_outdated", "open_tasks"]
    assert next(r for r in p.reasons if r.code == "facts_to_confirm").count == 3
    assert p.score == 70 + 20 + 15 + 15 + 10 + 10
    assert (p.next_action, p.next_action_tab) == ("retry_documents", "documents")  # highest actionable reason
    assert p.urgent


def test_missing_analysis_and_strategy_replace_outdated():
    assert codes(replace(QUIET, has_analysis=False, analysis_outdated=True, has_strategy=False)) == [
        "analysis_missing", "strategy_missing"]


def test_deadlines_overdue_beats_soon():
    assert codes(replace(QUIET, days_to_deadline=-2, overdue_deadlines=2)) == ["deadline_overdue"]
    assert score_case(replace(QUIET, days_to_deadline=3), W).score == W.deadline_within_3_days
    assert score_case(replace(QUIET, days_to_deadline=6), W).score == W.deadline_within_7_days
    assert codes(replace(QUIET, days_to_deadline=8)) == []
    assert score_case(replace(QUIET, days_to_deadline=-1, overdue_deadlines=1), W).next_action == "review_deadlines"


def test_inactive_only_without_a_hearing_date():
    assert codes(replace(QUIET, days_inactive=31)) == ["inactive"]
    assert codes(replace(QUIET, days_inactive=30)) == []
    assert "inactive" not in codes(replace(QUIET, days_inactive=90, days_to_hearing=40))
    assert score_case(replace(QUIET, days_inactive=45), W).next_action == "set_hearing_date"


def test_client_not_updated_reason():
    p = score_case(replace(QUIET, client_not_updated=True), W)
    assert [r.code for r in p.reasons] == ["client_not_updated"] and p.next_action_tab == "summary"


def test_weights_come_from_configuration():
    heavy = W.model_copy(update={"facts_to_confirm": 500})
    s = replace(QUIET, days_to_hearing=0, facts_to_confirm=1)
    assert score_case(s, heavy).reasons[0].code == "facts_to_confirm"


def test_order_is_deterministic_with_tie_breaks():
    a = replace(QUIET, reference_no="SAMPLE-B", days_to_hearing=1)
    b = replace(QUIET, reference_no="SAMPLE-A", days_to_hearing=1)
    c = replace(QUIET, reference_no="SAMPLE-C", days_to_hearing=5, facts_to_confirm=9, open_tasks=1,
                documents_failed=1, client_not_updated=True)  # 45 + 15 + 10 + 20 + 20 = 110
    d = replace(QUIET, reference_no="SAMPLE-D")
    ranked = sorted([a, b, c, d], key=lambda s: sort_key(s, score_case(s, W)))
    assert [s.reference_no for s in ranked] == ["SAMPLE-C", "SAMPLE-A", "SAMPLE-B", "SAMPLE-D"]


def _row(ref, **extra):
    base = {"id": uuid4(), "reference_no": ref, "title": f"SAMPLE_DATA_NOT_REAL_LAW {ref}", "case_type": "civil",
            "court": "SAMPLE Court 1", "court_case_no": None, "clients": [], "next_hearing_id": None,
            "next_hearing_at": None, "next_court_room": None, "next_purpose": None, "hearings": [],
            "facts_to_confirm": 0, "documents_processing": 0, "documents_failed": 0, "analysis_id": uuid4(),
            "analysis_outdated": False, "tree_analysis_id": None, "last_update_at": None, "last_published_at": None,
            "open_tasks": 0, "tasks": [], "deadlines": [], "last_activity": datetime(2026, 12, 14, tzinfo=UTC)}
    base["tree_analysis_id"] = base["analysis_id"]
    return {**base, **extra}


def test_filters_match_court_type_client_and_search():
    client = {"id": str(uuid4()), "name": "SAMPLE client"}
    row = _row("SAMPLE-77", clients=[client], court_case_no="CR-12/2026")
    assert matches(row, Filters(court="SAMPLE Court 1", case_type="civil", client_id=client["id"], q="cr-12"))
    assert not matches(row, Filters(court="Other"))
    assert not matches(row, Filters(case_type="criminal"))
    assert not matches(row, Filters(client_id=uuid4()))
    assert not matches(row, Filters(q="nothing"))


def test_dashboard_deadlines_drafts_overdue_and_digest():
    today = date(2026, 12, 14)
    now = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)  # 09:00 Dhaka
    hearing = {"id": str(uuid4()), "scheduled_at": "2026-12-15T04:00:00+00:00", "court_room": "3", "purpose": None}
    rows = [
        _row("SAMPLE-1", hearings=[hearing], next_hearing_at=datetime(2026, 12, 15, 4, tzinfo=UTC),
             deadlines=[{"id": str(uuid4()), "title": "File reply", "due_date": "2026-12-12",
                         "source": "court_order", "status": "confirmed"},
                        {"id": str(uuid4()), "title": "Date in order", "due_date": "2026-12-16",
                         "source": "order_text_suggestion", "status": "draft"}]),
        _row("SAMPLE-2", tasks=[{"id": str(uuid4()), "title": "Collect affidavit", "due_date": "2026-12-16",
                                 "source": "manual", "status": "open", "completed_at": None,
                                 "created_at": "2026-12-01T00:00:00+00:00"}], open_tasks=1),
    ]
    board = build_dashboard(rows, today=today, month="2026-12", now=now, weights=W, filters=Filters())
    assert [p["reference_no"] for p in board["priorities"]] == ["SAMPLE-1", "SAMPLE-2"]
    assert [r["code"] for r in board["priorities"][0]["reasons"]][:2] == ["hearing_soon", "deadline_overdue"]
    assert board["hearings"][0]["bucket"] == "tomorrow"
    overdue = board["deadlines"][0]
    assert (overdue["title"], overdue["days_remaining"], overdue["overdue"]) == ("File reply", -2, True)
    assert [d["status"] for d in board["draft_deadlines"]] == ["draft"]  # drafts never in the counted list
    assert board["deadlines"][1]["kind"] == "task" and board["deadlines"][1]["days_remaining"] == 2
    strict = W.model_copy(update={"urgent_threshold": 150})  # SAMPLE-1: 100 + 90; SAMPLE-2: 60 + 10
    urgent = build_dashboard(rows, today=today, month="2026-12", now=now, weights=strict,
                             filters=Filters(urgent_only=True))
    assert [p["reference_no"] for p in urgent["priorities"]] == ["SAMPLE-1"]

    content = digest_content(board, today)
    assert content["hearings_tomorrow"] == 1 and content["deadlines_soon"] == 1 and content["overdue_deadlines"] == 1
    assert digest_content({"hearings": [], "deadlines": [], "tasks": []}, today) is None


def test_dhaka_day_month_and_digest_hour():
    assert dhaka_today(datetime(2026, 12, 14, 18, 30, tzinfo=UTC)) == date(2026, 12, 15)  # 00:30 Dhaka
    assert month_bounds("2026-02", date(2026, 12, 14))[1:] == (date(2026, 2, 1), date(2026, 3, 1))
    assert month_bounds("bad", date(2026, 12, 14))[0] == "2026-12"
    from app.config import Settings

    settings = Settings(_env_file=None, app_env="test", llm_provider="ollama", llm_approved_providers="ollama")
    assert not digest_due(datetime(2026, 12, 14, 1, 59, tzinfo=UTC), settings)  # 07:59 Dhaka
    assert digest_due(datetime(2026, 12, 14, 2, 0, tzinfo=UTC), settings)  # 08:00 Dhaka
