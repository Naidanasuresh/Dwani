# Dwani AI Gateway and Task-Based Model Routing

## Decision

Dwani uses a hybrid, task-based model architecture. The cloud API is the production control plane and primary inference path. Client-side/local models remain optional development, offline, or fallback capabilities; they do not replace the cloud-first product direction.

A request is routed to one primary capability/model for its task. Dwani must not fan every request out to every model.

## Current repository baseline

Inspected on branch feat/windows-appwrite-cloud-auth:
- Windows NLP has a TextCleanupProvider abstraction and a HybridCleanupProvider with local AI cleanup plus deterministic fallback.
- The local AI cleanup provider invokes the configured llama.cpp executable and validates output for script preservation, negation, numeric tokens, truncation, and prompt leakage.
- The current default local model is Qwen2.5 1.5B Q4_K_M. Its production quality for Telugu/Tenglish has not yet been established.
- Windows translation has a TranslationProvider interface, but LocalTranslationProvider currently returns Unavailable; there is no production translation model wired in.
- The FastAPI cloud API currently provides Appwrite authentication, privacy consent, usage summary, and a compliance-gated Sarvam ASR route. It does not yet expose a text-inference gateway or text-task model router.
- The existing processing pipeline preserves the raw ASR transcript and only translates when explicitly requested or when a translation session is active.

## Logical architecture

```text
Windows / Android clients
  | audio
  v
Cloud ASR adapter (dedicated speech model/provider)
  | transcript + language metadata
  v
Task router
  |-- cleanup       -> general multilingual LLM initially
  |-- translation  -> same LLM initially; dedicated MT model after benchmark
  |-- summarize    -> shared general LLM
  |-- rewrite      -> shared general LLM
  `-- format       -> shared general LLM or deterministic code
  |
  v
Task-specific output validation
  |
  v
Client receives text and inserts it into the active application

Cloud API / AI Gateway
  |-- task policy and model registry
  |-- provider adapters (OpenAI-compatible HTTP first; replaceable)
  |-- per-task model configuration
  |-- timeouts, bounded retries, fallback policy
  |-- request/latency/token/cost metadata
  `-- privacy, auth, rate limits, usage metering
```

ASR is a separate speech-recognition capability, not a text LLM task. A text LLM must not be used as a substitute for ASR.

## Initial model policy

| Task | Initial route | Split into a dedicated model when |
|---|---|---|
| Cleanup | General multilingual LLM with conservative cleanup prompt | A smaller cleanup model measurably improves quality, latency, or cost |
| Translation | Initially evaluate the same multilingual LLM | Dedicated translation model wins on Telugu-English quality and cost/latency |
| Summarization | Shared general multilingual LLM | Workloads or context lengths justify a separate model |
| Rewrite / tone | Shared general multilingual LLM | Benchmarks show a meaningful benefit |
| Formatting / simple transformations | Deterministic code first; LLM only when semantic judgment is required | Never split merely to increase model count |
| Speech recognition | Dedicated ASR provider/model | Always remains a separate ASR capability |

No provider or model is approved for production solely because it is open-source or free to download. Evaluate commercial license, hosting cost, GPU/CPU needs, concurrency, latency, accuracy, and data handling.

## Gateway contract

The first cloud text API should use a typed task contract:
- task: cleanup, translate, summarize, rewrite, or format.
- text: source text; never log or persist it by default.
- sourceLanguage: optional BCP-47 or Dwani language code.
- targetLanguage: required for translation.
- style: optional allow-listed style for rewrite/format tasks.
- requestId: server-generated correlation ID.
- Response: text, task, provider, model, processingMs, and a safe status/error code.

The gateway must reject empty/oversized input, validate task-specific fields, enforce authenticated user access and quotas, and return a safe unavailable response rather than inserting provider errors into the user's text.

## Provider interface and configuration

Use a replaceable provider adapter with an OpenAI-compatible chat-completions transport initially. Configure model IDs independently by task (for example, cleanup and summarize may point to the same deployed model). Keep provider URL, credentials, and model IDs server-side. Never put provider secrets in Windows/Android app configuration.

Configuration should support one shared general model endpoint/model; optional task-specific model overrides; request timeout and bounded retry policy; provider enable/disable flags; maximum input/output tokens; and explicit fallback model per task, if configured.

The first implementation should not require a paid provider. A self-hosted OpenAI-compatible inference server can be connected later, after deployment capacity and concurrency are measured.

## Quality and safety requirements

### Cleanup
- Preserve the original transcript separately.
- Preserve intended meaning, negation, names, numbers, dates, technical terms, and language/script.
- For Tenglish and other code-mixed modes, preserve Roman-script code-switching; never translate unless requested.
- Keep cleanup conservative. If validation fails or inference is unavailable, use the existing deterministic fallback.

### Translation
- Translation must be an explicit task, user command, or active translation session.
- Preserve names, numbers, URLs, and technical terms where appropriate.
- Return the original/cleaned source on provider failure; do not fabricate a translation.
- Telugu <-> English/Tenglish is the first benchmark pair, followed by Hindi and other Indian languages.

### All tasks
- Do not log raw text, prompts, audio, or credentials.
- Record only necessary metadata for usage and cost measurement.
- Enforce per-user rate limits and plan quotas before billable inference.
- Use bounded timeouts and avoid retrying non-idempotent billable requests blindly.
- Add quality test sets before enabling any model for production traffic.

## Delivery milestones

1. Baseline verification: prove the Qwen local cleanup path is actually invoked in the Windows app; capture output, latency, memory, and fallback behavior on a fixed Telugu/Tenglish/English test set.
2. Gateway core: add task schemas, task router, model registry, provider adapter, and unit tests in the FastAPI service.
3. Secure text endpoint: authenticated endpoint with task validation, consent/privacy policy, input limits, rate limits, usage metering, and metadata-only logs.
4. Windows integration: keep current cleanup provider contract; add a cloud provider adapter and safe fallback without changing recording or insertion behavior.
5. Translation: add translation provider adapter and explicit task/session integration; begin with Telugu-English.
6. Evaluation: compare shared LLM versus dedicated translation model on the same curated test set. Select by quality, p50/p95 latency, throughput, and measured cost per 1,000 requests.
7. Expansion: enable summarization, rewrite, and formatting through the same gateway only after core cleanup/translation are stable.

## Production gates

Do not enable production inference until model and provider commercial-use terms are verified; data retention and subprocessors are documented; request limits, rate limits, quotas, and usage accounting are tested; the model passes the language-specific quality test set; p50/p95 latency and cost per request are measured under representative concurrency; and failure/fallback paths are verified.