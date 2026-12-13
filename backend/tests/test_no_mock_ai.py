"""The mock AI is gone from runtime: config refuses it, and when every provider fails nothing fake is saved."""

import json
import logging
import re
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.ai.llm import (
    CHAIN_PROVIDERS,
    AllProvidersFailed,
    LLMChain,
    LLMNotConfigured,
    OpenAICompatibleLLM,
    resolve_chain,
    resolve_llm,
)
from app.config import Settings
from app.errors import AI_PROVIDERS_UNAVAILABLE
from app.facts.extractor import QuotaExhausted, is_quota_error
from tests.step_c_helpers import ORIGIN, lawyer_with_case, new_client, sql_as
from tests.test_analysis import NEGLECT, WITHDRAW, add_fact
from tests.test_hearing_reassessment import make_hearing

APP_DIR = Path(__file__).resolve().parents[1] / "app"


# ------------------------------------------------------------------ configuration
@pytest.mark.parametrize("env", [
    {"LLM_PROVIDER": "mock"},
    {"LLM_APPROVED_PROVIDERS": "mock,groq"},
    {"LLM_FALLBACK_CHAIN": "groq,openrouter,mock"},
    {"LLM_FALLBACK_CHAIN": "MOCK"},
])
@pytest.mark.parametrize("app_env", ["production", "development", "test"])
def test_mock_in_any_llm_setting_stops_startup(monkeypatch, env, app_env):
    for key in ("LLM_PROVIDER", "LLM_APPROVED_PROVIDERS", "LLM_FALLBACK_CHAIN"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError, match="mock AI provider is not available"):
        Settings(app_env=app_env, _env_file=None)


def test_unknown_chain_names_stop_startup():
    with pytest.raises(ValidationError, match="Unknown provider"):
        Settings(llm_fallback_chain="groq,skynet", _env_file=None)


def test_the_documented_chain_is_valid_and_mock_is_not_a_chain_provider():
    settings = Settings(llm_fallback_chain="groq,openrouter,gemini,gemini_fallback", _env_file=None)
    assert settings.llm_fallback_chain == "groq,openrouter,gemini,gemini_fallback"
    assert "mock" not in CHAIN_PROVIDERS


def test_app_code_has_no_mock_ai_left():
    banned = re.compile(r"MockFactExtractor|FallbackFactExtractor|mock_analysis|mock_strategy|allow_mock|"
                        r"mock_allowed|fallback_to_mock|resolve_provider\(|\"ai_mock\", \"mock\"|origin = \"ai_mock\"")
    offenders = [f"{path.relative_to(APP_DIR)}: {line.strip()}" for path in APP_DIR.rglob("*.py")
                 if "rag/embed" not in str(path)
                 for line in path.read_text(encoding="utf-8").splitlines() if banned.search(line)]
    assert offenders == []
    assert not [p for p in APP_DIR.rglob("*.py") if "tests.support" in p.read_text(encoding="utf-8")]


def test_nothing_configured_is_not_configured_not_a_fake_answer(api_client):
    with pytest.raises(LLMNotConfigured):
        resolve_chain(Settings(_env_file=None))
    production = Settings(app_env="production", llm_fallback_chain="groq,openrouter", groq_api_key="k",
                          openrouter_api_key="k", openrouter_model="m", llm_approved_providers="groq,openrouter",
                          _env_file=None)
    with pytest.raises(LLMNotConfigured, match="synthetic_data_only"):  # free tiers never run in production
        resolve_chain(production)

    _, case_id = lawyer_with_case(api_client, "noconfig")
    add_fact(api_client, case_id, NEGLECT)
    client = new_client(api_client, 51)  # same settings, no test LLM injected: env alone decides
    with client:
        lawyer_with_case(client, "noconfig2")
        assert client.app.state.__dict__.get("llm_override") is None
        with pytest.raises(LLMNotConfigured):
            resolve_llm(client.app)


# ------------------------------------------------------------------ every provider fails
def failing_chain(statuses: dict[str, int]) -> LLMChain:
    def provider(name: str, status: int):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, json={"error": "busy"})
        return OpenAICompatibleLLM("https://example.invalid/v1", f"{name}-model", 5, httpx.MockTransport(handler),
                                   provider=name, api_key="test-key", json_mode="json_object")
    return LLMChain([provider(name, status) for name, status in statuses.items()])


@pytest.fixture
def case(api_client):
    user_id, case_id = lawyer_with_case(api_client, "allfail")
    add_fact(api_client, case_id, NEGLECT)
    add_fact(api_client, case_id, WITHDRAW)
    return user_id, case_id


def count(api_client, user_id, table, case_id):
    return sql_as(api_client.app.state.settings.database_url, user_id,
                  f"SELECT count(*) FROM public.{table} WHERE case_id = :c", c=case_id)[0][0]


