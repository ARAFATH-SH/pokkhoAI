"""Token optimization: usage rows, budgets, result cache, no-change skip, compact prompts, repair, cleaning.
All case content is SAMPLE_DATA_NOT_REAL_LAW."""

from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.ai.llm import GeminiLLM, LLMChain, OpenAICompatibleLLM
from app.ai.structured import repair_prompt
from app.ai.usage import MAX_OUTPUT_TOKENS, UsageScope, estimate_tokens, usage_scope, with_output_cap
from app.case_analysis.analyzer import FactInput, compact_facts, select_provisions
from app.facts.cleaning import clean_pages
from app.facts.extractor import PageInput, batch_pages
from app.rag.search.query_rewrite import QueryRewriter, is_exact_legal_term
from tests.step_c_helpers import ORIGIN, lawyer_with_case, sql_as
from tests.test_analysis import NEGLECT, WITHDRAW, add_fact
from tests.test_hearing_reassessment import make_hearing, update


def calls(client, schema: str) -> int:
    return client.app.state.llm_override.calls.count(schema)


def analyse(client, case_id, **body):
    response = client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json=body)
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------------ usage rows and budgets
def test_every_call_is_metered_without_content(api_client, local_app_user_database_url):
    user_id, case_id = lawyer_with_case(api_client, "usage")
    add_fact(api_client, case_id, NEGLECT)
    analyse(api_client, case_id)
    rows = sql_as(local_app_user_database_url, user_id,
                  "SELECT feature, provider, model, status, input_tokens, output_tokens, estimated, latency_ms "
                  "FROM public.llm_usage WHERE case_id = :c", c=case_id)
    analysis = [r for r in rows if r[0] == "case_analysis"]
    assert analysis and analysis[0][1:4] == ("fake", "fake-test-model", "ok")
    assert analysis[0][4] > 0 and analysis[0][5] > 0 and analysis[0][6] is True  # estimated: fake reports none
    columns = sql_as(local_app_user_database_url, user_id,
                     "SELECT column_name FROM information_schema.columns WHERE table_name = 'llm_usage'")
    assert not {c[0] for c in columns} & {"prompt", "response", "text", "content", "body"}
    report = api_client.get("/api/v1/lawyer/ai-usage").json()
    assert any(r["feature"] == "case_analysis" and r["calls"] >= 1 for r in report["rows"])
    assert report["budget"]["state"] == "ok"
    assert api_client.get("/api/v1/admin/ai-usage").status_code == 403  # platform admins only


def test_token_budget_warns_at_80_percent_and_refuses_at_100(api_client, local_app_user_database_url):
    user_id, case_id = lawyer_with_case(api_client, "budget")
    add_fact(api_client, case_id, NEGLECT)
    analyse(api_client, case_id)
    used = api_client.get("/api/v1/lawyer/ai-usage").json()["budget"]["daily_used"]
    settings = api_client.app.state.settings
    try:
        api_client.app.state.settings = settings.model_copy(update={"org_daily_token_budget": int(used / 0.85)})
        assert api_client.get("/api/v1/lawyer/ai-usage").json()["budget"]["state"] == "warning"
        api_client.app.state.settings = settings.model_copy(update={"org_daily_token_budget": used})
        before = calls(api_client, "AnalysisDraft")
        add_fact(api_client, case_id, WITHDRAW)
        refused = api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={})
        assert refused.status_code == 429 and refused.json()["code"] == "AI_TOKEN_BUDGET_EXCEEDED"
        assert "টোকেন" in refused.json()["detail"] and "token budget" in refused.json()["detail"]
        assert calls(api_client, "AnalysisDraft") == before  # refused before any model call
        strategy = api_client.post(f"/api/v1/lawyer/cases/{case_id}/strategy", headers=ORIGIN, json={})
        assert strategy.status_code == 429
    finally:
        api_client.app.state.settings = settings
    versions = api_client.get(f"/api/v1/lawyer/cases/{case_id}/analysis/versions").json()
    assert len(versions) == 1  # nothing saved by the refused run


# ------------------------------------------------------------------ cache and no-change paths
def test_no_change_since_the_last_analysis_skips_the_model(api_client):
    _, case_id = lawyer_with_case(api_client, "no-change")
    add_fact(api_client, case_id, NEGLECT)
    first = analyse(api_client, case_id)
    again = analyse(api_client, case_id)
    assert again["unchanged"] is True and again["id"] == first["id"]
    assert calls(api_client, "AnalysisDraft") == 1
    add_fact(api_client, case_id, WITHDRAW)
    changed = analyse(api_client, case_id)
    assert changed["unchanged"] is False and changed["version"] == 2 and calls(api_client, "AnalysisDraft") == 2


