"""Structured client-summary sections. All case content is SAMPLE_DATA_NOT_REAL_LAW."""

import json
import re
from datetime import date, datetime, timezone

from app.client_summaries.sections import (
    HEADINGS,
    HearingPart,
    SummarySections,
    clean_sections,
    client_action_ok,
    flat_text,
    format_date,
    is_junk_order,
    visible,
)
from app.client_summaries.text import DISCLAIMER_BN, DISCLAIMER_EN
from app.hearing_updates.service import client_summary
from tests.step_c_helpers import ORIGIN, lawyer_with_case, sql_as
from tests.support.fake_llm import FakeLLM
from tests.test_analysis import NEGLECT, add_fact
from tests.test_client_summary import NEXT, create, url
from tests.test_hearing_reassessment import make_hearing, update

_LATIN_WORD = re.compile(r"[A-Za-z]{2,}")


def test_dates_use_month_names_and_the_summary_language_digits():
    assert format_date("2026-12-22", "bn") == "২২ ডিসেম্বর ২০২৬"
    assert format_date("2026-12-22", "en") == "22 December 2026"
    assert format_date("2031-03-05", "bn") == "৫ মার্চ ২০৩১"
    assert format_date(None, "bn") == "" and format_date("not a date", "en") == ""


def test_client_actions_are_only_things_a_client_can_do():
    for ok in ("মূল চুক্তিপত্র নিয়ে আসুন।", "শুনানির দিন আদালতে উপস্থিত থাকুন।", "আপনার আইনজীবীর সাথে যোগাযোগ করুন।",
               "Bring the original cheque.", "Contact your lawyer before the hearing."):
        assert client_action_ok(ok), ok
    for bad in ("সংশ্লিষ্ট আইন ও বিধি সংগ্রহ করুন।", "১৩৮ ধারা পড়ে দেখুন।", "এ বিষয়ে গবেষণা করুন।",
                "Research the relevant laws.", "Collect the applicable regulations.", ""):
        assert not client_action_ok(bad), bad


def test_junk_order_text_is_recognised():
    for junk in ("lol", "test", "ok ok", "asdf asdf asdf asdf", "  ", None, "১২৩"):
        assert is_junk_order(junk), junk
    assert not is_junk_order("The court directed the officer to file a written reply.")
    assert not is_junk_order("আদালত বাদীকে লিখিত জবাব দাখিলের নির্দেশ দিয়েছেন।")


def _sample(language: str = "bn") -> SummarySections:
    return SummarySections(
        case_overview="এই মামলাটি একটি চেক ডিসঅনার বিষয়ে।",
        current_status="",
        last_hearing=HearingPart(date="2026-12-01", summary="আদালত জবাব দেওয়ার সময় দিয়েছে।"),
        next_hearing=HearingPart(date=None, summary=""),
        client_actions=["মূল চেক নিয়ে আসুন।", "সংশ্লিষ্ট আইন সংগ্রহ করুন।"],
        next_steps=["আপনার আইনজীবী জবাব দাখিল করবেন।"],
        law_mention="", notes="No notes at this time.")


def test_sections_render_in_order_with_bangla_headings_and_empty_ones_hidden():
    sections = clean_sections(_sample(), "bn")
    shown = visible(sections, "bn")
    assert [key for key, _, _ in shown] == ["case_overview", "last_hearing", "client_actions", "next_steps"]
    assert [heading for _, heading, _ in shown] == [HEADINGS["bn"][k] for k, _, _ in shown]
    # The hearing shows its formatted date, then the plain summary; lists are one item per line.
    assert shown[1][2] == ["১ ডিসেম্বর ২০২৬", "আদালত জবাব দেওয়ার সময় দিয়েছে।"]
    assert shown[2][2] == ["মূল চেক নিয়ে আসুন।"]  # "collect the law" was dropped


def test_a_bangla_summary_has_no_english_filler_and_one_disclaimer():
    body = flat_text(clean_sections(_sample(), "bn"), "bn")
    assert "No notes" not in body and not _LATIN_WORD.search(body)
    assert body.count(DISCLAIMER_BN) == 1 and DISCLAIMER_EN not in body
    assert "• মূল চেক নিয়ে আসুন।" in body.splitlines()
    for english in HEADINGS["en"].values():
        assert english not in body


def test_an_english_summary_uses_english_headings_and_dates():
    sections = SummarySections(case_overview="This case is about a cheque.",
                               next_hearing=HearingPart(date="2026-12-22", summary="Evidence may be taken."))
    body = flat_text(clean_sections(sections, "en"), "en")
    assert body.startswith("About the case\nThis case is about a cheque.")
    assert "Next hearing\n22 December 2026\nEvidence may be taken." in body
    assert body.count(DISCLAIMER_EN) == 1 and DISCLAIMER_BN not in body


