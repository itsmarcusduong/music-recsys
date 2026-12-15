# Plan

Milestones follow technical results, not dates. Done criteria are fixed before the work starts.

| Milestone | Release | Done when |
|---|---|---|
| M1 Scaffold (done) | v0.1.0 | CI green on `main`; audit and plan merged; release workflow created the tag |
| M2 Reproduce and audit (done) | v0.2.0 | a script reproduces the published Precision@10 and RMSE; genre-only, audio-only and constant-rating baselines saved to `results/`; report written |
| M3 Real data and baselines (done) | v0.3.0 | data decision (ADR) with license checked at the source; time-based split with leakage checks; popularity, item-kNN and ALS; recall@k and NDCG@k with per-user bootstrap CIs; test run once |
| M4 Better model (done) | v0.4.0 | protocol merged before running; one change per variant; adopted only if the CI of the gain over the M3 choice excludes zero |
| M5 Service (done) | v1.0.0 | FastAPI endpoint, Docker image, measured latency, model card |
| M6 Web demo (done) | v1.1.0 | web player served by the API ([ADR-0005](docs/decisions/ADR-0005-web-demo.md)); browse endpoints tested; no new model or number |
| M7 Second dataset (done) | v1.1.0 | ListenBrainz probe and licence ([ADR-0006](docs/decisions/ADR-0006-second-dataset-listenbrainz.md)); protocol merged before running; the M4 comparison run once on its test day; served artifact with titles and Spotify links passes a parity gate |
| M8 Product features (done) | v1.2.0 | accounts with hashed passwords, guest mode, onboarding, feedback rules, charts, search and reasons in the web player ([ADR-0007](docs/decisions/ADR-0007-product-features.md)); model and numbers unchanged; tests against hand-computed values and a browser check |

Data for M3: Yambda-50M ([ADR-0003](docs/decisions/ADR-0003-dataset-yambda.md)).
Model adopted in M4: item kNN on the last 30 days ([ADR-0004](docs/decisions/ADR-0004-adopt-recent-item-knn.md)).
