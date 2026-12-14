"""Token/latency/quality measurement of the AI flows (opt-in: MEASURE_TOKENS=1). SAMPLE_DATA_NOT_REAL_LAW.

The same file runs against older code (it uses only HTTP endpoints, `app.state.llm_override` and
`app.state.fact_extractor`), so "before" and "after" are measured the same way:

    MEASURE_TOKENS=1 uv run pytest tests/perf/test_measure_token_flows.py -s -q

The model is the deterministic test fake, wrapped in a meter that estimates tokens of exactly what would
be sent to a provider (system + user prompt) and of the answer, with one fixed estimator (~4 Latin or
~2 Bangla characters per token). Latency is the server time per request with the fake model (our own
overhead, not provider latency). Quality: quote/citation verification pass rates and schema validity.
"""

import html
import json
import math
import os
import re
import time

import pytest

from app.facts.extractor import LLMFactExtractor
from tests.step_c_helpers import BN_FONT, ORIGIN, lawyer_with_case, upload
from app.facts.sentences import sentence_spans
from tests.support.mock_extractor import _YEAR
from tests.test_analysis import NEGLECT, WITHDRAW, add_fact

pytestmark = pytest.mark.skipif(os.getenv("MEASURE_TOKENS") != "1", reason="measurement run only")
RESULTS = os.getenv("MEASURE_OUT", "token_measurements.json")
_PAGE = re.compile(r'<document_page document_id="([^"]+)" page_no="(\d+)">\n(.*?)\n</document_page>', re.S)


def est(value: str) -> int:
    ascii_chars = sum(1 for c in value if ord(c) < 128)
    return math.ceil(ascii_chars / 4 + (len(value) - ascii_chars) / 2)


class Meter:
    """Wraps a model; records (flow, schema, input tokens, output tokens, valid JSON) per call."""

    def __init__(self, inner):
        self.inner, self.provider, self.model = inner, inner.provider, inner.model
        self.skipped, self.providers, self.records, self.flow = [], [], [], "setup"
        self.calls, self.prompts = [], []

    def complete_json(self, system, user, schema_name, schema):
        out = self.inner.complete_json(system, user, schema_name, schema)
        try:
            json.loads(out)
            valid = True
        except ValueError:
            valid = False
        self.records.append({"flow": self.flow, "schema": schema_name, "in": est(system) + est(user),
                             "out": est(out), "valid": valid})
        return out


class ExtractionFake:
    """Answers the fact-extraction prompt from the page text it was given (like a model would)."""

    provider, model = "fake", "fake-extractor"

    def complete_json(self, system, user, schema_name, schema):
        if "<previous_answer>" in user:  # a repair: return the previous answer unchanged
            return user.split("<previous_answer>\n", 1)[1].split("\n</previous_answer>", 1)[0]
        facts = []
        for document_id, page_no, page_text in _PAGE.findall(user):
            page_text = html.unescape(page_text)
            for start, end in sentence_spans(page_text):  # every dated sentence (no per-batch cap)
                quote = page_text[start:end]
                sentence = " ".join(quote.split())
                if 10 <= len(sentence) <= 500 and _YEAR.search(sentence):
                    facts.append({"category": "date", "statement": sentence, "statement_type": "document_says",
                                  "attributes": {"date_certainty": "unknown"},
                                  "sources": [{"document_id": document_id, "page_no": int(page_no), "quote": quote}]})
        return json.dumps({"facts": facts}, ensure_ascii=False)


def twenty_page_pdf() -> bytes:
    import pymupdf

    document = pymupdf.open()
    bodies = {}
    for number in range(1, 21):
        page = document.new_page()
        page.insert_font(fontname="bn", fontfile=BN_FONT)
        page.insert_text((40, 40), "SAMPLE LAW CHAMBERS - CONFIDENTIAL - Case SAMPLE-2031", fontsize=8)
        if number in (7, 14):
            lines = []  # blank pages (scanned separators)
        elif number == 15:
            lines = bodies[3]  # a duplicate of page 3
        else:
            lines = [f"SAMPLE_DATA_NOT_REAL_LAW paragraph {number}.{i}: on {i + 1} March 2024 the tenant paid "
                     f"{(number * 1000) + i} taka to the landlord and asked for a receipt." for i in range(12)]
        bodies[number] = lines
        y = 70
        for line in lines:
            page.insert_text((40, y), line, fontsize=8)
            y += 14
        if lines:
            page.insert_text((40, y + 10), "১২ মার্চ ২০২৪ তারিখে নমুনা ভাড়াটিয়া বাড়িওয়ালাকে টাকা দেন।",
                             fontname="bn", fontsize=9)
        page.insert_text((40, 800), f"Page {number} of 20", fontsize=8)
    return document.tobytes()


def timed(client, method, url, **kwargs):
    started = time.perf_counter()
    response = getattr(client, method)(url, headers=ORIGIN, **kwargs)
    return response, round((time.perf_counter() - started) * 1000)


