"""Is a reassessment item an action the lawyer or team does, or a legal element that belongs in the analysis?

Deterministic (no LLM). English: the item starts with an action verb ("File the reply", "Bring the
witness"). Bangla is verb-final: the item ends with an imperative ("নোটিশ জারি করুন"). Conditions and
legal elements ("The petitioner must be aggrieved", "Notice was served", "Date the notice was served")
are not tasks; they stay in the reassessment as analysis notes.
"""

import re
import unicodedata

ACTION_VERBS = frozenset("""
file bring prepare request serve obtain collect submit draft confirm enter attach apply seek verify check
review gather arrange call contact meet interview send ask get secure schedule record produce lodge issue
notify inform follow update upload translate certify examine cross-examine summon appear argue challenge
object respond reply engage retain pay deposit compile identify locate trace photograph inspect visit
advise discuss tell remind ensure list find take make give move apply obtain annex amend withdraw settle
negotiate brief instruct consult write print copy scan sign notarise notarize register book fix chase keep
plan organise organize assemble mark highlight read research
""".split())

# Words that make even a verb-first line a statement about the law, not a step ("Establish that ...").
_NOT_STEPS = frozenset({"prove", "establish", "show", "demonstrate", "satisfy", "must", "shall"})

_BN_IMPERATIVE = re.compile(r"(করুন|দিন|নিন|চান|আনুন|পাঠান|জানান|রাখুন|দেখুন|যান|তুলুন|বলুন|খুঁজুন|"
                            r"জমা দিন|সংগ্রহ করুন|প্রস্তুত করুন|ুন)$")
_TRAILING = " \t\r\n.।!:;,-–—\"'()"


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join((text or "").split())).strip(_TRAILING)


def is_action_task(text: str) -> bool:
    value = _clean(text)
    if not value:
        return False
    if re.search("[ঀ-৿]", value):  # Bangla: imperative at the end
        return bool(_BN_IMPERATIVE.search(value))
    words = re.findall(r"[A-Za-z][A-Za-z-]*", value.lower())
    return bool(words) and words[0] in ACTION_VERBS and words[0] not in _NOT_STEPS


def split_actions(items: list[str]) -> tuple[list[str], list[str]]:
    """(tasks, analysis notes), order kept, duplicates removed."""
    tasks, notes = [], []
    for item in dict.fromkeys(i.strip() for i in items if i and i.strip()):
        (tasks if is_action_task(item) else notes).append(item)
    return tasks, notes


def title_and_description(text: str, limit: int = 140) -> tuple[str, str | None]:
    """A long item becomes a short title (its first sentence) and the rest as description."""
    value = " ".join(text.split())
    if len(value) <= limit:
        return value, None
    cut = re.search(r"[.।;](\s|$)", value[:limit])
    head = value[: cut.end()].strip() if cut else value[:limit].rsplit(" ", 1)[0] + "…"
    rest = value[len(head.rstrip("…")):].strip()
    return head, rest or None


def _norm(text: str | None) -> str:
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFC", text or "").casefold()).strip()


def useful_description(title: str, description: str | None) -> str | None:
    """The description only when it adds something beyond the title."""
    d, t = _norm(description), _norm(title)
    if not d or d == t or d in t:
        return None
    return description.strip()
