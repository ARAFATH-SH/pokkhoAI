"""A fake LLM chain for TESTS ONLY: answers the analysis and strategy prompts deterministically.

Production code has no mock; fixtures inject this through `app.state.llm_override` (never via env).
It reads the same delimited prompt blocks a real model sees and answers with the old deterministic
builders, so tests of the pipeline (verification, versions, provenance) do not need a network.
"""

import html
import json
import re
from uuid import UUID

from app.case_analysis.analyzer import FactInput, ProvisionInput
from tests.support.mock_analysis import mock_analysis
from tests.support.mock_strategy import flatten, mock_strategy

_FACT = re.compile(r'<confirmed_fact id="([^"]+)" category="([^"]*)" type="([^"]*)" standing="([^"]*)">(.*?)</confirmed_fact>', re.S)
_PROVISION = re.compile(r'<provision chunk_id="([^"]+)" act="([^"]*)" section="([^"]*)">\n(.*?)\n</provision>', re.S)
_FINDING = re.compile(r'<finding strength="[^"]*">(.*?)</finding>', re.S)
_SENTENCE = re.compile(r"^\[S\d+\] ", re.M)


class FakeLLM:
    provider = "fake"
    model = "fake-test-model"
    skipped: list[str] = []
    providers: list = []

    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete_json(self, system: str, user: str, schema_name: str, schema: dict) -> str:
        self.calls.append(schema_name)
        if schema_name == "AnalysisDraft":
            facts = [FactInput(UUID(i), html.unescape(t), c, ty, st) for i, c, ty, st, t in _FACT.findall(user)]
            provisions = [ProvisionInput(UUID(i), html.unescape(a), s or None,
                                         _SENTENCE.sub("", body))  # sentences, one per line
                          for i, a, s, body in _PROVISION.findall(user)]
            return mock_analysis(facts, provisions).model_dump_json()
        if schema_name == "StrategyFlatDraft":
            findings = [json.loads(html.unescape(raw)) for raw in _FINDING.findall(user)]
            return flatten(mock_strategy(findings)).model_dump_json()
        raise AssertionError(f"FakeLLM has no answer for {schema_name}")
