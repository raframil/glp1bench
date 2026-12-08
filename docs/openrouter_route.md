# OpenRouter route for the post-freeze runs (AD-020)

Checked on 2026-10-13 against OpenRouter's official documentation and its public endpoints API.
No request was sent to any model while this note and the adapter were written. The adapter is
`src/glp1rag/openrouter.py`, and the profiles are in `config/revision.toml`. If the
documentation does not settle a point, this note marks it **unverified**, and the adapter takes
the conservative option.

## Sources

| Topic | URL |
|---|---|
| Chat completions request and response | https://openrouter.ai/docs/api-reference/chat-completion |
| Response shape, `finish_reason`/`native_finish_reason`, auth headers | https://openrouter.ai/docs/api-reference/overview |
| Provider routing (`order`, `only`, `allow_fallbacks`, `require_parameters`) | https://openrouter.ai/docs/features/provider-routing |
| Structured outputs | https://openrouter.ai/docs/features/structured-outputs |
| Reasoning effort (OpenAI and Anthropic) | https://openrouter.ai/docs/use-cases/reasoning-tokens |
| Usage and cost in responses | https://openrouter.ai/docs/use-cases/usage-accounting |
| Per-generation stats | https://openrouter.ai/docs/api-reference/get-a-generation |
| Model variants (`:batch`) | https://openrouter.ai/docs/guides/routing/model-variants |
| Model fallbacks | https://openrouter.ai/docs/guides/routing/model-fallbacks |
| Batch API | https://openrouter.ai/docs/batch-quickstart, https://openrouter.ai/docs/api/api-reference/batch/create-a-batch.md, https://openrouter.ai/docs/api/api-reference/batch/get-a-batch.md |
| Anthropic-shaped Messages endpoint | https://openrouter.ai/docs/api/api-reference/anthropic-messages/create-a-message |
| Responses endpoint (not used) | https://openrouter.ai/docs/api/api-reference/responses/create-a-response |
| Endpoints, prices and supported parameters per model | `https://openrouter.ai/api/v1/models/<slug>/endpoints` for `openai/gpt-6-luna`, `anthropic/claude-opus-5.5` and `openai/gpt-6.1-sol`, and their `:batch` slugs |

## Choices

| Question | What the docs settle | Adapter choice |
|---|---|---|
| Endpoint | Chat completions is fully documented: `reasoning.effort`, strict `json_schema`, `provider`, `usage.cost`. The Messages endpoint (`POST /api/v1/messages`) accepts the Anthropic body with `output_config.effort` and `output_config.format` (json_schema), plus `provider`. Its response has `model`, `provider` and `usage.cost`. On the Responses endpoint, `store` must be `false`, and its effort enum, `text.format` and cost fields were not visible in the reference. | **GPT-6 Luna, GPT-6.1 Sol and the D14 judge:** `/chat/completions` with a system and a user message. **Claude Opus 5.5:** `/messages`, carrying the frozen judge request body (`judge.anthropic_request`) unchanged, with only the model slug changed. |
| Reasoning effort | Chat: `reasoning: {effort}`. For Anthropic models on chat, effort is converted to a `budget_tokens` value derived from `max_tokens`. On `/messages`, "output_config.effort takes precedence over thinking.type adaptive". | Chat: `reasoning.effort` = the frozen effort. Opus: `output_config.effort = "low"` on `/messages`. This avoids the chat budget conversion. |
| Structured output | `response_format: {type: json_schema, json_schema: {name, strict, schema}}`. Support is per endpoint. Without support, the request fails or the schema is treated as a hint. `require_parameters: true` routes only to supporting endpoints. | The frozen schema (`judge.output_schema`), strict, named `checklist_verdicts`. The provider pin includes `require_parameters: true`. The frozen parser, schema validation and literal-quote check (`judge.judge_task`) still decide validity. |
| Provider pin, no fallback | `allow_fallbacks` defaults to true. `only` restricts routing to the listed providers. `order` plus `allow_fallbacks: false` targets one endpoint. Model fallback happens only through `models` / `fallbacks`, and by default any error or refusal there triggers the next model. | `provider: {order: [slug], only: [slug], allow_fallbacks: false, require_parameters: true}`. `models`, `fallbacks` and `route` are never sent; the request builder raises if they appear. A reply from another model, or from a provider other than the pin, is a failed attempt and is never used. |
| Cost and usage | `usage` is always returned, with `prompt_tokens`, `completion_tokens` (including reasoning), `completion_tokens_details.reasoning_tokens` and `cost` (in "credits"). | Each record holds the tokens, the reported cost and the list-price cost. Each ledger line costs **max(reported, list price)**, under route `openrouter`. |
| `:batch` variants | `:batch` is "the batch-priced version of the model, served by the Batch API". The Batch API is **asynchronous**: `POST /api/v1/batches` with an inline `requests` array (serialized last), a 24 h window, and `GET /api/v1/batches/{id}` with inline `results` once the batch is terminal. You pass the base slug. Batch `provider` accepts only `only` and `allow_fallbacks`. Pricing is "typically 50%". The endpoints API lists `:batch` endpoints at exactly half price, served by OpenAI and Anthropic. | Judges only (generation is about US$ 0.20). `batch-submit` submits one batch. If OpenRouter rejects it, the same answers are judged synchronously (plan D10). `batch-collect` acts only on a terminal batch. Results that are missing, failed or expired go synchronously under the frozen one-retry policy. |
| Max tokens | `max_tokens` is deprecated in favour of `max_completion_tokens`, but the endpoints API lists only `max_tokens` among the supported parameters of the pinned OpenAI and Anthropic endpoints. On reasoning models it caps reasoning and visible output together. | `max_tokens`: 32,000 for Luna and Sol, 16,000 for Opus (the frozen values). The `require_parameters: true` pin would otherwise risk excluding the pinned endpoint. |
| System message | Chat accepts the `system` and `developer` roles. `/messages` takes a top-level `system`. | A chat `system` message, and the `/messages` top-level `system`. |
| Returned model and provider | Response `model` reflects the model actually used. `/messages` responses carry `provider`. `openrouter_metadata` is returned with the header `X-OpenRouter-Metadata: enabled`. | Both are recorded, and the header is sent. A match accepts dated (`-20260921`) and `:batch` suffixes only. |
| Prices | Endpoints API, 2026-10-13: Luna 0.10/0.50, Opus 4/20, Sol 2/10 USD per million tokens on the `openai` and `anthropic` tags. `:batch` is half of each. | The prices are in `config/revision.toml`, with this source. |

