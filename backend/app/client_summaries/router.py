from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import AIContext
from app.ai.llm import LLMNotConfigured, resolve_llm
from app.ai.usage import compact_json
from app.auth.dependencies import LawyerDep, SessionFactoryDep, UserSessionDep, request_ip, require_same_origin
from app.auth.repository import write_audit_event
from app.cases.dependencies import CaseAccessDep, CaseAccessShortDep, require_case_permission
from app.client_summaries import service
from app.client_summaries.staleness import CaseNow, outdated_reasons
from app.client_summaries.schemas import ClientSummaryOut, SummaryApprove, SummaryEdit
from app.client_summaries.sections import HearingPart, SummarySections, client_action_ok, flat_text
from app.client_summaries.text import check_text
from app.database import user_transaction
from app.errors import problem_responses

router = APIRouter(prefix="/api/v1/lawyer/cases/{case_id}/client-summaries", tags=["client-summaries"])
SummaryIdPath = Annotated[UUID, Path(description="Client summary version ID")]


async def _out(session: AsyncSession, row: dict, now: CaseNow | None = None) -> ClientSummaryOut:
    versions = (await session.execute(text(
        "SELECT (SELECT version FROM public.case_analyses WHERE id = :a), "
        "(SELECT version FROM public.strategy_trees WHERE id = :t)"),
        {"a": row["analysis_id"], "t": row["strategy_tree_id"]})).one()
    reasons = await outdated_reasons(session, row, now)
    return ClientSummaryOut(**row, analysis_version=versions[0], strategy_version=versions[1],
                            outdated=bool(reasons), outdated_reasons=reasons)


async def _audit(session, request: Request, user, action: str, row: dict, details: dict | None = None) -> None:
    await write_audit_event(
        session, action=action, actor_user_id=user.id, actor_role=user.role, object_type="client_summary",
        object_id=row["id"], case_id=row["case_id"], ip_address=request_ip(request),
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        request_id=getattr(request.state, "request_id", None), details={"version": row["version"], **(details or {})})


def _require_case_lawyer(access) -> None:
    """Drafting, editing and sharing what the client reads is for the lead or team lawyer, never an assistant."""
    if access.role not in ("lead_lawyer", "team_lawyer"):
        raise HTTPException(status_code=403, detail="Only the lead or team lawyer can prepare or share client summaries.")


async def _require_open(session: AsyncSession, case_id: UUID, lock: bool = False) -> None:
    """409 on a closed case. lock: one summary write per case at a time (until this transaction ends), so two
    approvals cannot both publish and two saves cannot take the same version number."""
    if lock:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('client_summary:' || :c, 0))"),
                              {"c": str(case_id)})
    state = await session.scalar(text("SELECT status FROM public.cases WHERE id = :c"), {"c": case_id})
    if state == "closed":
        raise HTTPException(status_code=409, detail="Closed cases are read-only.")


def _llm(request: Request):
    try:
        return resolve_llm(request.app)
    except LLMNotConfigured as error:
        raise HTTPException(status_code=503, detail=f"NOT_CONFIGURED: {error}") from error


@router.post(
    "",
    summary="Create a client summary (Bangla)",
    description=(
        "Builds a plain-language Bangla summary for the client from the latest analysis version, the strategy "
        "version built from it and the latest hearing, in one LLM call from a compact structured input (no "
        "documents, no statute text, no opponent moves or strengths). Code checks that every date, amount, case "
        "and section number matches the input and that no prediction or percentage appears; a failed check is "
        "regenerated once, then flagged for the lawyer. Stored as a new DRAFT version, never visible to the client "
        "until approved. Answers from the result cache when the input is unchanged. Requires can_run_ai. "
        "503 AI_PROVIDERS_UNAVAILABLE when every provider fails (nothing saved); 429 AI_TOKEN_BUDGET_EXCEEDED."
    ),
    response_model=ClientSummaryOut,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 422, 429, 503),
    dependencies=[Depends(require_same_origin)],
)
async def create_summary(request: Request, access: CaseAccessShortDep, user: LawyerDep,
                         session_factory: SessionFactoryDep) -> ClientSummaryOut:
    _require_case_lawyer(access)
    require_case_permission(access, "can_run_ai")
    llm = _llm(request)
    try:
        async with user_transaction(session_factory, user.id) as session:
            case_input, ids = await service.build_input(session, access.case_id)
        if ids["case_status"] == "closed":
            raise service.SummaryError(409, "Closed cases are read-only.")
        ctx = AIContext(session_factory, user.id, ids["organization_id"], access.case_id,
                        request.app.state.settings)
        title, sections, body, check, generated = await service.generate(ctx, llm, case_input, "bn")
    except service.SummaryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    async with user_transaction(session_factory, user.id) as session:
        await _require_open(session, access.case_id, lock=True)  # serialises version numbers per case
        row = await service.insert_version(session, access.case_id, user.id, {
            **ids, "input": case_input, "title_bn": title, "body_bn": body, "sections_bn": sections.model_dump(),
            "origin": "ai",
            "provider": generated.provider, "model": generated.model, "number_check": check})
        await _audit(session, request, user, "client_summary.drafted", row,
                     {"check_ok": check["ok"], "cache_hit": generated.cache_hit})
        return await _out(session, row)


