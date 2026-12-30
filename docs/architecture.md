# Capstone service architecture

## Components

```mermaid
flowchart LR
 B[Browser / clients] --> H[FastAPI HTTP boundary]
 M[MCP stdio] --> A[Agent service]
 H --> A
 A --> L[LangChain chat model]
 L --> A
 A --> T[Registered LC tools]
 T --> R[CorpusRetriever]
 T --> C[Bounded arithmetic AST]
 R --> D[JSON corpus]
 A --> V[Strict decision and provenance validation]
 V --> H
 A --> O[Correlated trace and metrics]
 O --> P[Prometheus scrape and alert]
```

HTTP accepts bounded JSON and validates the question. MCP uses the same service and chain-level limits; HTTP-only IP/body checks do not apply to stdio. Model binding exposes search_docs and calculator. The model requests tools through AIMessage.tool_calls; results are inserted as ToolMessage. The loop counts each model or tool attempt against six hops. The search tool invokes a real LangChain BaseRetriever with request correlation within the tool span. The retriever ranks heading matches; evidence is never fabricated. The calculator validates AST nodes and ranges and only accepts arithmetic present in the question. The model's final JSON selects evidence and calculation; validation rejects unknown IDs and assembles the final Pydantic Answer.

SSE emits step events as they occur, then BPE-token deltas of the validated final answer, then done containing the complete output. This is safe buffered-answer streaming, not unvalidated provider-token passthrough. Cancel closes the worker where possible; the preceding tool/model metrics remain observable. An SSE error is represented by a terminal event after HTTP headers are committed.

## Operational contract

Liveness is process status. Readiness checks writable trace storage, tokenizer, loaded corpus and live provider model availability when configured. Run a single process for the demo: rate limits, histograms and alert state are in memory. Correlation is a generated UUID; raw prompts, exceptions, tool arguments and outputs are not written to trace files. Request errors raise a fixed code. LangSmith tracing is disabled. Metrics use fixed step/outcome label values and an error threshold of 25% with a 4-request minimum over the last 20 outcomes. Test faults exercise the actual service, rather than directly setting counters.

Container builds use the pinned Python digest, pinned direct requirements, preloaded tokenizer and non-root runtime. SIGTERM initiates graceful shutdown. For production: enforce authentication, HTTPS, proxy trust, shared telemetry/rate limiting and a reviewed transitive lock; protect logs; replace sample corpus and evaluate retrieval recall with a broader held-out corpus. The demo only binds localhost; no external deployment is assumed.

## Test strategy

Unit/HTTP tests cover success, refusals, citations, invalid schema, SSE terminal behaviour, bad output, invalid arithmetic, rate/size limits, retry, timeout, step and token limits, privacy and alert behaviour. The 30-case evaluation exercises supported facts, arithmetic, mixed tool use and unsupported requests; local and live reports are distinct. Container verifier records real Docker build, UID, health/readiness, HTTP and stream responses and graceful shutdown.
