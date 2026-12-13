"""Builds the fact extractor for a request or a background job (same rules for both)."""

from app.ai.llm import mock_allowed, resolve_chain
from app.facts.extractor import FallbackFactExtractor, FactExtractor, LLMFactExtractor, MockFactExtractor


def build_extractor(app) -> FactExtractor:
    """Raises LLMNotConfigured when the configured provider chain cannot be built.

    `app.state.fact_extractor` overrides everything (tests).
    """
    settings = app.state.settings
    llm = resolve_chain(settings, getattr(app.state, "llm_transport", None))
    if llm is None:
        default: FactExtractor = MockFactExtractor()
    elif mock_allowed(settings):
        default = FallbackFactExtractor(LLMFactExtractor(llm), MockFactExtractor())
    else:
        default = LLMFactExtractor(llm)
    return getattr(app.state, "fact_extractor", None) or default