def test_strategy_is_cached_by_analysis_version_and_its_prompt_is_compact(api_client):
    _, case_id = lawyer_with_case(api_client, "strategy-cache")
    add_fact(api_client, case_id, NEGLECT)
    analyse(api_client, case_id)
    url = f"/api/v1/lawyer/cases/{case_id}/strategy"
    first = api_client.post(url, headers=ORIGIN, json={}).json()
    assert api_client.post(url, headers=ORIGIN, json={}).json()["id"] == first["id"]
    assert calls(api_client, "StrategyFlatDraft") == 1
    prompt = next(p for p in api_client.app.state.llm_override.prompts if p[0] == "StrategyFlatDraft")[2]
    assert prompt.startswith("<findings>") and "<provision" not in prompt and "<confirmed_fact" not in prompt
    assert "reasons" not in prompt  # findings JSON only: claim, section, quotes, statuses


def test_hearing_reassessment_sends_only_the_diff(api_client):
    _, case_id = lawyer_with_case(api_client, "delta")
    add_fact(api_client, case_id, NEGLECT)
    analyse(api_client, case_id)
    api_client.post(f"/api/v1/lawyer/cases/{case_id}/strategy", headers=ORIGIN, json={})
    update(api_client, case_id, make_hearing(api_client, case_id)["id"])  # may retrieve a new provision: full
    full_runs = calls(api_client, "AnalysisDraft")
    result = update(api_client, case_id, make_hearing(api_client, case_id)["id"])  # same provisions: a diff
    latest = api_client.get(f"/api/v1/lawyer/cases/{case_id}/analysis").json()
    assert latest["mode"] == "delta" and result["analysis_version"] == latest["version"] == 3
    assert calls(api_client, "AnalysisDraft") == full_runs and calls(api_client, "AnalysisDelta") >= 1
    prompt = [p for p in api_client.app.state.llm_override.prompts if p[0] == "AnalysisDelta"][-1][2]
    assert "<provision" not in prompt and "[S1]" not in prompt  # no statute text again
    assert "<previous_findings>" in prompt and "SAMPLE_DATA_NOT_REAL_LAW order" in prompt
    assert latest["findings"] and all(f["section_citation"]["verified"] for f in latest["findings"]
                                      if f["verification"] == "verified")


# ------------------------------------------------------------------ prompt shape and limits
def test_analysis_input_is_compact_deduplicated_and_within_budget():
    facts = [FactInput(uuid4(), "SAMPLE_DATA_NOT_REAL_LAW " + "word " * 300, "other", "document_says", "undisputed")]
    assert len(compact_facts(facts)) < 600  # long statements are cut for the prompt

    class Hit:
        def __init__(self, canonical, text_value):
            self.chunk_id, self.canonical_section_id = uuid4(), canonical
            self.act_title, self.section_number, self.text = "SAMPLE Act", "1", text_value

    same, other = uuid4(), uuid4()
    long_text = " ".join(f"SAMPLE_DATA_NOT_REAL_LAW sentence number {i} about the officer." for i in range(900))
    entries = [{"hit": Hit(same, "SAMPLE_DATA_NOT_REAL_LAW English text. Second sentence.")},
               {"hit": Hit(same, "SAMPLE_DATA_NOT_REAL_LAW বাংলা পাঠ।")},  # the bn version of the same section
               {"hit": Hit(other, long_text)}]
    chosen = select_provisions(entries, facts, budget=2000)
    assert [p.chunk_id for p in chosen] == [entries[0]["hit"].chunk_id, entries[2]["hit"].chunk_id]
    trimmed = chosen[1].sentences
    assert trimmed is not None and trimmed[0][0] == 1 and len(trimmed) < 900  # numbers kept, cut to the budget
    assert sum(estimate_tokens(s) for _, s in trimmed) < 2000


def test_output_caps_are_sent_to_every_provider():
    groq = OpenAICompatibleLLM("https://api.groq.com/openai/v1", "m", 10, provider="groq", api_key="k",
                               json_mode="json_object")
    gemini = GeminiLLM("k", "g", 10)
    chain = with_output_cap(LLMChain([groq, gemini]), "strategy")
    assert [p.max_tokens for p in chain.providers] == [MAX_OUTPUT_TOKENS["strategy"]] * 2
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 50, "completion_tokens": 7,
                                                   "prompt_tokens_details": {"cached_tokens": 32}}})

    capped = with_output_cap(OpenAICompatibleLLM("https://x/v1", "m", 10, transport=httpx.MockTransport(handler),
                                                 provider="groq", api_key="k", json_mode="json_object"), "strategy")
    scope = UsageScope("strategy")
    with usage_scope(scope):
        LLMChain([capped]).complete_json("system", "user", "S", {"type": "object"})
    assert f'"max_tokens":{MAX_OUTPUT_TOKENS["strategy"]}'.encode() in seen[0].replace(b" ", b"") and b'"temperature":0' in seen[0].replace(b" ", b"")
    record = scope.records[0]
    assert (record.input_tokens, record.output_tokens, record.cached_tokens, record.estimated) == (50, 7, 32, False)