def summarize(meter: Meter, flow: str, latency_ms: int, quality: dict) -> dict:
    rows = [r for r in meter.records if r["flow"] == flow]
    return {"flow": flow, "calls": len(rows), "input_tokens": sum(r["in"] for r in rows),
            "output_tokens": sum(r["out"] for r in rows), "latency_ms": latency_ms,
            "schema_valid": all(r["valid"] for r in rows) if rows else None, **quality}


def citation_rate(findings: list[dict]) -> float | None:
    return round(sum(f["section_citation"]["verified"] for f in findings) / len(findings), 3) if findings else None


def test_measure_flows(api_client):
    meter = Meter(api_client.app.state.llm_override)
    api_client.app.state.llm_override = meter
    extraction_meter = Meter(ExtractionFake())
    api_client.app.state.fact_extractor = LLMFactExtractor(extraction_meter)
    _, case_id = lawyer_with_case(api_client, "measure")
    base = f"/api/v1/lawyer/cases/{case_id}"
    results = []

    document = upload(api_client, case_id, twenty_page_pdf())
    assert document.status_code == 201, document.text
    extraction_meter.flow = "extraction_20_pages"
    response, ms = timed(api_client, "post", f"{base}/facts/extractions", json={})
    assert response.status_code == 201, response.text
    facts = response.json()["facts"]
    results.append(summarize(extraction_meter, "extraction_20_pages", ms, {
        "facts": len(facts), "distinct_facts": len({" ".join(f["statement"].split()) for f in facts}),
        "quote_pass_rate": round(sum(f["source_check"] == "passed" for f in facts) / len(facts), 3) if facts else None}))

    with open(RESULTS + ".facts", "w") as handle:  # for a before/after diff of what was extracted
        handle.write("\n".join(sorted(" ".join(f["statement"].split()) + f" @p{f['sources'][0]['page_no']}"
                                       for f in facts)))
    for fact in [f for f in facts if f["source_check"] == "passed"][:6]:
        api_client.post(f"{base}/facts/{fact['id']}/confirm", headers=ORIGIN, json={})
    add_fact(api_client, case_id, NEGLECT)
    add_fact(api_client, case_id, WITHDRAW)

    meter.flow = "analysis"
    response, ms = timed(api_client, "post", f"{base}/analysis", json={})
    assert response.status_code == 201, response.text
    analysis = response.json()
    results.append(summarize(meter, "analysis", ms, {"findings": len(analysis["findings"]),
                                                      "citation_pass_rate": citation_rate(analysis["findings"])}))

    meter.flow = "analysis_rerun_no_change"
    response, ms = timed(api_client, "post", f"{base}/analysis", json={})
    results.append(summarize(meter, "analysis_rerun_no_change", ms, {"new_version": response.json()["version"]
                                                                      != analysis["version"]}))

    meter.flow = "strategy"
    response, ms = timed(api_client, "post", f"{base}/strategy", json={})
    assert response.status_code == 201, response.text
    nodes = [n for n in response.json()["root"]["children"]]
    results.append(summarize(meter, "strategy", ms, {
        "moves": len(nodes), "moves_verified_rate": round(sum(n["verified"] for n in nodes) / len(nodes), 3)
        if nodes else None}))

    for label in ("hearing_update_1", "hearing_update_2"):
        hearing = api_client.post(f"{base}/hearings", headers=ORIGIN, json={
            "scheduled_at": "2031-01-10T10:00:00Z", "purpose": "SAMPLE hearing", "date_confirmed": True}).json()
        meter.flow = label
        response, ms = timed(api_client, "post", f"{base}/hearings/{hearing['id']}/updates", json={
            "order_text": "SAMPLE_DATA_NOT_REAL_LAW order: the court directed the officer to file a written reply "
                          "and fixed the next hearing on 15 March 2031.",
            "next_hearing_date": "2031-03-15T10:00:00Z", "next_hearing_confirmed": True})
        assert response.status_code == 201, response.text
        latest = api_client.get(f"{base}/analysis").json()
        results.append(summarize(meter, label, ms, {"mode": latest.get("mode", "full"),
                                                    "citation_pass_rate": citation_rate(latest["findings"])}))

    meter.flow = "client_summary_bn"
    response, ms = timed(api_client, "post", f"{base}/client-summaries")
    if response.status_code == 404:
        results.append({"flow": "client_summary_bn", "calls": 0, "input_tokens": 0, "output_tokens": 0,
                        "latency_ms": ms, "note": "not in this version (template text, no LLM)"})
    else:
        assert response.status_code == 201, response.text
        summary = response.json()
        results.append(summarize(meter, "client_summary_bn", ms, {"number_check_ok": summary["number_check"]["ok"]}))
        meter.flow = "client_summary_en_on_demand"
        response, ms = timed(api_client, "post", f"{base}/client-summaries/{summary['id']}/english")
        results.append(summarize(meter, "client_summary_en_on_demand", ms,
                                 {"number_check_ok": response.json()["number_check"]["en"]["ok"]}))
        meter.flow = "client_summary_repeat_cached"
        response, ms = timed(api_client, "post", f"{base}/client-summaries")
        results.append(summarize(meter, "client_summary_repeat_cached", ms, {}))

    with open(RESULTS, "w") as handle:
        json.dump(results, handle, indent=1)
    print(json.dumps(results, indent=1))
