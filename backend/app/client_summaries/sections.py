"""Structured client-summary sections: the model, headings, dates, client-action filter, junk-order check.

A summary is a set of sections in ONE language. Dates are never written by the model: the hearing dates come
from the case record (ISO) and are formatted here ("২২ ডিসেম্বর ২০২৬" / "22 December 2026"). Empty sections are
left out everywhere (client page, lawyer preview, PDF, flat text); there is no placeholder text.
"""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.client_summaries.text import DISCLAIMER_BN, DISCLAIMER_EN, apply_glossary, to_bangla_digits
from app.pdf.render import Item, Section

SECTION_ORDER = ("case_overview", "current_status", "last_hearing", "next_hearing", "client_actions", "next_steps",
                 "law_mention", "notes")
HEADINGS = {
    "bn": {"case_overview": "মামলার বিষয়", "current_status": "বর্তমান অবস্থা", "last_hearing": "শেষ শুনানি",
           "next_hearing": "পরবর্তী শুনানি", "client_actions": "আপনাকে যা করতে হবে", "next_steps": "পরবর্তী ধাপ",
           "law_mention": "প্রযোজ্য আইন", "notes": "অন্যান্য তথ্য"},
    "en": {"case_overview": "About the case", "current_status": "Where the case stands", "last_hearing": "Last hearing",
           "next_hearing": "Next hearing", "client_actions": "What you need to do", "next_steps": "Next steps",
           "law_mention": "Law that applies", "notes": "Notes"},
}
MONTHS = {
    "bn": ("জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
           "নভেম্বর", "ডিসেম্বর"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"),
}


class HearingPart(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$",
                             description="ISO date from the case record (never from the model)")
    summary: str = Field(default="", max_length=800, description="Plain-language summary")


class SummarySections(BaseModel):
    """One summary's sections, all in the summary's language. Empty means hidden."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case_overview: str = Field(default="", max_length=1200)
    current_status: str = Field(default="", max_length=800)
    last_hearing: HearingPart = Field(default_factory=HearingPart)
    next_hearing: HearingPart = Field(default_factory=HearingPart)
    client_actions: list[str] = Field(default_factory=list, max_length=8)
    next_steps: list[str] = Field(default_factory=list, max_length=6)
    law_mention: str = Field(default="", max_length=600)
    notes: str = Field(default="", max_length=1200)


def format_date(iso: str | None, language: str) -> str:
    """'2026-12-22' -> '২২ ডিসেম্বর ২০২৬' (bn) / '22 December 2026' (en); '' when missing or invalid."""
    try:
        day = date.fromisoformat(iso or "")
    except ValueError:
        return ""
    text = f"{day.day} {MONTHS[language][day.month - 1]} {day.year}"
    return to_bangla_digits(text) if language == "bn" else text


# Things a client cannot be asked to do: research or collect laws, regulations or sections. "আইনজীবী" (lawyer)
# is allowed, so "আইন" only counts when it is not the start of that word.
_NOT_FOR_CLIENT = re.compile(
    r"আইন(?!জীবী)|ধারা|বিধি|প্রবিধান|অধ্যাদেশ|গবেষণা|রায়\s*খুঁজ|নজির|"
    r"\b(?:research|laws?|legal provisions?|regulations?|statutes?|sections?|ordinances?|case law|precedents?)\b",
    re.IGNORECASE)


def client_action_ok(item: str) -> bool:
    """A client action must be something the client can do (bring papers, attend, call the lawyer)."""
    return bool(item.strip()) and not _NOT_FOR_CLIENT.search(item)


_WORD = re.compile(r"\w+", re.UNICODE)


def is_junk_order(value: str | None) -> bool:
    """Order text too short or meaningless to restate to a client (e.g. 'lol', 'test', 'asdf asdf')."""
    words = _WORD.findall(value or "")
    letters = sum(ch.isalpha() for ch in value or "")
    if len(words) < 3 or letters < 12:
        return True
    return len(words) >= 4 and len({w.lower() for w in words}) / len(words) < 0.5


_LATIN, _BANGLA = re.compile(r"[A-Za-z]"), re.compile(r"[ঀ-৿]")


def english_only(value: str) -> bool:
    """English text with no Bangla in it: filler in a Bangla summary (a Bangla sentence that names an Act in
    English is kept)."""
    return bool(_LATIN.search(value)) and not _BANGLA.search(value)


def _clean(value: str, language: str) -> str:
    value = " ".join(value.split())
    if language != "bn" or not value:
        return value
    if english_only(value):  # English filler never appears in a Bangla summary
        return ""
    return to_bangla_digits(apply_glossary(value))


def clean_sections(raw: SummarySections, language: str) -> SummarySections:
    """Normalize the model's sections: glossary + Bangla digits (bn), drop English filler in a Bangla summary,
    drop client actions a client cannot do, drop empty list items."""
    def items(values: list[str]) -> list[str]:
        return [c for c in (_clean(v, language) for v in values) if c]
    return SummarySections(
        case_overview=_clean(raw.case_overview, language),
        current_status=_clean(raw.current_status, language),
        last_hearing=HearingPart(date=raw.last_hearing.date, summary=_clean(raw.last_hearing.summary, language)),
        next_hearing=HearingPart(date=raw.next_hearing.date, summary=_clean(raw.next_hearing.summary, language)),
        client_actions=[i for i in items(raw.client_actions) if client_action_ok(i)],
        next_steps=items(raw.next_steps),
        law_mention=_clean(raw.law_mention, language),
        notes=_clean(raw.notes, language),
    )


def visible(sections: SummarySections, language: str) -> list[tuple[str, str, list[str]]]:
    """(key, heading, lines) for each non-empty section in order. List sections give one line per item; a
    hearing gives its formatted date line, then its summary."""
    out = []
    for key in SECTION_ORDER:
        value = getattr(sections, key)
        if isinstance(value, HearingPart):
            lines = [line for line in (format_date(value.date, language), value.summary) if line]
        elif isinstance(value, list):
            lines = [v for v in value if v.strip()]
        else:
            lines = [value] if value.strip() else []
        if lines:
            out.append((key, HEADINGS[language][key], lines))
    return out


def flat_text(sections: SummarySections, language: str) -> str:
    """The summary as plain text (headings, bullet lists, disclaimer once): stored as body_bn / body_en."""
    parts = []
    for key, heading, lines in visible(sections, language):
        bullet = key in ("client_actions", "next_steps")
        parts.append(heading + "\n" + "\n".join(f"• {line}" if bullet else line for line in lines))
    parts.append(DISCLAIMER_BN if language == "bn" else DISCLAIMER_EN)
    return "\n\n".join(parts)


def summary_pdf_sections(stored: dict, language: str) -> list[Section]:
    """The visible sections of a stored summary as PDF sections (bullets for the list sections)."""
    sections = SummarySections.model_validate(stored)
    return [Section(heading=heading, items=[Item(text=f"• {line}" if key in ("client_actions", "next_steps")
                                                 else line) for line in lines])
            for key, heading, lines in visible(sections, language)]
