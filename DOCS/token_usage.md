# LLM token usage: inventory, controls, measurements

Last updated: 2026-12-14 (branch `feat/summary-and-tokens`).

All model calls go through the provider chain `LLM_FALLBACK_CHAIN` (production: `groq,openrouter,gemini,gemini_fallback`,
see `DOCS/providers.md`). No mock provider in production. Nothing below logs prompts, documents or answers.

## 1. Call sites

Token figures are estimates (`app.ai.usage.estimate_tokens`: ~4 Latin or ~2 Bangla characters per token) of what we send,
measured on the synthetic flows in section 4. Provider-reported counts replace the estimate in `llm_usage` when the
provider returns them (OpenAI-style `usage`, Gemini `usageMetadata`).

| Feature (`llm_usage.feature`) | Code | Trigger / calls per action | System prompt | Typical input | Output cap (`max_tokens`) | Temperature / format |
|---|---|---|---|---|---|---|
| `fact_extraction` | `app/facts/extractor.py`, `app/facts/service.py` | "Extract facts": 1 call per batch of ≤3,000 tokens of cleaned page text (≈12k Latin chars); +≤1 repair per batch | ~240 | ~2,500 per batch | 8,192 | 0, JSON schema |
| OCR vision fallback | — | **Does not exist.** OCR is Tesseract only (no LLM). Nothing to optimise; listed so nobody assumes it is metered. | — | — | — | — |
| `query_rewrite` | `app/rag/search/query_rewrite.py` | Search box: ≤1 call per new query; skipped for exact legal terms (`s.138`, `ধারা ১৩৮`, `Order 39 Rule 1`) and cached queries | ~115 | <50 | 300 | 0, JSON schema |
| `query_rewrite` (batch) | same, `rewrite_many` | Analysis: ONE call for all fact statements not yet cached | ~145 | 100–1,500 | 3,000 | 0, JSON schema |
| `case_analysis` | `app/case_analysis/analyzer.py`, `service.py` | "Run analysis" / hearing reassessment (full mode): 1 call (+≤1 repair); **0 calls** when facts + retrieved sections are unchanged | ~520 | 1,500–6,500 (provisions capped at 6,000) | 4,000 | 0, JSON schema |
| `analysis_delta` | `app/case_analysis/delta.py` | Hearing reassessment when the retrieved sections did not change: 1 call with previous findings + new/removed facts only | ~245 | 500–1,500 | 1,500 | 0, JSON schema |
| `strategy` | `app/strategy_tree/service.py` | "Build strategy" and after each analysis from a hearing: 1 call (+≤1 repair); 0 when the latest tree was built from the same analysis; result cache by analysis id | ~345 | 500–1,500 (findings JSON only) | 6,000 | 0, JSON schema |
| `client_summary_bn` | `app/client_summaries/` | "Create client summary": 1 call (+1 regenerate only if the number check fails); cached by input hash | ~570 (Bangla) | ~300 | 1,400 | 0, JSON schema |
| `client_summary_en` | same | "Show English" only: 1 call from the same structured input, stored on the version | ~250 | ~300 | 1,000 | 0, JSON schema |
| repairs | `app/ai/structured.py` `repair_prompt` | ≤1 per call above; sends ONLY the invalid answer (≤24k chars) + validation errors, never the original input | same system | answer size | feature cap | — |

## 2. Shared controls (`app/ai/usage.py`, `app/ai/gateway.py`)

- **Usage log** `public.llm_usage` (migration `0040_llm_usage_and_cache`): organization, case, user, feature, provider,
  model, status (`ok`/`failed`/`cache_hit`), reason (`http_429`, …), input/output/cached/saved tokens, `estimated`,
  latency. No content columns. Lawyers: `GET /api/v1/lawyer/ai-usage` (own organization) and the page
  `/lawyer/settings/usage`; platform admins: `GET /api/v1/admin/ai-usage` (per organization/day/feature).
- **Budgets**: `ORG_DAILY_TOKEN_BUDGET` (default 1,000,000) and `ORG_MONTHLY_TOKEN_BUDGET` (20,000,000), input+output
  tokens, Asia/Dhaka day/month; per-organization override via `PUT /api/v1/admin/organizations/{id}/token-budget`
  (`public.org_token_budgets`). ≥80 %: `state = warning` (banner on the matter page). ≥100 %: every AI action is refused
  before any model call with 429 `AI_TOKEN_BUDGET_EXCEEDED` and a Bangla + English message; a running extraction pauses.
- **Result cache** `public.llm_result_cache`: key = sha256(feature, prompt version, provider chain + models, normalized
  input JSON), per organization (RLS). A hit returns the stored validated result, writes a `cache_hit` usage row with
  `saved_tokens`, and makes no model call.
- **Per-feature output caps** (`MAX_OUTPUT_TOKENS`) sent as `max_tokens` / `maxOutputTokens` to every provider in the chain.
- **JSON schema + temperature 0** on every call (unchanged from before; verified by `test_output_caps_are_sent_to_every_provider`).
- **Short static system prompts first**, variable data last, so providers that cache prompt prefixes automatically
  (OpenAI-compatible APIs such as Groq/OpenRouter models, Gemini implicit caching) can reuse them. Provider-reported
  cached tokens are stored in `llm_usage.cached_tokens`. We do not create explicit Gemini cache objects: the static
  prefixes (<600 tokens) are below Gemini's explicit-cache minimum.
