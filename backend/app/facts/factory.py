"""Builds the fact extractor for a request or a background job (same rules for both)."""

from app.ai.llm import resolve_llm
from app.ai.usage import with_output_cap
from app.facts.extractor import FactExtractor, LLMFactExtractor


def build_extractor(app) -> FactExtractor:
    """Raises LLMNotConfigured when no provider of the chain can run.

    `app.state.fact_extractor` overrides everything (tests).
    """
    override = getattr(app.state, "fact_extractor", None)
    if override is not None:
        return override
    return LLMFactExtractor(with_output_cap(resolve_llm(app), "fact_extraction"))
