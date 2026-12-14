"""AI client summaries: built from the latest analysis, the strategy built from it and the latest hearing.

Flow: create (Bangla only, one LLM call, cached by input) -> lawyer edits the Bangla (each save is a new
version; nothing is overwritten) -> optional English, generated on demand from the SAME structured input
(never translated from the Bangla) and cached -> "approve & share" publishes it to the client through
client_visible_updates (the earlier shared summary is withdrawn, so the client sees the latest approved
one). Drafts are never client-visible (Rule 8). Every step is audit-logged.
"""

import hashlib
from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import AIContext, structured_call
from app.ai.usage import compact_json
from app.client_summaries.sections import HearingPart, SummarySections, clean_sections, flat_text, is_junk_order
from app.client_summaries.text import (
    PROMPT_VERSION_BN,
    PROMPT_VERSION_EN,
    SYSTEM_BN,
    SYSTEM_EN,
    ClientSummaryDraft,
    apply_glossary,
    check_errors,
    check_text,
    to_bangla_digits,
    user_prompt,
)

DHAKA = ZoneInfo("Asia/Dhaka")
SUMMARY_BUDGET_SECONDS = 60.0
MAX_MOVES, MAX_NEEDED, MAX_ORDER_CHARS = 4, 5, 300

FIELDS = """id, case_id, version, supersedes_id, analysis_id, strategy_tree_id, hearing_id, hearing_update_id,
    input, input_hash, title_bn, body_bn, origin, provider, model, number_check, title_en, body_en, en_provider,
    en_model, sections_bn, sections_en, status, share_english, approved_by, approved_at, client_update_id, created_by, created_at"""


class SummaryError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


