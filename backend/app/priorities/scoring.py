"""Deterministic, explainable priority score for one case (no LLM).

Every point comes from one named reason; the UI shows the reasons as chips. Weights live in
Settings.priority_weights. Ties are broken by the next hearing, then the nearest deadline, then the
reference number, so the order never depends on the database's row order.
"""

from dataclasses import dataclass
from datetime import date

from app.config import PriorityWeights

# Reason code -> (next action code, matter page tab). Hearing reasons carry no action of their own.
_ACTIONS: dict[str, tuple[str, str]] = {
    "deadline_overdue": ("review_deadlines", "hearings"),
    "deadline_soon": ("review_deadlines", "hearings"),
    "documents_failed": ("retry_documents", "documents"),
    "facts_to_confirm": ("confirm_facts", "facts"),
    "analysis_missing": ("run_analysis", "analysis"),
    "analysis_outdated": ("run_analysis", "analysis"),
    "strategy_missing": ("run_strategy", "analysis"),
    "strategy_outdated": ("run_strategy", "analysis"),
    "open_tasks": ("review_tasks", "hearings"),
    "client_not_updated": ("update_client", "summary"),
    "documents_processing": ("check_documents", "documents"),
    "inactive": ("set_hearing_date", "hearings"),
}


@dataclass(frozen=True)
class CaseSignals:
    reference_no: str
    days_to_hearing: int | None  # Dhaka days until the next confirmed hearing (0 = today)
    days_to_deadline: int | None  # nearest open confirmed deadline / dated task; negative = overdue
    overdue_deadlines: int
    facts_to_confirm: int
    documents_processing: int
    documents_failed: int
    has_analysis: bool
    analysis_outdated: bool
    has_strategy: bool
    strategy_outdated: bool
    open_tasks: int
    client_not_updated: bool
    days_inactive: int


@dataclass(frozen=True)
class Reason:
    code: str
    points: int
    count: int | None = None
    days: int | None = None


@dataclass(frozen=True)
class Priority:
    score: int
    reasons: tuple[Reason, ...]
    next_action: str
    next_action_tab: str
    urgent: bool


def _hearing_reason(days: int | None, w: PriorityWeights) -> Reason | None:
    if days is None or days < 0:
        return None
    for limit, points in ((1, w.hearing_within_1_day), (3, w.hearing_within_3_days),
                          (7, w.hearing_within_7_days), (14, w.hearing_within_14_days)):
        if days <= limit:
            return Reason("hearing_soon", points, days=days)
    return None


def _deadline_reasons(s: CaseSignals, w: PriorityWeights) -> list[Reason]:
    if s.overdue_deadlines:
        return [Reason("deadline_overdue", w.deadline_overdue, count=s.overdue_deadlines)]
    if s.days_to_deadline is None:
        return []
    if s.days_to_deadline <= 3:
        return [Reason("deadline_soon", w.deadline_within_3_days, days=s.days_to_deadline)]
    if s.days_to_deadline <= 7:
        return [Reason("deadline_soon", w.deadline_within_7_days, days=s.days_to_deadline)]
    return []


def _preparation_reasons(s: CaseSignals, w: PriorityWeights) -> list[Reason]:
    reasons: list[Reason] = []
    if s.facts_to_confirm:
        reasons.append(Reason("facts_to_confirm", w.facts_to_confirm, count=s.facts_to_confirm))
    if s.documents_failed:
        reasons.append(Reason("documents_failed", w.documents_failed, count=s.documents_failed))
    if s.documents_processing:
        reasons.append(Reason("documents_processing", w.documents_processing, count=s.documents_processing))
    if not s.has_analysis:
        reasons.append(Reason("analysis_missing", w.analysis_missing))
    elif s.analysis_outdated:
        reasons.append(Reason("analysis_outdated", w.analysis_outdated))
    if not s.has_strategy:
        reasons.append(Reason("strategy_missing", w.strategy_missing))
    elif s.strategy_outdated:
        reasons.append(Reason("strategy_outdated", w.strategy_outdated))
    if s.open_tasks:
        reasons.append(Reason("open_tasks", w.open_tasks, count=s.open_tasks))
    return reasons


def score_case(s: CaseSignals, w: PriorityWeights) -> Priority:
    hearing = _hearing_reason(s.days_to_hearing, w)
    reasons = [r for r in (hearing,) if r] + _deadline_reasons(s, w) + _preparation_reasons(s, w)
    if s.client_not_updated:
        reasons.append(Reason("client_not_updated", w.client_not_updated))
    if s.days_to_hearing is None and s.days_inactive > w.inactive_after_days:
        reasons.append(Reason("inactive", w.inactive, days=s.days_inactive))
    ordered = tuple(sorted(reasons, key=lambda r: -r.points))  # stable: equal points keep factor order
    actionable = [r for r in ordered if r.code in _ACTIONS]
    action, tab = _ACTIONS[actionable[0].code] if actionable else (
        ("prepare_hearing", "hearings") if hearing else ("open_matter", "hearings"))
    score = sum(r.points for r in ordered)
    return Priority(score, ordered, action, tab, score >= w.urgent_threshold)


def sort_key(s: CaseSignals, p: Priority) -> tuple:
    far = 10 ** 6
    return (-p.score, s.days_to_hearing if s.days_to_hearing is not None else far,
            s.days_to_deadline if s.days_to_deadline is not None else far, s.reference_no)


def days_between(today: date, day: date | None) -> int | None:
    return None if day is None else (day - today).days
