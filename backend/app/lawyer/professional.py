"""Professional profile sections: repeatable entries, availability, conduct wording check, completeness.

Repeatable sections are stored as JSON arrays on public.lawyer_profiles and validated here (the database only
checks the array type and length). There is deliberately no win rate, success percentage or "guaranteed result"
field anywhere, and free text that claims one is refused with the phrases found (professional conduct; AGENTS.md
rule 4).
"""

import re
import unicodedata
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

DHAKA = ZoneInfo("Asia/Dhaka")
MIN_YEAR = 1940


def this_year() -> int:
    return datetime.now(DHAKA).year


def _nfc(value: object) -> object:
    if isinstance(value, str):
        value = unicodedata.normalize("NFC", value).strip()
        return value or None
    return value


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def normalize(cls, value: object) -> object:
        return _nfc(value)


def _year(value: int) -> int:
    if not MIN_YEAR <= value <= this_year() + 1:
        raise ValueError(f"Year must be between {MIN_YEAR} and {this_year() + 1}.")
    return value


Year = Annotated[int, AfterValidator(_year)]


class EducationEntry(Entry):
    degree: Literal["llb", "llm", "other"]
    degree_other: str | None = Field(default=None, max_length=100, description="The degree when 'other'")
    university: str = Field(min_length=1, max_length=200)
    year: Year | None = Field(default=None, description="Year completed")


    @model_validator(mode="after")
    def other_named(self) -> "EducationEntry":
        if self.degree == "other" and not self.degree_other:
            raise ValueError("Name the degree when it is 'other'.")
        return self


class ExperienceEntry(Entry):
    organization: str = Field(min_length=1, max_length=200, description="Chamber, firm or organization")
    role: str = Field(min_length=1, max_length=150)
    from_year: Year
    to_year: Year | None = Field(default=None, description="Null while it is the current position")


    @model_validator(mode="after")
    def ordered(self) -> "ExperienceEntry":
        if self.to_year is not None and self.to_year < self.from_year:
            raise ValueError("to_year cannot be before from_year.")
        return self


class MembershipEntry(Entry):
    name: str = Field(min_length=1, max_length=200, description="Association name")
    member_since: Year | None = None



class ExpertiseEntry(Entry):
    tag: str = Field(min_length=1, max_length=60, description="Short tag, e.g. 'Cheque dishonour'")
    description: str | None = Field(default=None, max_length=300, description="One sentence")


class NotableCaseEntry(Entry):
    kind: Literal["reported", "anonymized"] = Field(
        description="reported: title/citation of a public or reported case; anonymized: a description with no "
                    "client names or identifying details")
    title: str = Field(min_length=1, max_length=300)
    court: str | None = Field(default=None, max_length=150)
    year: Year | None = None
    role: str | None = Field(default=None, max_length=100, description="The lawyer's role in the case")



class AchievementEntry(Entry):
    type: Literal["award", "publication", "research", "contribution"]
    title: str = Field(min_length=1, max_length=300)
    venue: str | None = Field(default=None, max_length=200, description="Awarding body, journal or event")
    year: Year | None = None
    link: str | None = Field(default=None, max_length=500, pattern=r"^https?://\S+$")



Day = Literal["sat", "sun", "mon", "tue", "wed", "thu", "fri"]
_TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class Slot(Entry):
    day: Day
    start: str = Field(pattern=_TIME, description="HH:MM, Asia/Dhaka")
    end: str = Field(pattern=_TIME, description="HH:MM, Asia/Dhaka")

    @model_validator(mode="after")
    def ordered(self) -> "Slot":
        if self.end <= self.start:
            raise ValueError("A time slot must end after it starts.")
        return self


class Unavailable(Entry):
    start: date = Field(alias="from")
    end: date = Field(alias="to")
    note: str | None = Field(default=None, max_length=200)
    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)

    @model_validator(mode="after")
    def ordered(self) -> "Unavailable":
        if self.end < self.start:
            raise ValueError("An unavailable period cannot end before it starts.")
        return self


class Availability(Entry):
    timezone: Literal["Asia/Dhaka"] = "Asia/Dhaka"
    slots: list[Slot] = Field(default_factory=list, max_length=28)
    notes: str | None = Field(default=None, max_length=300, description="e.g. 'By appointment'")
    unavailable: list[Unavailable] = Field(default_factory=list, max_length=20,
                                           description="On leave / unavailable dates")