def test_hearing_draft_for_the_client_never_quotes_junk_order_text():
    held = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    _, body, language = client_summary(held, "lol", date(2026, 12, 22), True)
    assert language == "en" and "lol" not in body and "The court's order" not in body
    assert "1 December 2026" in body and "22 December 2026" in body
    _, body, language = client_summary(held, "আদালত বাদীকে লিখিত জবাব দাখিলের নির্দেশ দিয়েছেন।", date(2026, 12, 22),
                                       True)
    assert language == "bn" and "২২ ডিসেম্বর ২০২৬" in body and "আদালতের আদেশ: আদালত" in body


class ResearchyLLM(FakeLLM):
    """Asks the client to research laws and adds English filler: both must be removed."""

    def complete_json(self, system, user, schema_name, schema):
        raw = super().complete_json(system, user, schema_name, schema)
        if schema_name != "ClientSummaryDraft":
            return raw
        data = json.loads(raw)
        data["client_actions"] = ["সংশ্লিষ্ট আইন ও বিধি সংগ্রহ করুন।", *data["client_actions"]]
        data["notes"] = "No additional notes."
        return json.dumps(data, ensure_ascii=False)


def _case_with_hearing(api_client, name: str, order: str | None = None):
    _, case_id = lawyer_with_case(api_client, name)
    add_fact(api_client, case_id, NEGLECT)
    assert api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={}).status_code == 201
    assert api_client.post(f"/api/v1/lawyer/cases/{case_id}/strategy", headers=ORIGIN, json={}).status_code == 201
    hearing = make_hearing(api_client, case_id)
    extra = {"order_text": order} if order else {}
    result = update(api_client, case_id, hearing["id"], next_hearing_date=NEXT, next_hearing_confirmed=True, **extra)
    return case_id, result


def test_ai_summary_is_stored_as_sections_with_record_dates_and_filtered_actions(api_client):
    api_client.app.state.llm_override = ResearchyLLM()
    case_id, _ = _case_with_hearing(api_client, "summary-sections")
    summary = create(api_client, case_id)
    sections = summary["sections_bn"]
    assert sections["next_hearing"]["date"] == "2031-03-15"  # from the record, never from the model
    assert sections["last_hearing"]["date"] == "2025-01-10" and sections["last_hearing"]["summary"]
    assert sections["client_actions"] and all(client_action_ok(a) for a in sections["client_actions"])
    assert not any("আইন ও বিধি" in a for a in sections["client_actions"])
    assert sections["notes"] == ""  # English filler removed from the Bangla summary
    body = summary["body_bn"]
    assert "১৫ মার্চ ২০৩১" in body and HEADINGS["bn"]["client_actions"] in body
    assert all(re.search("[ঀ-৿]", line) for line in body.splitlines() if line.strip())  # no English-only line
    assert body.count(DISCLAIMER_BN) == 1 and summary["number_check"]["ok"] is True


def test_junk_order_text_is_not_sent_to_the_model_or_shown_to_the_client(api_client, local_app_user_database_url):
    case_id, result = _case_with_hearing(api_client, "summary-junk-order", order="lol")
    summary = create(api_client, case_id)
    assert summary["input"]["hearing"]["order_summary"] is None
    assert summary["sections_bn"]["last_hearing"]["summary"] == ""
    assert summary["sections_bn"]["last_hearing"]["date"] == "2025-01-10"  # the date is still shown
    assert "lol" not in summary["body_bn"]
    lawyer = summary["created_by"]
    draft = sql_as(local_app_user_database_url, lawyer, "SELECT body FROM public.client_visible_updates WHERE id = :i",
                   i=result["client_update_id"])[0][0]
    assert "lol" not in draft


def test_a_lawyer_edit_keeps_record_dates_and_rejects_research_actions(api_client):
    case_id, _ = _case_with_hearing(api_client, "summary-sections-edit")
    draft = create(api_client, case_id)
    edit_url = url(case_id, f"/{draft['id']}/versions")
    research = {**draft["sections_bn"], "client_actions": ["আইনের ধারা খুঁজে বের করুন।"]}
    refused = api_client.post(edit_url, headers=ORIGIN, json={
        "base_version": 1, "title_bn": draft["title_bn"], "sections_bn": research})
    assert refused.status_code == 422
    old_format = api_client.post(edit_url, headers=ORIGIN, json={
        "base_version": 1, "title_bn": draft["title_bn"], "body_bn": "শুধু লেখা।"})
    assert old_format.status_code == 422  # a structured summary is edited by section
    moved = {**draft["sections_bn"], "next_hearing": {"date": "2040-01-01", "summary": "সাক্ষ্য নেওয়া হবে।"},
             "notes": "", "client_actions": ["মূল চেক নিয়ে আসুন।", " "]}
    edited = api_client.post(edit_url, headers=ORIGIN, json={
        "base_version": 1, "title_bn": draft["title_bn"], "sections_bn": moved})
    assert edited.status_code == 201, edited.text
    sections = edited.json()["sections_bn"]
    assert sections["next_hearing"] == {"date": "2031-03-15", "summary": "সাক্ষ্য নেওয়া হবে।"}
    assert sections["client_actions"] == ["মূল চেক নিয়ে আসুন।"]
