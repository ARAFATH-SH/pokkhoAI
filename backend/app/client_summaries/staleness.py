"""Is a client summary still built from the current case? (Reuses the analysis/strategy provenance check.)

A summary is outdated when, since the analysis it was built from, the confirmed facts, the case's documents or the
hearings changed (the analysis' own outdated reasons), or when a newer analysis or strategy version exists.
"""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.case_analysis import service as analysis_service
from app.case_analysis.provenance import current_state, hearing_labels


class CaseNow:
    """The case's current state, read once per request and shared by every version checked."""

    def __init__(self, session: AsyncSession, case_id: UUID):
        self.session, self.case_id = session, case_id
        self._loaded = False

    async def load(self) -> "CaseNow":
        if not self._loaded:
            self.state = await current_state(self.session, self.case_id)
            self.labels = await hearing_labels(self.session, self.case_id)
            latest = await analysis_service.get_analysis(self.session, self.case_id)
            self.latest_analysis_id = latest["id"] if latest else None
            self.latest_tree_id = await self.session.scalar(text(
                "SELECT id FROM public.strategy_trees WHERE case_id = :c ORDER BY version DESC LIMIT 1"),
                {"c": self.case_id})
            self._loaded = True
        return self


async def outdated_reasons(session: AsyncSession, row: dict, now: CaseNow | None = None) -> list[str]:
    now = await (now or CaseNow(session, row["case_id"])).load()
    analysis = await analysis_service.get_analysis_by_id(session, row["case_id"], row["analysis_id"])
    reasons = []
    if analysis is not None:
        provenance = await analysis_service.provenance_for(session, row["case_id"], analysis, now.state, now.labels)
        reasons += provenance["outdated_reasons"]
    if now.latest_analysis_id is not None and now.latest_analysis_id != row["analysis_id"]:
        reasons.append("analysis_newer")
    if now.latest_tree_id is not None and now.latest_tree_id != row["strategy_tree_id"]:
        reasons.append("strategy_newer")
    return reasons
