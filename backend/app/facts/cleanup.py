"""Duplicate-draft cleanup for existing data (pure planning; the script applies it).

Per case: confirmed facts are always kept. Otherwise the earliest fact is kept and later
drafts that duplicate a kept fact (same normalized statement on the same page, or similarity
>= 0.9 within a category) are marked for rejection. Nothing is deleted.
"""

from app.facts.dedupe import DuplicateIndex

REJECT_REASON = "duplicate"


def plan_duplicate_rejections(facts: list[dict]) -> list[dict]:
    """facts: current, non-rejected facts with category, statement, sources, review_status, created_at, id."""
    ordered = sorted(
        facts,
        key=lambda f: (f["review_status"] != "lawyer_reviewed", f["created_at"], str(f["id"])),
    )
    kept = DuplicateIndex()
    rejections: list[dict] = []
    for fact in ordered:
        duplicate = kept.is_duplicate(fact["category"], fact["statement"], fact["sources"])
        if duplicate and fact["review_status"] == "draft":
            rejections.append({"id": fact["id"], "reason": REJECT_REASON})
            continue
        kept.add(fact["category"], fact["statement"], fact["sources"])
    return rejections
