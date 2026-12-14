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
from tests.support.mock_analysis import _content_words, mock_analysis
from tests.support.mock_strategy import flatten, mock_strategy

_FACTS = re.compile(r"<confirmed_facts>\n(.*?)\n</confirmed_facts>", re.S)
_PROVISION = re.compile(r'<provision chunk_id="([^"]+)" act="([^"]*)" section="([^"]*)">\n(.*?)\n</provision>', re.S)
_FINDINGS = re.compile(r"<findings>\n(.*?)\n</findings>", re.S)
_BLOCK = r"<{0}>\n(.*?)\n</{0}>"
_SENTENCE = re.compile(r"^\[S\d+\] ", re.M)


class FakeLLM:
    provider = "fake"
    model = "fake-test-model"
    skipped: list[str] = []
    providers: list = []

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.prompts: list[tuple[str, str, str]] = []  # (schema, system, user): tests inspect what was sent

    def complete_json(self, system: str, user: str, schema_name: str, schema: dict) -> str:
        self.calls.append(schema_name)
        self.prompts.append((schema_name, system, user))
        if schema_name == "AnalysisDraft":
            facts = [FactInput(UUID(f["id"]), html.unescape(f["s"]), "other", "document_says", f.get("st", "undisputed"))
                     for f in json.loads(_FACTS.search(user).group(1))]
            provisions = [ProvisionInput(UUID(i), html.unescape(a), s or None,
                                         _SENTENCE.sub("", body))  # sentences, one per line
                          for i, a, s, body in _PROVISION.findall(user)]
            return mock_analysis(facts, provisions).model_dump_json()
        if schema_name == "StrategyFlatDraft":
            compact = json.loads(_FINDINGS.search(user).group(1).replace("<\\/", "</"))
            findings = [{"offence_or_claim": f["claim"], "strength": f["strength"],
                         "section_citation": {"chunk_id": f["chunk_id"], "quote": f["quote"], "verified": True},
                         "elements": [{"element": e["element"], "element_quote": e["quote"], "status": e["status"]}
                                      for e in f["elements"]]} for f in compact]
            return flatten(mock_strategy(findings)).model_dump_json()
        if schema_name == "AnalysisDelta":
            return fake_delta(user)
        if schema_name == "ClientSummaryDraft":
            return fake_client_summary(system, user)
        raise AssertionError(f"FakeLLM has no answer for {schema_name}")


def _block(name: str, user: str):
    return json.loads(re.search(_BLOCK.format(name), user, re.S).group(1).replace("<\\/", "</"))


def fake_delta(user: str) -> str:
    """Marks a missing element met when a new fact shares at least two content words with it."""
    findings, added = _block("previous_findings", user), _block("new_facts", user)
    updates = []
    for finding in findings:
        changes = []
        for element in finding["elements"]:
            if element["status"] == "met":
                continue
            words = _content_words(element["element"])
            match = next((f for f in added if len(words & _content_words(f["s"])) >= 2), None)
            if match:
                changes.append({"e": element["e"], "status": "met", "matched_fact_id": match["id"]})
        if changes:
            updates.append({"f": finding["f"], "strength": "moderate", "elements": changes,
                            "reasons": ["A fact added at the hearing covers an open element (fake)."]})
    return json.dumps({"updates": updates, "missing_information": []})


def fake_client_summary(system: str, user: str) -> str:
    """Restates the structured input only (every number comes from it), in the prompt's language."""
    data = json.loads(re.search(r"<case_input>\n(.*?)\n</case_input>", user, re.S).group(1))
    hearing = data.get("hearing") or {}
    bangla = "বাংলা" in system or "আপনি" in system
    about = ", ".join(f["provision"] for f in data.get("findings", [])) or data["case"]["title"]
    order, next_date = hearing.get("order_summary"), hearing.get("next_date")
    if bangla:
        return json.dumps({
            "title": f"আপনার মামলার হালনাগাদ: {data['case']['title']}",
            "case_overview": f"এই মামলাটি {about} বিষয়ে।",
            "current_status": "মামলাটি চলমান।",
            "last_hearing": "আদালত পরবর্তী hearing এর জন্য সময় দিয়েছে।" if order else "",
            "next_hearing": "পরবর্তী শুনানিতে সাক্ষ্য নেওয়া হতে পারে।" if next_date else "",
            "client_actions": [f"{m} সম্পর্কিত কাগজ নিয়ে আসুন।" for m in data.get("needed", [])][:3]
            + ["শুনানির দিন আদালতে উপস্থিত থাকুন।"],
            "next_steps": ["আপনার আইনজীবী পরবর্তী শুনানির প্রস্তুতি নেবেন।"],
            "law_mention": "", "notes": "",
        }, ensure_ascii=False)
    return json.dumps({
        "title": f"Update on your case: {data['case']['title']}",
        "case_overview": f"This case is about {about}.",
        "current_status": "The case is ongoing.",
        "last_hearing": "The court gave time until the next hearing." if order else "",
        "next_hearing": "Evidence may be taken at the next hearing." if next_date else "",
        "client_actions": [f"Bring papers about: {m}." for m in data.get("needed", [])][:3]
        + ["Attend court on the hearing day."],
        "next_steps": ["Your lawyer will prepare for the next hearing."],
        "law_mention": about if data.get("findings") else "", "notes": "",
    })