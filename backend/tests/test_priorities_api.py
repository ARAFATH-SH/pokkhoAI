"""Today / Priorities API against PostgreSQL with RLS. All case content is SAMPLE_DATA_NOT_REAL_LAW."""

import asyncio
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import text

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database import create_database_engine, user_transaction
from app.priorities.digest import run_daily_digest, write_digest
from app.priorities.service import DHAKA, dhaka_today
from tests.step_c_helpers import ORIGIN, lawyer_with_case, new_client, sql_as
from tests.test_analysis import NEGLECT, add_fact
from tests.test_phase2_exit import create_case

BASE = "/api/v1/lawyer"


def dhaka_at(days: int, hour: int = 10) -> str:
    day = dhaka_today(datetime.now(UTC)) + timedelta(days=days)
    return datetime.combine(day, time(hour), tzinfo=DHAKA).isoformat()


def hearing(client, case_id, days, confirmed=True):
    response = client.post(f"{BASE}/cases/{case_id}/hearings", headers=ORIGIN, json={
        "scheduled_at": dhaka_at(days), "purpose": "SAMPLE hearing", "court_room": "SAMPLE room 2",
        "date_confirmed": confirmed})
    assert response.status_code == 201, response.text
    return response.json()


def board(client, **params):
    response = client.get(f"{BASE}/priorities", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def row_for(data, case_id):
    return next(p for p in data["priorities"] if p["case_id"] == case_id)


def test_scoring_order_reasons_and_hearing_buckets(api_client):
    _, near = lawyer_with_case(api_client, "prio-order")
    later = create_case(api_client, "SAMPLE-prio-later")
    quiet = create_case(api_client, "SAMPLE-prio-quiet")
    hearing(api_client, near, 1)
    hearing(api_client, later, 5)
    hearing(api_client, quiet, 2, confirmed=False)  # tentative dates never count
    add_fact(api_client, quiet, NEGLECT)

    data = board(api_client)
    ids = [p["case_id"] for p in data["priorities"]]
    assert set(ids) == {near, later, quiet} and data["total_cases"] == 3
    assert ids.index(near) < ids.index(later)
    first = row_for(data, near)
    assert first["reasons"][0] == {"code": "hearing_soon", "points": 100, "count": None, "days": 1}
    assert {"analysis_missing", "strategy_missing"} <= {r["code"] for r in first["reasons"]}
    assert first["next_action"] == "run_analysis" and first["next_action_tab"] == "analysis"
    assert first["urgent"] and first["next_hearing_at"] is not None
    assert all(r["code"] != "hearing_soon" for r in row_for(data, quiet)["reasons"])
    buckets = {h["case_id"]: h["bucket"] for h in data["hearings"]}
    assert buckets == {near: "tomorrow", later: "this_week"}
    assert data["hearings"][0]["court_room"] == "SAMPLE room 2"

    assert [p["case_id"] for p in board(api_client, q="prio-later")["priorities"]] == [later]
    assert {p["case_id"] for p in board(api_client, urgent="true")["priorities"]} >= {near}


def test_only_own_cases_and_other_lawyers_hidden(api_client):
    _, mine = lawyer_with_case(api_client, "prio-a")
    hearing(api_client, mine, 0)
    task = api_client.post(f"{BASE}/cases/{mine}/tasks", headers=ORIGIN, json={"title": "SAMPLE prepare file"})
    assert task.status_code == 201, task.text
    other = new_client(api_client, 0)
    with other:
        _, theirs = lawyer_with_case(other, "prio-b")
        hearing(other, theirs, 0)
        their_view = board(other)
        assert [p["case_id"] for p in their_view["priorities"]] == [theirs]
        assert all(h["case_id"] == theirs for h in their_view["hearings"])
        assert all(t["case_id"] == theirs for t in their_view["tasks"])
        # Another lawyer cannot touch my task or add to my case: not found, never revealed.
        assert other.patch(f"{BASE}/tasks/{task.json()['id']}", headers=ORIGIN, json={"done": True}).status_code == 404
        assert other.post(f"{BASE}/cases/{mine}/tasks", headers=ORIGIN, json={"title": "x"}).status_code == 404
        assert other.post(f"{BASE}/cases/{mine}/deadlines", headers=ORIGIN,
                          json={"title": "x", "due_date": "2030-01-01"}).status_code == 404
    mine_view = board(api_client)
    assert [p["case_id"] for p in mine_view["priorities"]] == [mine]
    assert theirs not in {h["case_id"] for h in mine_view["hearings"]}


def test_deadlines_overdue_and_tasks_done_undo_audited(api_client, local_app_user_database_url):
    user_id, case_id = lawyer_with_case(api_client, "prio-deadline")
    today = dhaka_today(datetime.now(UTC))
    past = api_client.post(f"{BASE}/cases/{case_id}/deadlines", headers=ORIGIN, json={
        "title": "SAMPLE file written reply", "due_date": (today - timedelta(days=2)).isoformat()})
    assert past.status_code == 201 and past.json()["status"] == "confirmed"
    api_client.post(f"{BASE}/cases/{case_id}/deadlines", headers=ORIGIN, json={
        "title": "SAMPLE submit documents", "due_date": (today + timedelta(days=3)).isoformat()})

    data = board(api_client)
    first, second = data["deadlines"]
    assert (first["days_remaining"], first["overdue"]) == (-2, True)
    assert (second["days_remaining"], second["overdue"]) == (3, False)
    assert row_for(data, case_id)["reasons"][0]["code"] == "deadline_overdue"

    done = api_client.post(f"{BASE}/deadlines/{past.json()['id']}/actions", headers=ORIGIN, json={"action": "done"})
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert api_client.post(f"{BASE}/deadlines/{past.json()['id']}/actions", headers=ORIGIN,
                           json={"action": "confirm"}).status_code == 409

    task = api_client.post(f"{BASE}/cases/{case_id}/tasks", headers=ORIGIN, json={
        "title": "SAMPLE call witness", "due_date": (today - timedelta(days=1)).isoformat()}).json()
    listed = next(t for t in board(api_client)["tasks"] if t["id"] == task["id"])
    assert listed["overdue"] and listed["status"] == "open"
    assert api_client.patch(f"{BASE}/tasks/{task['id']}", headers=ORIGIN, json={"done": True}).json()["status"] == "done"
    assert api_client.patch(f"{BASE}/tasks/{task['id']}", headers=ORIGIN, json={"done": False}).json()["status"] == "open"
    actions = [r[0] for r in sql_as(local_app_user_database_url, user_id,
                                    "SELECT action FROM public.audit_logs WHERE case_id = :c ORDER BY id",
                                    c=UUID(case_id))]
    for expected in ("deadline.created", "deadline.done", "task.created", "task.done", "task.reopened"):
        assert expected in actions


def test_reassessment_creates_tasks_and_draft_deadline(api_client):
    _, case_id = lawyer_with_case(api_client, "prio-reassess")
    add_fact(api_client, case_id, NEGLECT)
    held = api_client.post(f"{BASE}/cases/{case_id}/hearings", headers=ORIGIN, json={
        "scheduled_at": "2025-01-10T10:00:00Z", "date_confirmed": True}).json()
    order = "SAMPLE_DATA_NOT_REAL_LAW order: reply to be filed; matter fixed on 15 March 2030."
    result = api_client.post(f"{BASE}/cases/{case_id}/hearings/{held['id']}/updates", headers=ORIGIN,
                             json={"order_text": order})
    assert result.status_code == 201, result.text

    data = board(api_client)
    tasks = [t for t in data["tasks"] if t["case_id"] == case_id]
    assert tasks and all(t["source"] == "reassessment" for t in tasks)
    assert len(tasks) == len(set(result.json()["tasks"]))
    draft = next(d for d in data["draft_deadlines"] if d["case_id"] == case_id)
    assert draft["due_date"] == "2030-03-15" and draft["status"] == "draft"
    assert all(d["id"] != draft["id"] for d in data["deadlines"])  # a draft is not counted
    assert "client_not_updated" in {r["code"] for r in row_for(data, case_id)["reasons"]}

    confirmed = api_client.post(f"{BASE}/deadlines/{draft['id']}/actions", headers=ORIGIN, json={
        "action": "confirm", "title": "SAMPLE reply due"}).json()
    assert confirmed["status"] == "confirmed" and confirmed["title"] == "SAMPLE reply due"
    assert any(d["id"] == draft["id"] for d in board(api_client)["deadlines"])


def test_daily_digest_once_per_day_own_cases_only(api_client, local_app_user_database_url):
    user_id, case_id = lawyer_with_case(api_client, "prio-digest")
    hearing(api_client, case_id, 0)
    hearing(api_client, case_id, 1)
    other = new_client(api_client, 0)
    with other:
        other_id, theirs = lawyer_with_case(other, "prio-digest-b")
        hearing(other, theirs, 0)
    app = api_client.app
    settings = app.state.settings
    today = dhaka_today(datetime.now(UTC))
    eight = datetime.combine(today, time(8, 5), tzinfo=DHAKA).astimezone(UTC)

    async def run():
        engine = create_database_engine(local_app_user_database_url)
        try:
            return await checks(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    async def checks(factory):
        async with factory() as session:
            due = set((await session.execute(text("SELECT app.digest_recipients(:d)"), {"d": today})).scalars())
        assert {user_id, other_id} <= due
        assert await run_daily_digest(factory, settings, eight - timedelta(hours=1)) == 0  # before 08:00 Dhaka
        results = []
        for _ in range(2):  # the second write is a no-op (one digest per lawyer per day)
            async with user_transaction(factory, user_id) as session:
                results.append(await write_digest(session, user_id, eight, settings))
        async with factory() as session:
            due_after = set((await session.execute(text("SELECT app.digest_recipients(:d)"), {"d": today})).scalars())
        return results, due_after

    results, due_after = asyncio.run(run())
    assert results == [True, False]
    assert user_id not in due_after and other_id in due_after

    listed = api_client.get(f"{BASE}/notifications").json()
    assert listed["unread_count"] == 1
    digest = listed["items"][0]
    assert digest["kind"] == "daily_digest"
    assert digest["data"]["hearings_today"] == 1 and digest["data"]["hearings_tomorrow"] == 1
    assert digest["data"]["case_ids"] == [case_id]  # never another lawyer's case
    assert "items" not in digest["data"]  # counts and case ids only, no case titles
    assert api_client.post(f"{BASE}/notifications/read", headers=ORIGIN).status_code == 204
    assert api_client.get(f"{BASE}/notifications").json()["unread_count"] == 0


def test_security_fixes_permissions_read_only_and_grants(api_client, local_app_user_database_url):
    from tests.test_document_delete_and_team import second_lawyer

    user_id, case_id = lawyer_with_case(api_client, "prio-perm")
    day = dhaka_today(datetime.now(UTC))
    today = day.isoformat()
    draft_id = sql_as(local_app_user_database_url, user_id, """
        INSERT INTO public.case_deadlines (case_id, organization_id, title, due_date, source, status, created_by)
        SELECT id, organization_id, 'SAMPLE draft', CAST(:d AS date), 'order_text_suggestion', 'draft', :u
        FROM public.cases WHERE id = :c RETURNING id""", c=UUID(case_id), u=user_id, d=day)[0][0]

    assistant = second_lawyer(api_client, case_id, {}, role="assistant")  # no can_edit_case
    with assistant:
        assert assistant.post(f"{BASE}/cases/{case_id}/deadlines", headers=ORIGIN,
                              json={"title": "SAMPLE", "due_date": today}).status_code == 403
        assert assistant.post(f"{BASE}/deadlines/{draft_id}/actions", headers=ORIGIN,
                              json={"action": "confirm"}).status_code == 403
        draft_id = str(draft_id)
        assert assistant.post(f"{BASE}/cases/{case_id}/tasks", headers=ORIGIN,
                              json={"title": "SAMPLE task"}).status_code == 201  # tasks stay open to the team

    confirmed = api_client.post(f"{BASE}/deadlines/{draft_id}/actions", headers=ORIGIN, json={
        "action": "confirm", "title": "SAMPLE reply", "due_date": today}).json()
    assert confirmed["title"] == "SAMPLE reply"
    details = sql_as(local_app_user_database_url, user_id, "SELECT details FROM public.audit_logs "
                     "WHERE object_id = :i AND action = 'deadline.confirm'", i=UUID(draft_id))[0][0]
    assert details["previous_title"] == "SAMPLE draft" and details["from"] == "draft"

    sql_as(local_app_user_database_url, user_id, "UPDATE public.cases SET status = 'closed' WHERE id = :c RETURNING id",
           c=UUID(case_id))
    assert api_client.post(f"{BASE}/deadlines/{draft_id}/actions", headers=ORIGIN,
                           json={"action": "done"}).status_code == 409

    # A request (user context set) never lists other lawyers; notification content is not updatable.
    assert sql_as(local_app_user_database_url, user_id, "SELECT app.digest_recipients(CAST(:d AS date))",
                  d=day) == []
    import pytest
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError):
        sql_as(local_app_user_database_url, user_id, "UPDATE public.notifications SET dedupe_key = NULL "
               "WHERE user_id = :u RETURNING id", u=user_id)
