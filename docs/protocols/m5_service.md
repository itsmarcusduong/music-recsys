# Protocol M5: serving the adopted model (issue #24)

Written and merged before any measurement (ADR-0001). Not to be changed after results exist.

## Question
Does the service return exactly the model adopted in
[ADR-0004](../decisions/ADR-0004-adopt-recent-item-knn.md), and is it fast enough for an interactive
request?

## What is served
Item kNN (cosine, K = 50) built from the last 30 days of positive listens, 50,000-item catalog,
tie-break by whole-period popularity, training positives excluded. A known user without listens in
the last 30 days has an empty profile, so, as in the M4 evaluation, the list follows whole-period
popularity with seen tracks excluded (flagged `fallback: true`). Users unknown to the model and
anonymous requests without any catalog track get the 7-day popularity list (M3 choice), also
flagged.

Amendment 1 (2026-12-11, before any measurement): the first version gave known users without recent
listens the 7-day popularity list. That is not the model evaluated in M4 and would have failed the
parity gate by construction; corrected here.

## Parity gate
The serving code (numpy only, no scipy) is built on "train for test" of the M3 split and scored on the
test window through its own `recommend` function. Its NDCG@10 must equal the M4 test value of K50-30d
(0.023900186, [results/m4_recency.json](../../results/m4_recency.json)) within 5e-5. Otherwise the
run stops with status FAILED. This is not a new test of model quality: it checks that the service
implements the adopted model.

## Production artifact
Built on every event up to the last timestamp (no held-out part), as a deployed model would be.
Reported: build time, file size, load time, peak memory.

## Latency (budget fixed here)
In-process FastAPI `TestClient` on the GitHub Actions runner, after 50 warm-up requests:
1,000 requests for known users drawn with seed 0 and 200 requests with a list of 20 recent tracks.
Budget: p95 at most 100 ms per request for both. Reported: p50, p95, p99. The network and the
container add latency that this does not measure.

## Not measured
Throughput under concurrency; quality on users or days other than the M3 test day.
