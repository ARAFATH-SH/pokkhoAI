"""AI token usage: the organization's own dashboard and budget, and the platform admin report.

Counts only (tokens, calls, latency, cache hits); no prompt or document content is stored anywhere.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.admin.router import require_admin
from app.ai.usage import budget_status
from app.auth.dependencies import LawyerDep, UserSessionDep, require_same_origin
from app.errors import problem_responses

router = APIRouter(prefix="/api/v1", tags=["ai-usage"])
DaysQuery = Annotated[int, Query(ge=1, le=92, description="How many days back (Asia/Dhaka days)")]


class UsageRow(BaseModel):
    organization_id: UUID
    organization_name: str | None = None
    day: date
    feature: str = Field(description="fact_extraction, query_rewrite, case_analysis, analysis_delta, strategy, "
                                     "client_summary_bn, client_summary_en")
    calls: int = Field(description="Provider calls that answered")
    failed: int = Field(description="Provider calls that failed (rate limit, outage, invalid output)")
    cache_hits: int = Field(description="Answers reused without calling a model")
    input_tokens: int
    output_tokens: int
    cached_tokens: int = Field(description="Input tokens the provider served from its prompt cache")
    saved_tokens: int = Field(description="Tokens a cache hit avoided")
    avg_latency_ms: int


class BudgetOut(BaseModel):
    organization_id: UUID
    daily_used: int
    daily_limit: int = Field(description="0 = unlimited")
    monthly_used: int
    monthly_limit: int = Field(description="0 = unlimited")
    state: str = Field(description="ok | warning (80 % or more used) | exceeded (AI calls refused)")


class UsageReport(BaseModel):
    budget: BudgetOut | None = None
    rows: list[UsageRow]


class BudgetIn(BaseModel):
    daily_tokens: int | None = Field(default=None, ge=0, description="null = use ORG_DAILY_TOKEN_BUDGET; 0 = unlimited")
    monthly_tokens: int | None = Field(default=None, ge=0,
                                       description="null = use ORG_MONTHLY_TOKEN_BUDGET; 0 = unlimited")


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def _organization(session, user_id: UUID) -> UUID:
    org = await session.scalar(text(
        "SELECT organization_id FROM public.organization_members WHERE user_id = :u AND status = 'active' "
        "ORDER BY (org_role = 'owner') DESC, organization_id LIMIT 1"), {"u": user_id})
    if org is None:
        raise HTTPException(status_code=404, detail="No organization.")
    return org


@router.get(
    "/lawyer/ai-usage",
    summary="My organization's AI token usage and budget",
    description=("Per feature and day for the caller's organization, plus the daily/monthly token budget and its "
                 "state (warning from 80 %, refused at 100 %). Organization members only (row level security)."),
    response_model=UsageReport,
    responses=problem_responses(401, 403, 404, 422),
)
async def my_usage(request: Request, user: LawyerDep, session: UserSessionDep, days: DaysQuery = 30) -> UsageReport:
    org = await _organization(session, user.id)
    rows = await session.execute(text(
        """
        SELECT organization_id, (created_at AT TIME ZONE 'Asia/Dhaka')::date AS day, feature,
               count(*) FILTER (WHERE status = 'ok') AS calls, count(*) FILTER (WHERE status = 'failed') AS failed,
               count(*) FILTER (WHERE status = 'cache_hit') AS cache_hits,
               coalesce(sum(input_tokens), 0) AS input_tokens, coalesce(sum(output_tokens), 0) AS output_tokens,
               coalesce(sum(cached_tokens), 0) AS cached_tokens, coalesce(sum(saved_tokens), 0) AS saved_tokens,
               coalesce(avg(latency_ms) FILTER (WHERE status = 'ok'), 0)::bigint AS avg_latency_ms
        FROM public.llm_usage WHERE organization_id = :o AND created_at >= :since
        GROUP BY 1, 2, 3 ORDER BY 2 DESC, 3
        """), {"o": org, "since": _since(days)})
    budget = await budget_status(session, org, request.app.state.settings)
    return UsageReport(budget=BudgetOut(organization_id=org, **budget.as_dict()),
                       rows=[UsageRow(**r) for r in rows.mappings()])


@router.get(
    "/admin/ai-usage",
    summary="AI token usage across organizations (admin)",
    description="Platform admin only: per organization, feature and day. Counts only, no content.",
    response_model=UsageReport,
    responses=problem_responses(401, 403, 422),
)
async def admin_usage(admin: Annotated[object, Depends(require_admin)], session: UserSessionDep,
                      days: DaysQuery = 30) -> UsageReport:
    rows = await session.execute(text("SELECT * FROM app.llm_usage_report(:since) ORDER BY day DESC, 2, feature"),
                                 {"since": _since(days)})
    return UsageReport(rows=[UsageRow(**r) for r in rows.mappings()])


@router.put(
    "/admin/organizations/{organization_id}/token-budget",
    summary="Set an organization's token budget (admin)",
    description="Platform admin only. Overrides ORG_DAILY_TOKEN_BUDGET / ORG_MONTHLY_TOKEN_BUDGET for one organization.",
    response_model=BudgetIn,
    responses=problem_responses(401, 403, 404, 422),
    dependencies=[Depends(require_same_origin)],
)
async def set_budget(admin: Annotated[object, Depends(require_admin)], session: UserSessionDep,
                     organization_id: Annotated[UUID, Path(description="Organization ID")],
                     payload: Annotated[BudgetIn, Body(description="Token limits")]) -> BudgetIn:
    try:
        await session.execute(text("SELECT app.set_token_budget(:o, :d, :m)"),
                              {"o": organization_id, "d": payload.daily_tokens, "m": payload.monthly_tokens})
    except DBAPIError as error:
        sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
        if sqlstate == "42501":  # insufficient_privilege, raised by the function's admin check
            raise HTTPException(status_code=403, detail="Admin access is required.") from error
        if sqlstate == "23503":  # foreign key: no such organization
            raise HTTPException(status_code=404, detail="Organization was not found.") from error
        raise
    return payload