@router.get("", summary="List client summary versions", description="All versions, newest first.",
            response_model=list[ClientSummaryOut], responses=problem_responses(401, 403, 404))
async def list_summaries(access: CaseAccessDep, session: UserSessionDep) -> list[ClientSummaryOut]:
    now = CaseNow(session, access.case_id)
    return [await _out(session, row, now) for row in await service.versions(session, access.case_id)]


@router.get("/latest", summary="Latest client summary version", description="404 when none exists yet.",
            response_model=ClientSummaryOut, responses=problem_responses(401, 403, 404))
async def latest_summary(access: CaseAccessDep, session: UserSessionDep) -> ClientSummaryOut:
    row = await service.latest(session, access.case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No client summary yet.")
    return await _out(session, row)


async def _latest_of(session: AsyncSession, case_id: UUID, summary_id: UUID) -> dict:
    row = await service.get(session, case_id, summary_id)
    newest = await service.latest(session, case_id)
    if newest["id"] != row["id"]:
        raise service.SummaryError(409, "A newer version exists. Reload and edit the latest version.")
    return row


def _edited(current: dict, payload: SummaryEdit) -> tuple[dict | None, str]:
    """(sections, flat text) of an edit. Structured summaries keep their record dates and must stay structured;
    client actions may only ask the client for things a client can do."""
    if current["sections_bn"] is None:
        if payload.body_bn is None:
            raise HTTPException(status_code=422, detail="This summary is in the old format; send body_bn.")
        return None, payload.body_bn
    if payload.sections_bn is None:
        raise HTTPException(status_code=422, detail="Edit this summary by section (sections_bn).")
    if not all(client_action_ok(item) for item in payload.sections_bn.client_actions if item.strip()):
        raise HTTPException(status_code=422, detail=(
            "Client actions must be things the client can do (bring papers, attend, contact you); never ask the "
            "client to research or collect laws."))
    old = SummarySections.model_validate(current["sections_bn"])
    edited = payload.sections_bn.model_copy(update={
        "last_hearing": HearingPart(date=old.last_hearing.date, summary=payload.sections_bn.last_hearing.summary),
        "next_hearing": HearingPart(date=old.next_hearing.date, summary=payload.sections_bn.next_hearing.summary),
        "client_actions": [i for i in payload.sections_bn.client_actions if i.strip()],
        "next_steps": [i for i in payload.sections_bn.next_steps if i.strip()]})
    return edited.model_dump(), flat_text(edited, "bn")


@router.post(
    "/{summary_id}/versions",
    summary="Save the lawyer's edit as a new version",
    description=("The lawyer edits the Bangla summary by section (sections_bn; hearing dates stay those of the "
                 "record; 422 when a client action asks the client to research laws), or, for a summary in the "
                 "old single-text format, its text (body_bn). Each save is a new draft version (never an overwrite); "
                 "editing after sharing also makes a new draft, and the client keeps seeing the last approved one "
                 "until this one is approved. The number check runs again and is shown, not enforced."),
    response_model=ClientSummaryOut,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def edit_summary(request: Request, access: CaseAccessDep, user: LawyerDep, session: UserSessionDep,
                       summary_id: SummaryIdPath,
                       payload: Annotated[SummaryEdit, Body(description="Edited Bangla title and text")]
                       ) -> ClientSummaryOut:
    _require_case_lawyer(access)
    await _require_open(session, access.case_id, lock=True)
    try:
        current = await _latest_of(session, access.case_id, summary_id)
    except service.SummaryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    if current["version"] != payload.base_version:
        raise HTTPException(status_code=409, detail="The summary changed since you opened it. Reload and edit again.")
    # The English text belongs to the version it was generated for: after a Bangla edit it must be generated
    # (and reviewed) again before it can be shared, so a sentence removed in Bangla never reaches the client.
    sections, body = _edited(current, payload)
    check = check_text(f"{payload.title_bn}\n{body}", current["input"])
    row = await service.insert_version(session, access.case_id, user.id, {
        **{k: current[k] for k in ("analysis_id", "strategy_tree_id", "hearing_id", "hearing_update_id", "input",
                                   "provider", "model")},
        "organization_id": await session.scalar(text("SELECT organization_id FROM public.cases WHERE id = :c"),
                                                {"c": access.case_id}),
        "title_bn": payload.title_bn, "body_bn": body, "sections_bn": sections, "origin": "lawyer_edit",
        "number_check": check})
    await _audit(session, request, user, "client_summary.edited", row, {"check_ok": check["ok"]})
    return await _out(session, row)


@router.post(
    "/{summary_id}/english",
    summary="Show English (generate on demand)",
    description=("Generates the English text from the SAME structured input as the Bangla (never a translation of "
                 "the Bangla), once per version, cached by input hash. Shown to the lawyer as a reference; shared "
                 "with the client only if chosen at approval. Requires can_run_ai."),
    response_model=ClientSummaryOut,
    responses=problem_responses(401, 403, 404, 409, 422, 429, 503),
    dependencies=[Depends(require_same_origin)],
)
async def english_summary(request: Request, access: CaseAccessShortDep, user: LawyerDep,
                          session_factory: SessionFactoryDep, summary_id: SummaryIdPath) -> ClientSummaryOut:
    _require_case_lawyer(access)
    require_case_permission(access, "can_run_ai")
    async with user_transaction(session_factory, user.id) as session:
        try:
            row = await service.get(session, access.case_id, summary_id)
            if not row["body_en"]:
                await _require_open(session, access.case_id)
                row = await _latest_of(session, access.case_id, summary_id)  # no tokens on old versions
        except service.SummaryError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail) from error
        organization_id = await session.scalar(text("SELECT organization_id FROM public.cases WHERE id = :c"),
                                               {"c": access.case_id})
        if row["body_en"]:
            return await _out(session, row)
    ctx = AIContext(session_factory, user.id, organization_id, access.case_id, request.app.state.settings)
    title, sections, body, check, generated = await service.generate(ctx, _llm(request), row["input"], "en")
    async with user_transaction(session_factory, user.id) as session:
        updated = (await session.execute(text(
            f"UPDATE public.client_summaries SET title_en = :t, body_en = :b, en_provider = :p, en_model = :m, "
            f"sections_en = CAST(:se AS jsonb), "
            f"number_check = number_check || jsonb_build_object('en', CAST(:nc AS jsonb)) "
            f"WHERE id = :i AND body_en IS NULL RETURNING {service.FIELDS}"),
            {"t": title, "b": body, "p": generated.provider, "m": generated.model, "i": row["id"],
             "se": compact_json(sections.model_dump()),
             "nc": compact_json(check)})).mappings().first()
        row = dict(updated) if updated else await service.get(session, access.case_id, summary_id)
        await _audit(session, request, user, "client_summary.english_generated", row,
                     {"check_ok": check["ok"], "cache_hit": generated.cache_hit})
        return await _out(session, row)


@router.post(
    "/{summary_id}/approve",
    summary="Approve & share with the client",
    description=("Publishes this version (the latest) to the client: it appears in the client's Summaries with a "
                 "Bangla PDF; the summary shared before it is withdrawn. share_english also shows the generated "
                 "English text to clients whose language is English. When the case changed since the analysis or "
                 "strategy the summary was built from (facts, documents, hearings, or a newer version), 409 "
                 "SUMMARY_OUTDATED unless confirm_outdated is true; the confirmation is audit-logged."),
    response_model=ClientSummaryOut,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def approve_summary(request: Request, access: CaseAccessDep, user: LawyerDep, session: UserSessionDep,
                          summary_id: SummaryIdPath,
                          payload: Annotated[SummaryApprove, Body(description="Sharing options")]) -> ClientSummaryOut:
    _require_case_lawyer(access)
    await _require_open(session, access.case_id, lock=True)  # one approval at a time per case
    try:
        row = await _latest_of(session, access.case_id, summary_id)
    except service.SummaryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    if row["status"] == "shared":
        raise HTTPException(status_code=409, detail="This version is already shared.")
    if payload.share_english and not row["body_en"]:
        raise HTTPException(status_code=409, detail="Generate the English text before sharing it.")
    reasons = await outdated_reasons(session, row)
    if reasons and not payload.confirm_outdated:
        raise HTTPException(status_code=409, detail={
            "code": "SUMMARY_OUTDATED", "params": {"reasons": ",".join(reasons)},
            "message": "Facts changed since this summary. Re-run analysis and strategy, then regenerate, "
                       "or confirm sharing this older version."})
    shared = await service.share(session, row, user.id, payload.share_english)
    if shared is None:
        raise HTTPException(status_code=409, detail="This version is already shared.")
    await _audit(session, request, user, "client_summary.shared", shared,
                 {"client_update_id": str(shared["client_update_id"]), "english": shared["share_english"],
                  "outdated_reasons": reasons, "confirmed_outdated": bool(reasons)})
    return await _out(session, shared)
