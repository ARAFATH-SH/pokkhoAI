from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.admin.storage import storage_report
from app.auth.dependencies import CurrentUserDep, SessionFactoryDep
from app.errors import problem_responses

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def require_admin(user: CurrentUserDep):
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access is required.")
    return user


AdminDep = Annotated[object, Depends(require_admin)]


class CaseStorage(BaseModel):
    case_id: UUID
    text_bytes: int = Field(description="Size of the extracted page text stored for the case")
    pages: int
    documents: int


class StorageResponse(BaseModel):
    database_bytes: int = Field(description="Total database size now")
    limit_bytes: int = Field(description="Configured limit (DB_SIZE_LIMIT_MB; Neon free plan is 512 MB)")
    usage_ratio: float = Field(description="database_bytes / limit_bytes")
    warning: bool = Field(description="True when usage passed DB_SIZE_WARN_RATIO (default 0.8)")
    total_text_bytes: int
    total_pages: int
    cases: list[CaseStorage] = Field(description="The cases holding the most text, largest first (`limit`, default 50)")


@router.get(
    "/storage",
    summary="Database size and text size per case",
    description=(
        "Admin only. Shows the database size against the configured limit and the extracted text held "
        "per case, so a runaway case is visible before the Neon quota is. Sizes only; no document text "
        "is returned. The worker also logs `storage.database_near_limit` when usage passes the warning "
        "ratio."
    ),
    response_model=StorageResponse,
    responses=problem_responses(401, 403),
)
async def storage(request: Request, admin: Annotated[object, Depends(require_admin)],
                  session_factory: SessionFactoryDep,
                  limit: Annotated[int, Query(ge=1, le=500, description="How many cases to list")] = 50,
                  ) -> StorageResponse:
    report = await storage_report(session_factory, admin.id, request.app.state.settings, limit)
    return StorageResponse(**{**report.__dict__, "cases": report.cases})