def assert_unavailable(response):
    assert response.status_code == 503, response.text
    problem = response.json()
    assert problem["code"] == AI_PROVIDERS_UNAVAILABLE
    # one message in both languages
    assert "AI providers are busy or the daily limit is reached. Try again later." in problem["detail"]
    assert "এআই প্রোভাইডার ব্যস্ত বা দৈনিক সীমা শেষ হয়েছে" in problem["detail"]
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["retry-after"]


def test_analysis_with_every_provider_failing_saves_nothing_and_logs_who_failed(api_client, case, caplog):
    user_id, case_id = case
    api_client.app.state.llm_override = failing_chain({"groq": 429, "openrouter": 503, "gemini": 500})
    caplog.set_level(logging.WARNING, logger="pokkhoai")
    runs_before = count(api_client, user_id, "ai_runs", case_id)

    assert_unavailable(api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={}))

    assert api_client.get(f"/api/v1/lawyer/cases/{case_id}/analysis").status_code == 404
    assert count(api_client, user_id, "case_analyses", case_id) == 0
    assert count(api_client, user_id, "ai_runs", case_id) == runs_before  # no run record for a failed call
    failures = [r for r in caplog.records if getattr(r, "event", "") == "ai.providers_unavailable"]
    assert failures and all(p in failures[-1].failures for p in ("groq:http_429", "openrouter:http_503", "gemini:http_500"))
    provider_logs = {(r.provider, r.reason) for r in caplog.records if getattr(r, "event", "") == "llm.provider_failed"}
    assert {("groq", "http_429"), ("openrouter", "http_503"), ("gemini", "http_500")} <= provider_logs
    assert "SAMPLE_DATA_NOT_REAL_LAW" not in caplog.text  # prompts and document text are never logged


def test_a_failing_provider_falls_through_to_the_next_and_the_answer_is_really_from_it(api_client, case):
    _, case_id = case
    fake = api_client.app.state.llm_override  # answers like a model would
    chain = failing_chain({"groq": 429})
    chain.providers.append(fake)
    api_client.app.state.llm_override = chain
    response = api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={})
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["origin"], body["provider"]) == ("ai", "fake")  # the first provider (groq) did not answer
    assert body["provenance"]["model"] == "fake-test-model"


def test_strategy_with_every_provider_failing_saves_no_version(api_client, case):
    user_id, case_id = case
    assert api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={}).status_code == 201
    api_client.app.state.llm_override = failing_chain({"groq": 429, "openrouter": 429})
    assert_unavailable(api_client.post(f"/api/v1/lawyer/cases/{case_id}/strategy", headers=ORIGIN, json={}))
    assert count(api_client, user_id, "strategy_trees", case_id) == 0
    assert api_client.get(f"/api/v1/lawyer/cases/{case_id}/strategy").status_code == 404


def test_hearing_reassessment_with_every_provider_failing_saves_no_analysis(api_client, case):
    user_id, case_id = case
    assert api_client.post(f"/api/v1/lawyer/cases/{case_id}/analysis", headers=ORIGIN, json={}).status_code == 201
    hearing = make_hearing(api_client, case_id)
    api_client.app.state.llm_override = failing_chain({"groq": 500, "openrouter": 500})
    response = api_client.post(f"/api/v1/lawyer/cases/{case_id}/hearings/{hearing['id']}/updates", headers=ORIGIN,
                               json={"order_text": "SAMPLE_DATA_NOT_REAL_LAW order text"})
    assert_unavailable(response)
    assert count(api_client, user_id, "case_analyses", case_id) == 1  # still only the first version
    assert count(api_client, user_id, "case_reassessments", case_id) == 0


# ------------------------------------------------------------------ long jobs pause instead of failing
def test_all_providers_failing_with_transient_errors_pauses_a_long_job():
    assert AllProvidersFailed(["groq:http_429", "openrouter:http_503"]).retryable
    assert AllProvidersFailed(["groq:timeout", "gemini:transport_ConnectError"]).retryable
    assert is_quota_error(AllProvidersFailed(["groq:http_429", "openrouter:timeout"]))
    assert is_quota_error(QuotaExhausted())
    # A bad key or a rejected request will not fix itself: that is a failure, not a pause.
    assert not is_quota_error(AllProvidersFailed(["groq:http_401"]))
    assert not is_quota_error(AllProvidersFailed(["groq:http_429", "gemini:invalid_response"]))
    assert not AllProvidersFailed([]).retryable


def test_chain_complete_json_raises_with_every_reason_and_never_returns_text():
    chain = failing_chain({"groq": 429, "openrouter": 503})
    with pytest.raises(AllProvidersFailed) as raised:
        chain.complete_json("system", "user", "Schema", {"type": "object"})
    assert raised.value.failures == ["groq:http_429", "openrouter:http_503"]
    assert json.dumps(raised.value.failures)  # reasons only: no prompt, no response body
