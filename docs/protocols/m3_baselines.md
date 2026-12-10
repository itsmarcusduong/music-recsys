# Protocol M3: baselines on real listening data (issue #12)

Written and merged before the run (ADR-0001). Not to be changed after results exist.

## Question
On real, timestamped listening data, which simple recommender best predicts the next day's
listening, and by how much does it beat popularity?

## Data (held fixed)
- [Yambda](https://huggingface.co/datasets/yandex/yambda) `flat/50m/listens.parquet`, revision
  `4dcfdd370180347ac75f6ece07d76cac196e3da4` ([ADR-0003](../decisions/ADR-0003-dataset-yambda.md)).
- Facts from the probe ([results/m3_data_probe.json](../../results/m3_data_probe.json), Actions run
  48646009936): 46,467,212 listens, 9,238 users, 877,168 items; timestamps are seconds at
  5-second resolution, from 0 to 26,000,000 (300.9 days); 63.4% of listens have
  `played_ratio_pct` >= 50; peak memory 2.5 GB of 16 GB.
- **Positive event:** a listen with `played_ratio_pct >= 50`, organic or not. Likes, dislikes and
  `is_organic` are not used in M3.

## Split (global temporal, following the paper's 300 days / 30 minutes / 1 day scheme)
With `T = 26,000,000` (largest timestamp):

| Part | Timestamps (seconds) |
|---|---|
| test window | `T - 86,400 < t <= T` |
| train for test | `t <= T - 86,400 - 1,800` |
| validation window | `T - 2 x 86,400 - 1,800 < t <= T - 86,400 - 1,800` |
| train for validation | `t <= T - 2 x 86,400 - 2 x 1,800` |

The 30-minute gaps are discarded. Validation selects; test is run once.

## Tasks
- **Primary, "new":** targets are the items a user listens to positively in the window and never
  listened to positively in the training part; recommendations exclude the user's training
  positives.
- **Secondary, "all"** (reported, never used for selection): targets are all items listened to
  positively in the window; no exclusion.

Evaluated users: at least one target in the window and at least one positive in the training part.

## Catalog
The 50,000 items with most positives in the training part. Every model recommends only from it.
Targets outside it count as misses; the share of targets inside it (the ceiling) is reported.

## Candidates
| ID | Model | Setting varied |
|---|---|---|
| P-all | popularity: positives over the whole training part | - |
| P-7d | popularity: positives over its last 7 days | window |
| K50, K200 | item kNN: cosine on the binary user x item matrix, top-K neighbours per item; a user's score for an item is the sum of its similarities to the user's training positives | K |
| A64, A128 | implicit ALS (`implicit==0.7.3`, CPU): confidence = number of positive listens, regularization 0.01, 15 iterations, seed 0 | factors |

## Metrics
Per user, then averaged: NDCG@10 (binary relevance; ideal DCG over min(targets, 10)), Recall@10 and
Recall@100 (hits / number of targets). Also catalog coverage of the top 10 lists. 95% CIs: 2,000
bootstrap resamples of users, seed 0, paired for differences.

## Reproduction gate
The script must read 46,467,212 listens and a largest timestamp of 26,000,000 (the probe). Otherwise
it stops with status FAILED.

## Selection (validation, primary task)
Let B be the candidate with the highest NDCG@10. Selected: the simplest candidate whose paired
ΔNDCG@10 against B has a 95% CI containing 0, in the order P-all, P-7d, K50, K200, A64, A128.

## Test (run once)
The selected candidate and the reference P-7d (P-all if P-7d is selected) are refitted on "train for
test" and scored on the test window: all metrics, paired differences against the reference. The
"all" task is reported for the same two and for H (each user's most listened training items) as
exploratory.

## Budget and fallback
One `eval` job, 60 minutes. If the run does not finish in time, the catalog becomes 20,000 items for
every candidate (decided here, before any result).
