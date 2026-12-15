# Model card: music-recsys item kNN (last 30 days)

## Model
- **Task:** recommend tracks a listener has not played before, for the next day.
- **Method:** item-based kNN, cosine similarity on the binary user x track matrix of the last 30 days
  of positive listens (at least 50% played), 50 neighbours per track, 50,000 most played tracks.
  A user's score for a track is the sum of its similarities to the tracks they played in those
  30 days; tracks they ever played are excluded; ties follow whole-period popularity.
- **Decision record:** [ADR-0004](decisions/ADR-0004-adopt-recent-item-knn.md).
- **Code:** `music_recsys.serving` (scoring, numpy only), `music_recsys.artifact` (build),
  `music_recsys.api` (FastAPI).

## Data
[Yambda-50M](https://huggingface.co/datasets/yandex/yambda) listens, revision `4dcfdd3`
([ADR-0003](decisions/ADR-0003-dataset-yambda.md)): about 9,200 anonymised users of Yandex Music,
300 days. The dataset card gives the license field `apache-2.0` and says the data is published for
scientific and research purposes; this model is a research and portfolio demonstration.
Track ids are anonymised: the service returns ids, not titles.

## Evaluation
Global temporal split: the last day is the test day, run once
([M4 report](reports/v0.4.0.md), [results/m4_recency.json](../results/m4_recency.json)):
NDCG@10 0.0239 against
0.0122 for 7-day popularity (Δ
+0.0117, 95% CI
[+0.0087,
+0.0148]), Recall@100
0.1019.

The served code reproduces that number exactly ([results/m5_service.json](../results/m5_service.json)):

| Check | Value |
|---|---|
| M4 test NDCG@10 of K50-30d | 0.023900186 |
| Same day scored through the serving code | 0.023900186 |
| Users scored (with fallback) | 3,539 (37) |
| Gate (tolerance 5e-05) | passed |

## Serving

| Measure | Value |
|---|---|
| Model file | 26.3 MiB, 9,209 users, 50,000 tracks |
| Build time / load time | 234 s / 0.18 s |
| Known user, k = 10 (n = 1000) | p50 2.6 ms, p95 4.4 ms, p99 5.5 ms |
| Session with 20 tracks (n = 200) | p50 2.2 ms, p95 2.4 ms, p99 2.5 ms |
| Known users answered by a fallback | 4.8% |
| Budget p95 <= 100 ms | met |

Latency is measured in-process with FastAPI's test client on a 4-CPU GitHub runner; the network and
the container add to it. Concurrency is not measured.

## ListenBrainz variant (M7)
The same model code, trained on the most recent 75 days of ListenBrainz listens (CC0; dump 2789,
2026-08-31 to 2026-11-15; [ADR-0006](decisions/ADR-0006-second-dataset-listenbrainz.md)), catalog
20,000 tracks. On its test day it beats 7-day popularity, as on Yambda
([results/m7_listenbrainz.json](../results/m7_listenbrainz.json)). The served file adds titles,
artists and Spotify track ids taken from ListenBrainz listens
([results/m7_service.json](../results/m7_service.json)); links were not checked track by track.
It is a demo option; the default model stays the Yambda one.

## Fallbacks
- Unknown users and sessions without any known track: 7-day popularity.
- Known users without listens in the last 30 days: whole-period popularity without their tracks.
Every response says whether a fallback was used.

## Use in the web player (M8)
Accounts and feedback in the web player ([ADR-0007](decisions/ADR-0007-product-features.md)) only
choose the profile passed to this model and the tracks it must exclude; scores, neighbours and the
ranking rule are unchanged. Whether feedback improves recommendations is not measured, and nothing
stored by the app is used to train or evaluate the model.

## Limitations
- Quality was measured on one day; differences below about 0.003 NDCG@10 are not resolved.
- Only new tracks are recommended; most real listening is repeats (two thirds of next-day pairs).
- The 30-day window was not tuned; the neighbours must be rebuilt as the window moves.
- One third of a day's new tracks lie outside the 50,000-track catalog and can never be recommended.
- No fairness or popularity-bias analysis was done.

## Reproduce
Run the `eval` workflow with job `m5-service`: it rebuilds the model file, checks parity and measures
latency. The file is uploaded as a workflow artifact and is never committed.