def _day(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(DHAKA).date().isoformat()
    return value.isoformat()


def _short(value: str, limit: int = 100) -> str:
    """At most `limit` characters, cut at a word boundary."""
    value = " ".join(value.split())
    return value if len(value) <= limit else value[:limit].rsplit(" ", 1)[0] + "…"


def _finding(finding: dict) -> dict:
    citation = finding["section_citation"]
    act, section = citation.get("act_title") or "", citation.get("section")
    needed = [_short(e["element"]) for e in finding["elements"] if e["status"] != "met"][:3]
    return {"provision": f"{act}, section {section}" if section else act,
            "status": "needs_information" if needed else "supported",
            "reason": ("still needed: " + "; ".join(needed)) if needed else "the confirmed facts support it"}


async def build_input(session: AsyncSession, case_id: UUID) -> tuple[dict, dict]:
    """(compact structured input, provenance ids). Only verified findings, our own first moves, the hearing."""
    case = (await session.execute(text(
        "SELECT title, court, court_case_no, case_type, organization_id, status FROM public.cases WHERE id = :c"),
        {"c": case_id})).mappings().one()
    analysis = (await session.execute(text(
        "SELECT id, result FROM public.case_analyses WHERE case_id = :c ORDER BY version DESC LIMIT 1"),
        {"c": case_id})).mappings().first()
    if analysis is None:
        raise SummaryError(409, "Run a case analysis first; the client summary is built from it.")
    tree = (await session.execute(text(
        "SELECT id, tree FROM public.strategy_trees WHERE case_id = :c AND analysis_id = :a "
        "ORDER BY version DESC LIMIT 1"), {"c": case_id, "a": analysis["id"]})).mappings().first()
    update = (await session.execute(text(
        "SELECT u.id, u.hearing_id, u.orders_directions, h.scheduled_at FROM public.hearing_updates u "
        "JOIN public.hearings h ON h.id = u.hearing_id WHERE u.case_id = :c "
        "ORDER BY u.created_at DESC, u.version DESC LIMIT 1"), {"c": case_id})).mappings().first()
    next_date = await session.scalar(text(
        "SELECT scheduled_at FROM public.hearings WHERE case_id = :c AND date_status = 'confirmed' "
        "AND scheduled_at >= now() ORDER BY scheduled_at LIMIT 1"), {"c": case_id})
    order = " ".join(((update["orders_directions"] or "") if update else "").split())
    findings = [_finding(f) for f in analysis["result"]["findings"] if f["section_citation"].get("verified")]
    moves = [m["move"][:150] for m in (tree["tree"]["root"]["children"] if tree else [])
             if m.get("actor") == "us" and m.get("verified")][:MAX_MOVES]
    case_input = {
        "case": {k: case[k] for k in ("title", "court", "court_case_no", "case_type") if case[k]},
        "findings": findings,
        "strategy_moves": moves,
        "needed": list(analysis["result"].get("missing_information", []))[:MAX_NEEDED],
        "hearing": {"last_date": _day(update["scheduled_at"]) if update else None,
                    # Junk or placeholder order text ("lol", "test") is never restated to the client.
                    "order_summary": None if is_junk_order(order) else order[:MAX_ORDER_CHARS],
                    "next_date": _day(next_date)},
    }
    ids = {"organization_id": case["organization_id"], "case_status": case["status"], "analysis_id": analysis["id"],
           "strategy_tree_id": tree["id"] if tree else None,
           "hearing_id": update["hearing_id"] if update else None, "hearing_update_id": update["id"] if update else None}
    return case_input, ids


def to_sections(draft: ClientSummaryDraft, case_input: dict, language: str) -> SummarySections:
    """The model's fields as sections; the hearing dates come from the input (the case record), not the model."""
    hearing = case_input.get("hearing") or {}
    return clean_sections(SummarySections(
        case_overview=draft.case_overview, current_status=draft.current_status,
        last_hearing=HearingPart(date=hearing.get("last_date"),
                                 summary=draft.last_hearing if hearing.get("order_summary") else ""),
        next_hearing=HearingPart(date=hearing.get("next_date"),
                                 summary=draft.next_hearing if hearing.get("next_date") else ""),
        client_actions=draft.client_actions, next_steps=draft.next_steps, law_mention=draft.law_mention,
        notes=draft.notes), language)


def _rendered(draft: ClientSummaryDraft, case_input: dict, language: str) -> tuple[str, SummarySections, str]:
    sections = to_sections(draft, case_input, language)
    title = " ".join(draft.title.split())
    if language == "bn":
        title = to_bangla_digits(apply_glossary(title))
    return title, sections, flat_text(sections, language)


async def generate(ctx: AIContext, llm, case_input: dict, language: str) -> tuple[str, SummarySections, str, dict,
                                                                                  object]:
    """(title, sections, flat text, check, generated): one call; if the code check fails, one more call with
    the errors."""
    system, version = (SYSTEM_BN, PROMPT_VERSION_BN) if language == "bn" else (SYSTEM_EN, PROMPT_VERSION_EN)
    feature = f"client_summary_{language}"
    generated = await structured_call(ctx, llm, ClientSummaryDraft, system, user_prompt(case_input),
                                      feature=feature, prompt_version=version, cache_input=case_input,
                                      budget_seconds=SUMMARY_BUDGET_SECONDS)
    title, sections, body = _rendered(generated.value, case_input, language)
    check = check_text(f"{title}\n{body}", case_input)
    if not check["ok"]:
        errors = check_errors(check)
        generated = await structured_call(ctx, llm, ClientSummaryDraft, system, user_prompt(case_input, errors),
                                          feature=feature, prompt_version=version,
                                          cache_input={"input": case_input, "errors": errors},
                                          budget_seconds=SUMMARY_BUDGET_SECONDS)
        title, sections, body = _rendered(generated.value, case_input, language)
        check = {**check_text(f"{title}\n{body}", case_input), "regenerated": True}
    return title, sections, body, check, generated


async def latest(session: AsyncSession, case_id: UUID) -> dict | None:
    row = (await session.execute(text(f"SELECT {FIELDS} FROM public.client_summaries WHERE case_id = :c "
                                      "ORDER BY version DESC LIMIT 1"), {"c": case_id})).mappings().first()
    return dict(row) if row else None


async def get(session: AsyncSession, case_id: UUID, summary_id: UUID) -> dict:
    row = (await session.execute(text(f"SELECT {FIELDS} FROM public.client_summaries WHERE case_id = :c AND id = :i"),
                                 {"c": case_id, "i": summary_id})).mappings().first()
    if row is None:
        raise SummaryError(404, "Client summary was not found.")
    return dict(row)


async def versions(session: AsyncSession, case_id: UUID) -> list[dict]:
    rows = await session.execute(text(f"SELECT {FIELDS} FROM public.client_summaries WHERE case_id = :c "
                                      "ORDER BY version DESC"), {"c": case_id})
    return [dict(r) for r in rows.mappings()]


async def insert_version(session: AsyncSession, case_id: UUID, user_id: UUID, values: dict) -> dict:
    previous = await latest(session, case_id)
    row = (await session.execute(text(
        f"""
        INSERT INTO public.client_summaries (case_id, organization_id, version, supersedes_id, analysis_id,
          strategy_tree_id, hearing_id, hearing_update_id, input, input_hash, title_bn, body_bn, origin, provider,
          model, number_check, title_en, body_en, en_provider, en_model, sections_bn, created_by)
        VALUES (:c, :o, :v, :sup, :a, :t, :h, :hu, CAST(:input AS jsonb), :ih, :tb, :bb, :origin, :p, :m,
                CAST(:nc AS jsonb), :te, :be, :ep, :em, CAST(:sb AS jsonb), :u)
        RETURNING {FIELDS}
        """), {"c": case_id, "o": values["organization_id"], "v": (previous["version"] + 1) if previous else 1,
               "sup": previous["id"] if previous else None, "a": values["analysis_id"],
               "t": values["strategy_tree_id"], "h": values["hearing_id"], "hu": values["hearing_update_id"],
               "input": compact_json(values["input"]), "ih": hashlib.sha256(compact_json(values["input"]).encode())
               .hexdigest(), "tb": values["title_bn"], "bb": values["body_bn"], "origin": values["origin"],
               "p": values.get("provider"), "m": values.get("model"), "nc": compact_json(values["number_check"]),
               "te": values.get("title_en"), "be": values.get("body_en"), "ep": values.get("en_provider"),
               "em": values.get("en_model"), "u": user_id,
               "sb": compact_json(values["sections_bn"]) if values.get("sections_bn") is not None else None})).mappings().one()
    return dict(row)


async def share(session: AsyncSession, row: dict, user_id: UUID, share_english: bool) -> dict | None:
    """Publish this version to the client; the summary shared before it is withdrawn."""
    await session.execute(text(
        "UPDATE public.client_visible_updates SET status = 'withdrawn', withdrawn_at = now() "
        "WHERE case_id = :c AND summary_id IS NOT NULL AND status = 'published'"), {"c": row["case_id"]})
    english = share_english and bool(row["body_en"])
    update_id = await session.scalar(text(
        """
        INSERT INTO public.client_visible_updates (case_id, organization_id, title, body, language, status,
          drafted_by_ai, approved_by, published_at, summary_id, alt_title, alt_body, alt_language, sections,
          alt_sections)
        SELECT :c, c.organization_id, :t, :b, 'bn', 'published', true, :u, now(), :s, :at, :ab, :al,
               CAST(:sec AS jsonb), CAST(:asec AS jsonb)
        FROM public.cases c WHERE c.id = :c
        RETURNING id
        """), {"c": row["case_id"], "t": row["title_bn"], "b": row["body_bn"], "u": user_id, "s": row["id"],
               "at": row["title_en"] if english else None, "ab": row["body_en"] if english else None,
               "al": "en" if english else None,
               "sec": compact_json(row["sections_bn"]) if row["sections_bn"] is not None else None,
               "asec": compact_json(row["sections_en"]) if english and row["sections_en"] is not None else None})
    updated = (await session.execute(text(
        f"UPDATE public.client_summaries SET status = 'shared', approved_by = :u, approved_at = :now, "
        f"client_update_id = :cu, share_english = :e WHERE id = :i AND status = 'draft' RETURNING {FIELDS}"),
        {"u": user_id, "now": datetime.now(UTC), "cu": update_id, "e": english, "i": row["id"]})).mappings().first()
    return dict(updated) if updated else None  # None: shared meanwhile (the caller rolls back)