def test_repair_sends_only_the_invalid_answer_and_errors():
    class Model(BaseModel):
        name: str

    try:
        Model.model_validate_json('{"nam": 1}')
    except ValidationError as error:
        prompt = repair_prompt('{"nam": 1}', error)
    assert "<previous_answer>" in prompt and "name: Field required" in prompt
    assert "CONFIRMED" not in prompt and "<provision" not in prompt  # the original input is not resent


def test_query_rewrite_skips_exact_legal_terms():
    class Counting:
        provider, model, calls = "fake", "m", 0

        def complete_json(self, *args):
            self.calls += 1
            return '{"bangla": "x", "english": "y", "keywords": ["z"]}'

    llm = Counting()
    rewriter = QueryRewriter(llm)
    for query in ("s.138", "ধারা ১৩৮", "section 138 NI Act", "Order 39 Rule 1"):
        assert is_exact_legal_term(query) and rewriter.rewrite(query).queries == [query]
    assert llm.calls == 0
    assert not is_exact_legal_term("what happens when a cheque bounces")
    rewrites, batch_calls = rewriter.rewrite_many(["s.138", "ধারা ১৩৮"])
    assert batch_calls == 0 and [r.queries for r in rewrites] == [["s.138"], ["ধারা ১৩৮"]]


def test_extraction_pages_are_cleaned_deduplicated_and_batched_by_tokens():
    doc = uuid4()

    def page(no: int, body: str) -> PageInput:
        return PageInput(uuid4(), doc, no, 1, f"SAMPLE LAW CHAMBERS — CONFIDENTIAL\n{body}\n\nPage {no} of 5\n")

    pages = [page(1, "SAMPLE_DATA_NOT_REAL_LAW The tenant paid 5,000 taka on 1 May."),
             page(2, "   "), page(3, "SAMPLE_DATA_NOT_REAL_LAW The tenant paid 5,000 taka on 1 May."),
             page(4, "SAMPLE_DATA_NOT_REAL_LAW পৃষ্ঠার    তথ্য\n\n\n\nএখানে।"), page(5, "SAMPLE_DATA_NOT_REAL_LAW End.")]
    cleaned = clean_pages(pages)
    assert [p.page_no for p in cleaned] == [1, 4, 5]  # empty and repeated pages are not sent
    assert "CONFIDENTIAL" in cleaned[0].prompt_text  # a repeated line is sent once, never lost
    for p in cleaned:
        assert "Page" not in p.prompt_text and (p is cleaned[0] or "CONFIDENTIAL" not in p.prompt_text)
        assert "  " not in p.prompt_text and "\n\n\n" not in p.prompt_text
    assert cleaned[0].text == pages[0].text  # quotes are still checked against the stored text
    big = [PageInput(uuid4(), doc, i, 1, "SAMPLE word " * 800) for i in range(6)]
    batches = batch_pages(big, max_tokens=4000, max_pages=10)
    assert all(sum(estimate_tokens(p.text) for p in b) <= 4000 or len(b) == 1 for b in batches)
    assert len(batches) > 1


def test_exactly_one_alembic_head():
    heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
    assert len(heads) == 1, f"multiple Alembic heads: {heads}"


def test_a_page_already_extracted_in_the_case_is_never_sent_again(api_client):
    import pymupdf

    from tests.step_c_helpers import upload
    from tests.support.mock_extractor import MockFactExtractor

    def pdf(title: str) -> bytes:  # same page text, different file (metadata)
        document = pymupdf.open()
        document.new_page().insert_text((40, 60), "SAMPLE_DATA_NOT_REAL_LAW the buyer paid on 12 March 2024.")
        document.set_metadata({"title": title})
        return document.tobytes()

    class Counting(MockFactExtractor):
        pages_sent = 0

        def extract_batch(self, pages):
            Counting.pages_sent += len(pages)
            return super().extract_batch(pages)

    api_client.app.state.fact_extractor = Counting()
    _, case_id = lawyer_with_case(api_client, "page-hash")
    first = upload(api_client, case_id, pdf("SAMPLE one")).json()["document"]["id"]
    second = upload(api_client, case_id, pdf("SAMPLE two")).json()["document"]["id"]
    extract_url = f"/api/v1/lawyer/cases/{case_id}/facts/extractions"
    assert api_client.post(extract_url, headers=ORIGIN, json={"document_ids": [first]}).status_code == 201
    assert Counting.pages_sent == 1
    assert api_client.post(extract_url, headers=ORIGIN, json={"document_ids": [second]}).status_code == 201
    assert Counting.pages_sent == 1  # the identical page was skipped: no model call for it
