"""Lawyer profile request/response models and validation.

All text is NFC-normalized before its length is checked (Bangla input often
arrives decomposed). Phones are Bangladesh mobiles stored as +8801XXXXXXXXX.
"""

import re
import unicodedata
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.lawyer.professional import (
    DHAKA, MIN_YEAR, AchievementEntry, Availability, EducationEntry, ExperienceEntry, ExpertiseEntry,
    MembershipEntry, NotableCaseEntry,
)

PracticeArea = Literal["criminal", "civil", "family", "land", "labour", "commercial", "cheque_ni_act", "other"]
SpokenLanguage = Literal["bn", "en", "other"]
Designation = Literal["advocate", "senior_advocate", "barrister", "other"]
CourtPractice = Literal["appellate_division", "high_court_division", "district_sessions", "metropolitan",
                        "tribunal", "other"]
# Sections a lawyer can show their clients ("Show to my clients"). The name is always shown. firm = chamber or
# law firm; bar_enrollment_no = the whole enrollment block; courts = court practice; office_address = the
# chamber address block. Identity/credential documents and evidence files are never shown.
VisibleField = Literal["photo", "designation", "firm", "location", "languages", "phone", "email", "bar_association",
                       "bar_enrollment_no", "years_experience", "bio", "practice_areas", "courts", "education",
                       "experience", "memberships", "expertise", "notable_cases", "specializations", "achievements",
                       "availability", "office_address", "verified_badges"]
DEFAULT_VISIBLE_FIELDS: list[VisibleField] = ["photo", "designation", "firm", "practice_areas", "courts",
                                              "languages", "availability", "verified_badges", "phone"]

_BD_MOBILE = re.compile(r"^(?:\+?880|0)?(1[3-9]\d{8})$")


def nfc_value(value: object) -> object:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value).strip()
    if isinstance(value, list):
        return [nfc_value(item) for item in value]
    return value


def normalize_bd_number(value: str) -> str:
    """Any Bangladesh number (mobile or land line) -> +880 followed by 7-10 digits."""
    digits = re.sub(r"[\s\-()]", "", value)
    match = re.match(r"^(?:\+?880|0)(\d{7,10})$", digits)
    if not match:
        raise ValueError("Phone must be a Bangladesh number, e.g. +8802XXXXXXX or 01XXXXXXXXX.")
    return f"+880{match.group(1)}"


def normalize_bd_phone(value: str) -> str:
    """'+8801712345678', '8801712345678', '01712345678' (spaces/dashes allowed) -> '+8801712345678'."""
    digits = re.sub(r"[\s\-()]", "", value)
    match = _BD_MOBILE.match(digits)
    if not match:
        raise ValueError("Phone must be a Bangladesh mobile number: +8801XXXXXXXXX.")
    return f"+880{match.group(1)}"


class Completeness(BaseModel):
    percent: int = Field(ge=0, le=100, description="Share of profile items filled in (for the lawyer only)")
    missing: list[str] = Field(description="Items still missing, e.g. 'education', 'identity_verified'")


class LawyerProfileResponse(BaseModel):
    full_name: str
    email: str = Field(description="Login email (not editable here, never shown to clients)")
    phone: str | None = Field(description="Account phone")
    preferred_language: Literal["en", "bn"]
    chamber_name: str | None = Field(description="Current chamber or law firm")
    organization_name: str
    can_edit_organization: bool = Field(description="True for organization owners")
    designation: Designation | None
    designation_other: str | None
    bar_association: str | None = Field(description="Bar Association membership, e.g. 'Dhaka Bar Association'")
    bar_enrollment_no: str | None = Field(description="Bangladesh Bar Council enrollment number")
    enrollment_date: date | None = Field(description="Bar Council enrollment date")
    hcd_enrollment_date: date | None = Field(description="High Court Division enrollment date, if any")
    ad_enrollment_date: date | None = Field(description="Appellate Division enrollment date, if any")
    years_experience: int | None = Field(description="The lawyer's own number (used when no enrollment date)")
    experience_years: int | None = Field(description="Years of experience shown: from the enrollment year if given")
    experience_source: Literal["enrollment", "manual"] | None
    location_district: str | None
    location_city: str | None
    languages: list[SpokenLanguage]
    languages_other: str | None
    bio_bn: str | None = Field(description="About, in Bangla (<= 1,000 characters)")
    bio_en: str | None = Field(description="About, in English (<= 1,000 characters)")
    practice_areas: list[PracticeArea]
    practice_areas_other: str | None
    court_practice: list[CourtPractice]
    court_practice_other: str | None
    courts: list[str] = Field(description="Other courts, free text (older field)")
    education: list[EducationEntry]
    experience: list[ExperienceEntry]
    memberships: list[MembershipEntry]
    expertise: list[ExpertiseEntry]
    notable_cases: list[NotableCaseEntry]
    specializations_summary: str | None
    achievements: list[AchievementEntry]
    availability: Availability
    office_address: str | None = Field(description="Chamber address lines")
    chamber_district: str | None
    chamber_map_url: str | None
    chamber_phone: str | None
    public_phone: str | None = Field(description="Public contact phone, +8801XXXXXXXXX")
    public_email: str | None = Field(description="Public contact email, separate from the login email")
    client_visible_fields: list[VisibleField] = Field(
        description="Sections shown to the lawyer's clients (the name is always shown)")
    photo_id: UUID | None = Field(description="Current photo version; null when there is no photo")
    completeness: Completeness


class LawyerProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+()\- ]*$")
    preferred_language: Literal["en", "bn"] | None = None
    chamber_name: str | None = Field(default=None, max_length=200)
    organization_name: str | None = Field(default=None, min_length=1, max_length=200)
    designation: Designation | None = None
    designation_other: str | None = Field(default=None, max_length=100)
    bar_association: str | None = Field(default=None, max_length=200)
    bar_enrollment_no: str | None = Field(default=None, max_length=50)
    enrollment_date: date | None = None
    hcd_enrollment_date: date | None = None
    ad_enrollment_date: date | None = None
    courts: list[str] | None = Field(default=None, max_length=10,
                                     description="Other courts of practice, at most 10, 150 characters each")
    practice_areas: list[PracticeArea] | None = Field(default=None, max_length=8)
    practice_areas_other: str | None = Field(default=None, max_length=200)
    court_practice: list[CourtPractice] | None = Field(default=None, max_length=6)
    court_practice_other: str | None = Field(default=None, max_length=200)
    years_experience: int | None = Field(default=None, ge=0, le=80)
    location_district: str | None = Field(default=None, max_length=100)
    location_city: str | None = Field(default=None, max_length=100)
    office_address: str | None = Field(default=None, max_length=300)
    chamber_district: str | None = Field(default=None, max_length=100)
    chamber_map_url: str | None = Field(default=None, max_length=500, pattern=r"^https?://\S+$")
    chamber_phone: str | None = Field(default=None, description="Bangladesh number; stored as +880...")
    languages: list[SpokenLanguage] | None = Field(default=None, max_length=3)
    languages_other: str | None = Field(default=None, max_length=100)
    bio_bn: str | None = Field(default=None, max_length=1000)
    bio_en: str | None = Field(default=None, max_length=1000)
    specializations_summary: str | None = Field(default=None, max_length=1000)
    education: list[EducationEntry] | None = Field(default=None, max_length=10)
    experience: list[ExperienceEntry] | None = Field(default=None, max_length=20)
    memberships: list[MembershipEntry] | None = Field(default=None, max_length=15)
    expertise: list[ExpertiseEntry] | None = Field(default=None, max_length=15)
    notable_cases: list[NotableCaseEntry] | None = Field(default=None, max_length=20)
    achievements: list[AchievementEntry] | None = Field(default=None, max_length=30)
    availability: Availability | None = None
    public_phone: str | None = Field(default=None, description="Bangladesh mobile; stored as +8801XXXXXXXXX")
    public_email: EmailStr | None = Field(default=None, max_length=254)
    client_visible_fields: list[VisibleField] | None = Field(default=None, max_length=23)

    @field_validator("*", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> object:
        if isinstance(value, dict) or (isinstance(value, list) and any(isinstance(v, dict) for v in value)):
            return value  # nested entries normalize themselves
        value = nfc_value(value)
        return None if value == "" else value

    @field_validator("courts")
    @classmethod
    def check_courts(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        courts = [court for court in value if court]
        if any(len(court) > 150 for court in courts):
            raise ValueError("Each court may be at most 150 characters.")
        return list(dict.fromkeys(courts))

    @field_validator("practice_areas", "languages", "client_visible_fields", "court_practice")
    @classmethod
    def unique(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else list(dict.fromkeys(value))

    @field_validator("public_phone")
    @classmethod
    def check_phone(cls, value: str | None) -> str | None:
        return None if value is None else normalize_bd_phone(value)

    @field_validator("chamber_phone")
    @classmethod
    def check_chamber_phone(cls, value: str | None) -> str | None:
        return None if value is None else normalize_bd_number(value)

    @field_validator("enrollment_date", "hcd_enrollment_date", "ad_enrollment_date")
    @classmethod
    def check_dates(cls, value: date | None) -> date | None:
        if value is not None and not (date(MIN_YEAR, 1, 1) <= value <= datetime.now(DHAKA).date()):
            raise ValueError("Enrollment dates must be real past dates.")
        return value

    @model_validator(mode="after")
    def validate_patch(self) -> "LawyerProfilePatch":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        for field in ("full_name", "preferred_language", "organization_name", "client_visible_fields"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        if self.designation == "other" and "designation" in self.model_fields_set and not self.designation_other:
            raise ValueError("Name the designation when it is 'other'.")
        return self


class LawyerContact(BaseModel):
    """A client's view of their lead lawyer: only the fields the lawyer allows; the rest are null."""

    full_name: str
    photo_id: UUID | None = Field(
        description="Set when the photo is shown and exists; fetch it from .../lawyer/photo (version for caching)")
    firm: str | None
    phone: str | None
    email: str | None
    bar_enrollment_no: str | None
    courts: list[str] | None
    practice_areas: list[PracticeArea] | None
    years_experience: int | None
    office_address: str | None
    languages: list[SpokenLanguage] | None
    bio: str | None
