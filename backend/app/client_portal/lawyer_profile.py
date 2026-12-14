"""Client portal: the profiles of the lawyers assigned to the client's case (Rule 8).

Only for a client member of an OPEN case, and only for lawyers who are active lead or team lawyers on that case
(app.client_case_lawyers / app.client_case_lawyer_profile, SECURITY DEFINER). Every field is null unless the
lawyer shows it to clients. Badges come only from verified, unexpired items. There is no public profile, no
profile of any other lawyer, and verification evidence or identity documents are never returned. Anything the
client may not see is 404.
"""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth.dependencies import ClientDep, SessionFactoryDep, UserSessionDep
from app.documents.storage import StorageNotConfigured, get_store
from app.errors import problem_responses
from app.lawyer.photo import PHOTO_READ_LIMIT, WEBP_RESPONSE, check_size, read_photo
from app.lawyer.professional import (
    AchievementEntry, Availability, EducationEntry, ExperienceEntry, ExpertiseEntry, MembershipEntry,
    NotableCaseEntry,
)
from app.lawyer.profile_schemas import CourtPractice, Designation, PracticeArea, SpokenLanguage
from app.lawyer.verification import ItemType, is_verified_lawyer
from app.rate_limit import enforce_user_quota

router = APIRouter(prefix="/api/v1/client/cases/{case_id}/lawyers", tags=["client-portal"])
CaseIdPath = Annotated[UUID, Path(description="Case ID")]
LawyerIdPath = Annotated[UUID, Path(description="User ID of a lawyer assigned to the case")]


class CaseLawyer(BaseModel):
    lawyer_id: UUID
    full_name: str
    case_role: Literal["lead_lawyer", "team_lawyer"]
    photo_id: UUID | None = Field(description="Set when the lawyer shows the photo")
    designation: Designation | None
    verified_lawyer: bool = Field(description="Bar Council enrollment and identity verified (and badges shown)")


class ClientLawyerProfile(BaseModel):
    """Only what the lawyer shows clients; every hidden or empty field is null."""

    lawyer_id: UUID
    full_name: str
    case_role: Literal["lead_lawyer", "team_lawyer"]
    photo_id: UUID | None
    designation: Designation | None
    designation_other: str | None
    firm: str | None
    location_district: str | None
    location_city: str | None
    languages: list[SpokenLanguage] | None
    languages_other: str | None
    phone: str | None
    email: str | None
    bar_association: str | None
    bar_enrollment_no: str | None
    enrollment_date: date | None
    hcd_enrollment_date: date | None
    ad_enrollment_date: date | None
    years_experience: int | None
    bio_bn: str | None
    bio_en: str | None
    practice_areas: list[PracticeArea] | None
    practice_areas_other: str | None
    court_practice: list[CourtPractice] | None
    court_practice_other: str | None
    courts: list[str] | None
    education: list[EducationEntry] | None
    experience: list[ExperienceEntry] | None
    memberships: list[MembershipEntry] | None
    expertise: list[ExpertiseEntry] | None
    notable_cases: list[NotableCaseEntry] | None
    specializations_summary: str | None
    achievements: list[AchievementEntry] | None
    availability: Availability | None
    office_address: str | None
    chamber_district: str | None
    chamber_map_url: str | None
    chamber_phone: str | None
    badges: list[ItemType] = Field(description="Verified, unexpired items (empty when the lawyer hides badges)")
    verified_lawyer: bool


async def _profile(session, case_id: UUID, lawyer_id: UUID) -> dict:
    row = await session.scalar(text("SELECT app.client_case_lawyer_profile(:c, :l)"), {"c": case_id, "l": lawyer_id})
    if row is None:
        raise HTTPException(status_code=404, detail="Lawyer was not found.")
    return row


@router.get("", summary="Lawyers on my case", response_model=list[CaseLawyer],
            description=("The lead and team lawyers assigned to this case (name always; photo, designation and the "
                         "'Verified lawyer' badge only when the lawyer shows them). Open cases with client "
                         "membership only; otherwise an empty list."),
            responses=problem_responses(401, 403, 422))
async def case_lawyers(case_id: CaseIdPath, user: ClientDep, session: UserSessionDep) -> list[CaseLawyer]:
    rows = await session.execute(text("SELECT * FROM app.client_case_lawyers(:c)"), {"c": case_id})
    return [CaseLawyer(**{**r, "photo_id": r["avatar_id"]}) for r in rows.mappings()]


@router.get("/{lawyer_id}/profile", summary="Profile of a lawyer on my case", response_model=ClientLawyerProfile,
            description=("Only the sections the lawyer shows to clients (the rest are null) and badges only for "
                         "verified, unexpired items. 404 for a lawyer not assigned to this case, another client's "
                         "case, or a closed case. Evidence and identity documents are never included."),
            responses=problem_responses(401, 403, 404, 422))
async def lawyer_profile(case_id: CaseIdPath, lawyer_id: LawyerIdPath, user: ClientDep,
                         session: UserSessionDep) -> ClientLawyerProfile:
    row = await _profile(session, case_id, lawyer_id)
    badges = list(row.pop("verified_items") or [])
    return ClientLawyerProfile.model_validate({**row, "badges": badges,
                                               "verified_lawyer": is_verified_lawyer(set(badges))})


@router.get("/{lawyer_id}/photo", summary="Photo of a lawyer on my case",
            description=("WebP, 512 or 96 pixels, only when that lawyer shows the photo to clients; otherwise 404. "
                         "At most 600 photo requests per hour per user."),
            response_class=Response, responses={**WEBP_RESPONSE, **problem_responses(401, 403, 404, 422, 429, 503)})
async def lawyer_photo(request: Request, case_id: CaseIdPath, lawyer_id: LawyerIdPath, user: ClientDep,
                       session: UserSessionDep, session_factory: SessionFactoryDep,
                       size: Annotated[int, Query(description="Square size in pixels: 512 or 96")] = 96) -> Response:
    check_size(size)
    await enforce_user_quota(session_factory, user.id, PHOTO_READ_LIMIT)
    row = await _profile(session, case_id, lawyer_id)
    if row.get("photo_id") is None:
        raise HTTPException(status_code=404, detail="Photo was not found.")
    try:
        store = get_store(request.app.state.settings)
    except StorageNotConfigured as error:
        raise HTTPException(status_code=503, detail=f"NOT_CONFIGURED: {error}") from error
    return await read_photo(store, lawyer_id, UUID(str(row["photo_id"])), size)
