# Topic 18 — LangChain Engineering Capstone

A deployable policy assistant joining bounded tool calling, cited retrieval, streaming, operational telemetry and evaluation. All default data is fictional. No credentials are necessary for deterministic testing.

## Setup (Windows CMD, Python 3.13.9)

Run from the project root.

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python -m pip check
```

The requirements file deliberately pins cross-platform direct dependencies. Do not overwrite it with an unfiltered Windows pip freeze for deployment. Docker captures the fully resolved Linux dependency inventory separately.

## Run the assessment

```cmd
python -m pytest tests -v > evidence\pytest_output.txt 2>&1
python -m tasks.verify > evidence\verification_output.txt 2>&1
python -m tasks.mcp_smoke > evidence\mcp_smoke_output.txt 2>&1
python -m tasks.verify_docker > evidence\docker_output.txt 2>&1
```

Task 1 (agent), Task 2 (RAG), Task 3 (SSE) and Task 4 (observability and alert) are executed by tasks.verify. Task 5 evaluation is included in tasks.verify; it can also be run alone using `python -m tasks.evaluate --mode local`. Task 5 containerisation requires running Docker Desktop with Linux containers. The verifier creates a unique container, binds only localhost, saves logs and removes only that container; leaves the built image for inspection.

## Browser dashboard and API

```cmd
set MODEL_MODE=local
python -m uvicorn src.api:app --host 127.0.0.1 --port 8018 --no-access-log --no-proxy-headers --timeout-graceful-shutdown 35
```

Open http://127.0.0.1:8018/ (dashboard), /docs (OpenAPI), /healthz (liveness), /readyz (readiness), /metrics (Prometheus text), /v1/metrics (JSON counters/histogram/alert). POST /v1/ask or /v1/stream with JSON `{"question":"What is the refund window and what is 15% of 240?"}`. SSE sends actual agent step events followed by validated answer token deltas and a terminal done/error event. It does not expose unvalidated provider prose. Use Cancel to abort a browser stream.

## Live OpenAI verification

For the genuine LLM-driven agent, set the OPENAI_API_KEY in your local .env using your editor (do not include a key in evidence or Git), then:

```cmd
python -m tasks.verify --live > evidence\live_output.txt 2>&1
```

The --live path uses ChatOpenAI.bind_tools and model-produced AIMessage.tool_calls; the offline path uses the deterministic LocalModel with the same actual LangChain tool/retriever loop. For a full live evaluation (30 paid requests, several model calls each) run `python -m tasks.evaluate --mode live`. Live results are distinct from local results and may vary. To use live mode in the dashboard set MODEL_MODE=live before starting Uvicorn. Never expose an unauthenticated live service publicly.

## Assessment mapping

| Task | Main source | Generated report/evidence |
|---|---|---|
| 1 Agent service | src/service.py | reports/task1_agent.json |
| 2 Grounded knowledge | src/knowledge.py, data/corpus.json | reports/task2_grounded.json |
| 3 Streaming UX | src/api.py, src/ui.html | reports/task3_stream.json, reports/http_smoke.json |
| 4 Observability | src/service.py | reports/task4_alert.json, evidence/metrics_scrape.txt |
| 5 Deployment + evaluation | Dockerfile, tasks/verify_docker.py, tasks/evaluate.py | reports/task5_container.json, reports/task5_evaluation_local.json |
| MCP | src/mcp_server.py, tasks/mcp_smoke.py | reports/mcp_smoke.json |
| Guardrails | config.py, service.py, api.py | reports/guardrails.json and correlated traces |

The 30-case dataset has 12 knowledge, 8 arithmetic, 4 mixed, 6 unsupported cases. The evaluator compares exact citation provenance and quoted facts, expected calculation, refusal correctness and groundedness per case. A result passes only if all dimensions pass. Latencies exclude initial tokenizer warmup and include agent execution. They are not production or OpenAI benchmarks.

The included sample corpus was authored for this assessment; no LMS corpus was provided in the screenshots. Replace data/corpus.json and matching evaluation labels if your course supplies its own corpus. The retriever uses a conservative lexical heading match; it is not an embedding/vector retriever. Each item requires id, source, page and heading-prefixed text. It is deliberately extractive, not a general semantic RAG system.

## Guardrails

- Maximum six model/tool hops across retries, three attempts per operation; transient-only exponential backoff and call/request deadlines.
- 4,000 estimated input tokens, 600 output tokens; reject invalid model JSON, unknown tools, duplicate calls, fabricated citations and unavailable calculation results.
- Arithmetic AST permits bounded basic arithmetic, not arbitrary Python; expression and search are tied to the original request.
- HTTP direct-peer rate limiting (60/min), 8 KiB body bound, schema validation, code-only error responses.
- Trace fields contain request ID, non-sensitive step/outcome, timestamps, elapsed time, token estimates and bounded counters; no arbitrary prompt, model prose or exception message persisted. LangSmith tracing disabled in the service.
- Metrics use a rolling window of 20 requests; alert fires at >=25% error rate after >=4 samples. Verification injects genuine division-by-zero requests. Counters and histograms are process-local.
- Secrets from environment only, .env excluded; no API tokens in source or artifacts. Docker uses non-root UID 10001 with exposed readiness/liveness and SIGTERM.

## Reflection (approximately 300 words)

This capstone integrates earlier exercises into a single engineering workflow rather than treating each feature as an isolated demonstration. Tool calling is the central control mechanism. The model produces structured tool calls, the service executes only registered tools, and results are returned to the next model step. Explicit bounds reduce the risk of a runaway agent. The deterministic local planner makes regression testing repeatable, while the OpenAI mode provides a path for exercising actual model decisions. These two modes must be measured independently because their latency and behaviour differ.

Grounding was a major design decision. Instead of trusting arbitrary model-generated prose, the service assembles answers from validated evidence identifiers, exact corpus quotations and the calculator result. This prevents fabricated citation identifiers and numerical claims from being returned, at the expense of fluent synthesis. The sample corpus uses conservative lexical heading matching, which will miss valid paraphrases and does not replace a semantic search engine for large collections. The evaluation set is intentionally small, labelled and reproducible; its results should not be extrapolated to all possible user inputs.

Streaming presents another tradeoff. Releasing arbitrary model tokens immediately can expose content that later fails validation. The implementation therefore streams intermediate execution events during the agent loop and tokenizes the validated answer for delivery afterwards. The user can observe real progress without receiving unvalidated generated text, although answer time-to-first-token includes the complete agent execution.

Operational evidence is essential. Correlated traces record each model, retrieval and tool attempt without storing raw prompts. Counters and cumulative latency histograms expose performance, and injected invalid arithmetic requests exercise the error threshold. The alert is process-local, so production deployment would require durable shared telemetry, authenticated endpoints, external alert delivery, distributed rate limits, stronger retrieval evaluation and a reviewed transitive dependency lock. Containerisation and non-root execution reduce operational risk, but they do not automatically make a public service secure. The project demonstrates an inspectable baseline that can be extended and independently verified.

## Automated test evidence

Development verification in an isolated Linux Python 3.12.16 environment with the exact pinned direct requirements:

```text
No broken requirements found.
...................................... [100%]
38 passed in 1.63s
```

The local 30-case evaluation passed 30/30, MCP tool invocation passed, and the injected alert fired. Development-environment evidence is included under evidence/development_* only; it does not claim Windows, live OpenAI or Docker execution. Run the commands above and append the actual Windows pytest output here before submission.

## Submission

Include source, requirements, docs/architecture.md, reports, at least three JSON traces, test output and final report. Review all files for personal data or credentials before GitHub publication. Record the Loom/YouTube walkthrough and submit the public repository plus video link. Readiness of the local container and public repository submission must be verified separately.

## Windows Automated Test Results

```text
============================= test session starts =============================
platform win32 -- Python 3.13.9, pytest-9.2.0, pluggy-1.7.0 -- E:\Tayana_Projects\Langchain_For_Agent_Engineering\LangChain_Engineering_Assessment\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: E:\Tayana_Projects\Langchain_For_Agent_Engineering\LangChain_Engineering_Assessment
plugins: anyio-4.17.0, langsmith-0.18.4
collecting ... collected 38 items