LIST_SECTIONS: dict[str, tuple[type[Entry], int]] = {
    "education": (EducationEntry, 10),
    "experience": (ExperienceEntry, 20),
    "memberships": (MembershipEntry, 15),
    "expertise": (ExpertiseEntry, 15),
    "notable_cases": (NotableCaseEntry, 20),
    "achievements": (AchievementEntry, 30),
}

# ------------------------------------------------------------------ conduct wording check
_CONDUCT = [
    re.compile(r"[0-9০-৯]+(?:[.,][0-9০-৯]+)?\s*(?:%|٪|percent\b|per\s*cent\b|শতাংশ|পার্সেন্ট)", re.I),
    re.compile(r"%|٪"),
    re.compile(r"\b(?:guarantee[sd]?|guaranteeing|assured\s+(?:result|outcome|success|win)s?|win(?:ning)?\s*rate"
               r"|success\s*rate|never\s+lost|always\s+win\w*|sure\s+win|certain\s+(?:win|victory|success))\b",
               re.I),
    re.compile(r"গ্যারান্টি|গ্যারান্টেড|নিশ্চিত\s*(?:জয়|জয়|ফল|সাফল্য)|জয়ের\s*হার|জয়ের\s*হার|সাফল্যের\s*হার"
               r"|শতভাগ|কখনো\s*হারিনি|সবসময়\s*জিতি"),
]
# Not free text: links, phones and emails may contain '%' or digits legitimately.
_NOT_TEXT = {"link", "chamber_map_url", "public_email", "public_phone", "chamber_phone", "phone", "start", "end",
             "from", "to", "timezone"}


def conduct_findings(value: object) -> list[str]:
    """Phrases in free text that claim a success rate, a percentage or a guaranteed result (deduplicated)."""
    hits = list(dict.fromkeys(_findings(value)))
    return [h for h in hits if not (h in ("%", "٪") and any(h in other and other != h for other in hits))]


def _findings(value: object, key: str | None = None) -> list[str]:
    if key in _NOT_TEXT:
        return []
    if isinstance(value, str):
        text = unicodedata.normalize("NFC", value)
        return [m.group(0).strip() for pattern in _CONDUCT for m in pattern.finditer(text)]
    if isinstance(value, dict):
        return [hit for k, v in value.items() for hit in _findings(v, k)]
    if isinstance(value, list):
        return [hit for item in value for hit in _findings(item, key)]
    return []


# ------------------------------------------------------------------ years and completeness
def experience_years(enrollment_date: date | None, manual: int | None) -> tuple[int | None, str | None]:
    """(years, source): from the Bar Council enrollment year when given, else the lawyer's own number."""
    if enrollment_date is not None:
        return max(0, this_year() - enrollment_date.year), "enrollment"
    return (manual, "manual") if manual is not None else (None, None)


COMPLETENESS_ITEMS = ("photo", "designation", "bar_association", "bar_enrollment", "experience_years", "chamber",
                      "location", "languages", "bio", "practice_areas", "court_practice", "education",
                      "availability", "chamber_address", "bar_enrollment_verified", "identity_verified")


def completeness(profile: dict, verified_items: set[str]) -> dict:
    """For the lawyer only: how complete the profile is and what is still missing (no external use)."""
    done = {
        "photo": profile.get("photo_id") is not None,
        "designation": bool(profile.get("designation")),
        "bar_association": bool(profile.get("bar_association")),
        "bar_enrollment": bool(profile.get("bar_enrollment_no")) and profile.get("enrollment_date") is not None,
        "experience_years": profile.get("experience_years") is not None,
        "chamber": bool(profile.get("chamber_name")),
        "location": bool(profile.get("location_district")),
        "languages": bool(profile.get("languages")),
        "bio": bool(profile.get("bio_bn") or profile.get("bio_en")),
        "practice_areas": bool(profile.get("practice_areas")),
        "court_practice": bool(profile.get("court_practice")),
        "education": bool(profile.get("education")),
        "availability": bool((profile.get("availability") or {}).get("slots")),
        "chamber_address": bool(profile.get("office_address")),
        "bar_enrollment_verified": "bar_enrollment" in verified_items,
        "identity_verified": "identity" in verified_items,
    }
    filled = sum(done.values())
    return {"percent": round(100 * filled / len(done)), "missing": [k for k in COMPLETENESS_ITEMS if not done[k]]}