## D15 second executor (checked 2026-10-14, before any D15 call)

- **Profile.** `[executors.glm]` in `config/revision.toml`, used only by `glp1rag run-second-executor --executor glm`. The `[executor]` (Luna) block is unchanged, so the D11 config hash stays `9af511b7…`.
- **Endpoint.** `https://openrouter.ai/api/v1/models/z-ai/glm-5.3-flash/endpoints` lists one Z.AI endpoint: provider_name `Z.AI`, tag `z-ai/fp8`, 0.15/0.50 USD per million tokens, max_completion_tokens 131,072.
- **Pin.** The provider-routing page ("Targeting Specific Provider Endpoints", "Base Slug Matching") says a base slug such as `z-ai` matches every endpoint of that provider, and a full slug such as `z-ai/fp8` matches only that endpoint. The profile pins the full slug: `order` and `only` = `["z-ai/fp8"]`, `allow_fallbacks: false`. The returned provider must be `Z.AI` (or the slug `z-ai`).
- **`require_parameters: true`.** It routes only to endpoints that support every parameter in the request. The generation request sends `max_tokens` and `reasoning` (no `response_format`), and the Z.AI endpoint lists both. It does not list `structured_outputs`, which generation does not use. A unit test checks the sent parameters against that list.
- **Unverified.** Whether OpenRouter accepts the quantization-suffixed slug `z-ai/fp8` in `only`/`order` exactly as it accepts `deepinfra/turbo`. If the `--limit 1` smoke call is refused with no eligible provider, the fallback is the base slug `z-ai`, which matches the same single endpoint today. Whether GLM returns its reasoning outside `message.content` is also unverified; the smoke call shows it.

## Unverified (conservative option taken)

1. **Sub-tags under the pin.** The docs do not say whether `only: ["openai"]` also admits the endpoints tagged `openai/flex`, `openai/fast` or `openai/ultrafast`, or `anthropic/fast`. Their prices range from 0.5× to 6× list.
   - The model-variants page implies that flex and priority endpoints need `:floor` and `:nitro`.
   - Mitigation: each record flags a reported cost above 1.05× list (`price_above_list`), and the ledger never records less than the list price.
2. **Combining `only` and `allow_fallbacks: false`.** The docs do not state the combined guarantee. The adapter sends both, plus `order`, and checks the returned provider when the response names one.
3. **The `provider` field on chat completions.** It appears in the `/messages` response schema but not in the visible chat completion schema. A missing `provider` is recorded as `provider_check: absent`, and the attempt is not failed.
4. **Cost unit.** The docs say "credits", not USD. This is covered by the max(reported, list price) rule.
5. **System message mapping.** It is unverified whether a chat `system` message reaches OpenAI exactly as the frozen Responses-API `instructions` did. This is a route change, and the drift anchors (D11) measure it.
6. **Opus effort.** It is unverified whether `/messages` forwards `output_config.effort` to Anthropic with no other change, for example with thinking adaptive and no budget. The reasoning page says it takes precedence, and the re-judging anchor measures any drift.
7. **Batch behaviour.** The docs do not show:
   - per-result cost for chat or Anthropic result bodies;
   - a cancel endpoint, since `DELETE` only removes terminal batches;
   - whether `json_schema` is honoured in batches (addressed only for Google models);
   - whether OpenAI accepts `gpt-6.1-sol` on its batch path (OpenAI's own Batch API rejected it on 2026-09-30, AD-017).

   The adapter's responses:
   - Each result is ledgered at the batch list price, then topped up to the batch-level `usage.cost`.
   - A batch is never cancelled. `judge-openrouter --mode sync --abandon-open-batches` exists, and it may pay twice.
   - A rejected or failed batch falls back to sync.
8. **Request-id header name.** Headers whose names contain `request-id` or `generation` are recorded. The generation id (`gen-…`) is always the body `id`.
9. **`stop_reason: "refusal"` on `/messages`.** The enum was truncated in the reference. The frozen parser treats it as a refusal, and a schema failure is retried anyway.

## Operational notes

- **The key.** It is read from `OPENROUTER_API_KEY` in `.env`. Tests remove it and point `OPENROUTER_BASE_URL` at a closed local port (`tests/conftest.py`).
- **The transport.** It makes no hidden HTTP retries. Every attempt is a record, and the frozen policy allows one retry per failed call.
- **`--max-spend-usd`.** Like the frozen commands, it is compared with the **ledger total**, which stood at US$ 16.25 before these runs. It is not compared with the command's own spend.
