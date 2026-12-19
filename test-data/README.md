# Test data

Recorded output of the running system, kept as evidence and as examples.
Nothing here is read by the automated tests, which build their own fixtures.

| File | Content |
|---|---|
| `acceptance-run.json` | The stored record of one run of the acceptance scenario in offline mode: plan, step trace with arguments and outputs, evidence, answer. As returned by `GET /api/runs/{id}` |
| `acceptance-run-events.txt` | The server-sent event stream of the same run, as the GUI receives it from `POST /api/chat` |
| `retrieval-examples.json` | Full retrieval results for four queries with the `bge-small-en-v1.5` embedder: an in-domain query, a KPI query, a query that hits the poisoned bulletin (one quarantined passage), and an out-of-domain query (confidence `none`) |

The reference requests of the Alarm API are the Postman collections in
`postman/`.