- **No retry storms**: a 429/503/timeout moves to the next provider at once; one repair at most; all providers failing
  → 503 `AI_PROVIDERS_UNAVAILABLE` (bn + en) and nothing is saved.

## 3. Per-feature changes

- **Fact extraction**: `app/facts/cleaning.py` drops page-number lines, sends a repeated header/footer once (first page
  that has it), collapses whitespace, skips empty and duplicate pages; batches are bounded by tokens; pages whose text
  hash was already extracted in this case (`public.extracted_page_hashes`) are not sent again (explicit re-extract
  with `replace_drafts` still sends everything). Quotes are still verified against the stored page text.
- **Query rewrite**: batched (one call per analysis), cached (process LRU + `public.query_rewrites`), skipped for short
  exact legal terms.
- **Analysis**: facts as compact JSON (`id`, statement ≤400 chars, `disputed` flag); provisions de-duplicated across the
  bn/en versions of the same section (`canonical_section_id`) and fitted to 6,000 tokens (an over-long section keeps only
  its most relevant sentences, with their original `[S#]` numbers so quotes still verify). Unchanged facts + retrieved
  sections → the previous version is returned ("No changes since the last analysis"), no call, no new version.
- **Hearing reassessment**: if no new section was retrieved, a delta call with the previous findings summary and only the
  new/removed facts; otherwise a full analysis.
- **Strategy**: input is the compact findings JSON only (claim, section, citation quote, element statuses); no statute
  text, no fact text. Same analysis → same tree; result cache keyed by analysis id.
- **Client summary**: Bangla only by default, from a compact structured input; English on demand from the same input.

## 4. Before / after (2026-12-14)

Measured with `MEASURE_TOKENS=1 uv run pytest tests/perf/test_measure_token_flows.py -s` on `origin/deploy/render`
(9f61148e, "before") and this branch ("after"), same synthetic case (SAMPLE_DATA_NOT_REAL_LAW): a 20-page PDF with a
running header, page numbers, two blank pages and one duplicated page; 6 confirmed extracted facts + 2 lawyer facts;
analysis; strategy; two hearing updates; client summary.

**Caveats.** The model is the deterministic test fake, so *input* tokens are exactly what we would send (estimated
with one fixed estimator), but *output* tokens and latency reflect the fake, not a real provider (latency here is our
own server overhead). Real provider tokens and latency will be in `llm_usage` once the branch runs against them; a live
run was not done because it sends data to external providers and spends quota.

| Flow | Calls before → after | Input tokens before → after | Output tokens (fake) before → after | Server latency ms before → after | Quality before → after |
|---|---|---|---|---|---|
| Retrieval eval (30 queries, Recall@10 / MRR@10) | 0 → 0 | — | — | — | 0.967 / 0.813 → 0.967 / 0.813 |
| Extraction, 20 pages | 3 → 3 | 8,797 → 7,540 (−14 %) | 27,699 → 23,786 | 517 → 600 | facts 207 → 205 (the 2 removed were header-only "Page 7/14 of 20" junk; every real fact kept); quote pass 100 % → 100 %; schema valid → valid |
| Analysis | 1 → 1 | 3,369 → 2,578 (−23 %) | 1,646 → 1,274 | 1,206 → 1,209 | 3 → 3 findings; citation verification 100 % → 100 %; schema valid |
| Analysis re-run, nothing changed | 1 → **0** | 3,369 → **0** | 1,646 → 0 | 561 → 535 | before: a duplicate version; after: same version, "no changes" |
| Strategy | 1 → 1 | 4,471 → 1,147 (−74 %) | 2,897 → 2,330 | 37 → 46 | 3 → 3 moves, all verified (100 % → 100 %); schema valid |
| Hearing update 1 (new section retrieved → full) | 2 → 2 | 7,980 → 3,988 (−50 %) | 4,543 → 3,604 | 666 → 755 | citation verification 100 % → 100 % |
| Hearing update 2 (same sections → diff) | 2 → 2 | 8,122 → 1,864 (−77 %) | 4,543 → 2,341 | 791 → 746 | citation verification 100 % → 100 %; mode full → delta |
| Client summary (Bangla) | 0 (template, no AI) → 1 | 0 → 867 | 0 → 132 | 6 → 47 | new: number check passed; schema valid |
| Client summary English, on demand | — → 1 | — → 547 | — → 108 | — → 22 | number check passed |
| Client summary again, same input | — → **0** (cache) | — → 0 | — → 0 | — → 21 | identical text, `cache_hit` row |
| **Total, flows that existed before** | 10 → 9 | 36,108 → 17,117 (−53 %) | | | no quality metric dropped |

On this small case the analysis saving comes from the compact fact JSON and the bn/en de-duplication. Its few sections
fit the 6,000-token provision budget either way. The budget matters for cases that retrieve many long sections,
which used to be sent whole.
