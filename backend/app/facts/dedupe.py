"""Statement normalization and duplicate detection for extracted facts.

Two facts are duplicates when their normalized statements are equal and they cite the same
source page, or when the normalized statements are near-identical (similarity >= 0.9).
Normalization: NFC, case folding, Bangla digits to ASCII, dates to ISO, punctuation and
whitespace collapsed. Pure functions: no database, no logging of statement text.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from difflib import SequenceMatcher

NEAR_DUPLICATE_RATIO = 0.9

_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january", "জানুয়ারি", "জানুয়ারী"),
            ("feb", "february", "ফেব্রুয়ারি", "ফেব্রুয়ারী"),
            ("mar", "march", "মার্চ"),
            ("apr", "april", "এপ্রিল"),
            ("may", "মে"),
            ("jun", "june", "জুন"),
            ("jul", "july", "জুলাই"),
            ("aug", "august", "আগস্ট"),
            ("sep", "sept", "september", "সেপ্টেম্বর"),
            ("oct", "october", "অক্টোবর"),
            ("nov", "november", "নভেম্বর"),
            ("dec", "december", "ডিসেম্বর"),
        ),
        start=1,
    )
    for name in names
}
_MONTH_NAMES = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b")
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_NAMES})\.?,?\s+(\d{{4}})\b")
_MONTH_DAY_YEAR = re.compile(rf"\b({_MONTH_NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b")
_PUNCTUATION = re.compile(r"[^\w\s-]", re.UNICODE)
_WHITESPACE = re.compile(r"\s+")
_NUMBERS = re.compile(r"\d+")


def _iso(year: str, month: int, day: str) -> str:
    return f"{int(year):04d}-{month:02d}-{int(day):02d}"


def normalize_statement(statement: str) -> str:
    text = unicodedata.normalize("NFC", statement).casefold().translate(_BANGLA_DIGITS)
    text = _NUMERIC_DATE.sub(lambda m: _iso(m[3], int(m[2]), m[1]), text)  # day/month/year
    text = _DAY_MONTH_YEAR.sub(lambda m: _iso(m[3], _MONTHS[m[2]], m[1]), text)
    text = _MONTH_DAY_YEAR.sub(lambda m: _iso(m[3], _MONTHS[m[1]], m[2]), text)
    text = _PUNCTUATION.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()


def page_key(sources: Iterable[dict]) -> str:
    """The first cited document page, or 'none' for a fact without one."""
    for source in sources:
        if source.get("document_id") and source.get("page_no"):
            return f"{source['document_id']}:{source['page_no']}"
    return "none"


def statement_hash(statement: str, sources: Iterable[dict]) -> bytes:
    return hashlib.sha256(f"{normalize_statement(statement)}|{page_key(sources)}".encode()).digest()


def is_near_duplicate(normalized_a: str, normalized_b: str) -> bool:
    if not normalized_a or not normalized_b:
        return False
    # Facts that differ only in a number or date are different facts, however similar the text.
    if _NUMBERS.findall(normalized_a) != _NUMBERS.findall(normalized_b):
        return False
    matcher = SequenceMatcher(None, normalized_a, normalized_b, autojunk=False)
    return (
        matcher.real_quick_ratio() >= NEAR_DUPLICATE_RATIO
        and matcher.quick_ratio() >= NEAR_DUPLICATE_RATIO
        and matcher.ratio() >= NEAR_DUPLICATE_RATIO
    )


class DuplicateIndex:
    """Facts already kept (existing plus accepted in this run), checked in memory."""

    def __init__(self) -> None:
        self._hashes: set[bytes] = set()
        self._by_category: dict[str, list[str]] = {}

    def add(self, category: str, statement: str, sources: Iterable[dict]) -> None:
        self._hashes.add(statement_hash(statement, sources))
        self._by_category.setdefault(category, []).append(normalize_statement(statement))

    def is_duplicate(self, category: str, statement: str, sources: Iterable[dict]) -> bool:
        if statement_hash(statement, sources) in self._hashes:
            return True
        normalized = normalize_statement(statement)
        return any(is_near_duplicate(normalized, other) for other in self._by_category.get(category, ()))
