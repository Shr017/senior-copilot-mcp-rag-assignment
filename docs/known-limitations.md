# Known Limitations and Future Improvements

## Known limitations

**Verification status**

- *Docker Compose has not been run on the development machine*, which has no
  Docker. The Dockerfile and Compose file were written against the documented
  behaviour of the base images, the same services were verified as local
  processes with `scripts/run_local.py` and `scripts/smoke_test.py`, and the CI
  job `compose` builds the stack and runs the smoke test on every push.
- *The OpenAI and Azure OpenAI adapters have not been exercised against a live
  endpoint.* They are tested against a stub transport (request shape, JSON
  parsing, error mapping). The language-model planner and synthesizer are
  tested with a scripted model. Offline mode is fully verified.
- *The Qdrant server mode is covered by the same client code as the embedded
  mode,* which is what the tests and local runs use. A live Qdrant server is
  first exercised by the Compose job in CI.
- *The GitHub back end is tested against a stub transport,* not against
  github.com. Without a token the local issue store is used.

**Planning**

- A plan is static. It cannot change course on what a step returns, beyond
  what bindings and `for_each` express. A model's invalid plan is corrected up
  to two times before planning; nothing is re-planned during execution.
- The rule-based planner recognises requests by keyword rules and extracts
  entities by pattern. Unusual phrasing can be classified as a document lookup
  or answered with a clarification. Asset names are found only when they end
  in an equipment number or are written as a plant tag.
- Offline answers are composed from fixed sentence patterns and quotations.
  They are accurate and cited, but not fluent, and they cannot weigh evidence
  the way a model can.

**Retrieval**

- Confidence thresholds are calibrated on this corpus and this embedding
  model. A different corpus or model needs recalibration.
- Term coverage is judged on the single best passage, so a query that lists
  several unrelated topics can be rated low although the results are right.
  The planner therefore builds focused queries.
- There is no cross-encoder reranker; reranking uses metadata only.
- The injection scanner is a set of regular expressions and can be evaded. It
  is one of six layers for that reason.
- Conflict detection covers one case: a superseded and a current revision of
  the same document retrieved together. A contradiction between two different
  current documents, or between a document and a tool result, is found only by
  the language-model synthesizer, not by the offline one.
- An embedded on-disk index can be opened by one process at a time. Running
  `python -m rag.ingestion` while the backend holds the index fails; use a
  Qdrant server (as Compose does) or stop the backend first.

**Security**

- The backend's HTTP interface has no user authentication or authorisation.
  Anyone who can reach it can ask questions and approve writes. It is meant to
  run behind an identity-aware proxy.
- Tokens are static shared secrets from the environment. There is no rotation
  and no per-user token.
- Spent approval nonces are held in the memory of each MCP server process, so
  a token is single-use per process. They are lost on restart; the short
  expiry of a token (60 seconds) bounds the window in which a restarted
  server, or a second replica, would accept a replay.
- An approved write is sent at most once. If the copilot cannot record the
  result, for example because it stops between sending the write and storing
  the outcome, the approval stays in the state `executing` and is never sent
  again; whether the write happened has to be checked in the target system.
  The write tools take no idempotency key.
- MCP servers trust the trace identifiers a client sends. They are used for
  correlation only, never for authorisation.

**Operations**

- Logs are structured, but there are no metrics and no distributed tracing
  back end. Correlation is by searching logs for a trace identifier.
- Each tool call opens a new MCP connection: three HTTP requests instead of
  one. That is noticeable only at high call rates.
- Steps run in rounds. A step that becomes ready while a slower step of the
  same round is still running waits for the round to end. Plans here are a
  handful of steps deep, so the cost is small; a scheduler that starts each
  step the moment its inputs exist would remove it.
- A server that could not be reached is not called again during the same run.
  The call that finds it down fails with `SERVER_UNAVAILABLE`; later steps
  that need the server fail at once with `TOOL_UNAVAILABLE`. The server is
  probed again before the next run.
- The run store and the maintenance database are single SQLite files, suitable
  for one backend instance.
- A run cannot be cancelled once started.
- The answer arrives when synthesis is complete; text is not streamed token
  by token. Step progress is streamed.

**Source system**

- The Alarm API is a simulator with generated data. Its analytics are computed
  from that data with simple, documented formulas. They are plausible, not
  validated against a real alarm management system.
- The response schemas of the API were designed for this project. The Postman
  collections specify requests and only the few response fields their scripts
  read.

## Future improvements

1. **Re-planning.** Let the planner see step results (never document text) and
   extend the plan, with a bounded number of rounds.
2. **User identity.** OIDC on the backend, the user's identity in approval
   tokens, and per-user permissions on tools.
3. **OpenTelemetry.** Export traces and metrics; propagate W3C `traceparent`
   in MCP metadata alongside the trace identifier.
4. **Evaluation set.** Questions with expected tools, expected documents and
   expected facts, scored in CI for retrieval recall and answer groundedness,
   so that prompt and threshold changes are measured.
5. **Reranking.** A cross-encoder over the fused candidates, and a learned
   confidence estimate in place of fixed thresholds.
6. **Conflict detection between sources.** Compare numeric limits in documents
   with setpoints from the asset metadata, and recommendations from the API
   with prohibitions in procedures.
7. **Connection reuse.** Keep one MCP session per server per run, with
   reconnection on failure.
8. **Streaming answers.** Stream synthesis tokens over the existing event
   stream.
9. **Shared nonce store.** Keep spent approval nonces in a shared store so
   that servers can be replicated.
10. **More source systems.** A historian for process values around an alarm,
    and a shift log, each as its own MCP server.