tests/test_capstone.py::test_mixed PASSED                                [  2%]
tests/test_capstone.py::test_refusal PASSED                              [  5%]
tests/test_capstone.py::test_math_only PASSED                            [  7%]
tests/test_capstone.py::test_unsafe_math[__import__('os')] PASSED        [ 10%]
tests/test_capstone.py::test_unsafe_math[2**100] PASSED                  [ 13%]
tests/test_capstone.py::test_unsafe_math[1/0] PASSED                     [ 15%]
tests/test_capstone.py::test_unsafe_math[[1,2]] PASSED                   [ 18%]
tests/test_capstone.py::test_unsafe_math[1e100] PASSED                   [ 21%]
tests/test_capstone.py::test_unsafe_math[True] PASSED                    [ 23%]
tests/test_capstone.py::test_math PASSED                                 [ 26%]
tests/test_capstone.py::test_api_success PASSED                          [ 28%]
tests/test_capstone.py::test_bad_schema[body0] PASSED                    [ 31%]
tests/test_capstone.py::test_bad_schema[body1] PASSED                    [ 34%]
tests/test_capstone.py::test_bad_schema[body2] PASSED                    [ 36%]
tests/test_capstone.py::test_bad_schema[body3] PASSED                    [ 39%]
tests/test_capstone.py::test_bad_schema[body4] PASSED                    [ 42%]
tests/test_capstone.py::test_sse PASSED                                  [ 44%]
tests/test_capstone.py::test_sse_error PASSED                            [ 47%]
tests/test_capstone.py::test_body_limit PASSED                           [ 50%]
tests/test_capstone.py::test_rate_limit PASSED                           [ 52%]
tests/test_capstone.py::test_timeout PASSED                              [ 55%]
tests/test_capstone.py::test_retry PASSED                                [ 57%]
tests/test_capstone.py::test_retry_cap PASSED                            [ 60%]
tests/test_capstone.py::test_steps PASSED                                [ 63%]
tests/test_capstone.py::test_input_budget PASSED                         [ 65%]
tests/test_capstone.py::test_output_budget PASSED                        [ 68%]
tests/test_capstone.py::test_invalid_output PASSED                       [ 71%]
tests/test_capstone.py::test_fabricated_citation PASSED                  [ 73%]
tests/test_capstone.py::test_missing_credentials PASSED                  [ 76%]
tests/test_capstone.py::test_alert PASSED                                [ 78%]
tests/test_capstone.py::test_redaction PASSED                            [ 81%]
tests/test_capstone.py::test_bad_corpus PASSED                           [ 84%]
tests/test_capstone.py::test_evaluation_rejects_wrong_citation PASSED    [ 86%]
tests/test_capstone.py::test_docker_contract PASSED                      [ 89%]
tests/test_capstone.py::test_readiness_failure PASSED                    [ 92%]
tests/test_capstone.py::test_partial_heading_refusal PASSED              [ 94%]
tests/test_capstone.py::test_unknown_tool PASSED                         [ 97%]
tests/test_capstone.py::test_request_deadline PASSED                     [100%]

============================= 38 passed in 2.04s ==============================
```
