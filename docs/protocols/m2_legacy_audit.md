# Protocol M2: reproduce and audit the earlier course project (issue #2)

Written and merged before the run (ADR-0001). Not to be changed after results exist.

## Question
Do the published numbers of the earlier project (Precision@10 about 99.6%, RMSE 0.94) measure
recommendation quality? Each finding of [the audit](../legacy_audit.md) is turned into a measurement.

## Disclosure
An exploratory script was run on 2026-12-11 before this protocol was written (numbers recorded in
the author's notes, not in this repository). It suggested the outcomes below. This protocol therefore
fixes what is reported, not hypotheses chosen blind. All variants are reported, whatever they show.

## Data (held fixed)
The three CSV files exported by the notebook, read at runtime from the old repository at commit
`fb0a5f8dd8b75f97e5d65aea2431c4bf831f408d` (never committed here). The script stops if a SHA-256
differs:

| File | Rows | SHA-256 |
|---|---|---|
| `data/spotify_tracks_final.csv` | 79,921 | `d9e91e68b1e9311ee31592487f8fac78459248470402958419ad1179cf91a8d3` |
| `data/spotify_features_normalized.csv` | 79,921 | `70dbff1a97908d95a025ef2cb2ae2bb5bea0249535804ff8ebddf7990c6a3c38` |
| `data/user_interactions.csv` | 9,110 | `5e1bb83b8b929eef43576ae3d6bbf70f38107e8142ea33832e472954b20f1c15` |

Tracks come from the Spotify Tracks Dataset (`maharshipandya`, card license field `bsd`, read
2026-12-11); ratings are simulated by the notebook (200 users).

## Reproduction gate
The script re-implements the notebook's cells 3, 6 and 7 (version 3) without changes of logic:
content kNN on 7 scaled audio features + TF-IDF(genre) x 5, item-based CF kNN on the user-item
matrix, hybrid score with alpha = 0.85, 1,000 query songs sampled with `random_state=42`, and the
RMSE loop on a 20% sample with `random_state=42`. It must reproduce the notebook's printed values
within 5e-5: Precision@10 0.9966, Recall@10 0.0131, RMSE 0.9474, MAE 0.5132. Otherwise the run stops
with status FAILED and nothing else is reported.

## Measurements

### A. Ranking: does Precision@10 depend on genre being an input?
Same 1,000 queries, same hybrid (alpha = 0.85, CF unchanged); only the content features change:

| ID | Content features |
|---|---|
| V0 | audio + genre x 5 (published) |
| V1 | audio + genre x 1 |
| V2 | audio only (genre removed) |
| V3 | genre only |
| R | none: 10 tracks drawn uniformly at random (seed 0), query excluded |

Each is scored with two relevance rules: `fuzzy` (the notebook's substring rule) and `exact` (same
genre string). Reported: mean Precision@10 with a 95% bootstrap CI over queries, and paired
differences V1, V2, V3, R minus V0. The finding "the metric reads back an input" is supported if V2
minus V0 has a CI below 0 under both rules.

### B. Substring matching
Fuzzy minus exact Precision@10 for V0 (paired CI), and the number of distinct genre pairs that the
fuzzy rule counts as equal although the strings differ.

### C. RMSE
On the notebook's test rows (n = 1,822):
- C0 published loop (reproduction gate);
- the share of test ratings present in the matrix the model was fitted on;
- the number of rows where the prediction is set to the true rating, and RMSE without them;
- C1 leakage-free: user-item matrix and neighbour ratings from the other 80% only; when no
  prediction is possible, predict the training mean (never the truth); coverage reported;
- baselines fitted on the other 80% only: B1 global mean, B2 user mean (global mean if unseen).
Reported: RMSE and MAE with 95% bootstrap CIs over test rows; paired RMSE differences C0 minus B1
and C1 minus B1. The finding "no better than a constant" is supported if C1 minus B1 has a CI that
does not lie below 0.

### D. Simulated users (descriptive)
Users, ratings, rating counts, low ratings per user, genres per user, share of a user's 4-5 ratings
inside their three most frequent genres.

## Not reproducible
"Precision@10 about 4.2% before the index fix" and RMSE 0.9415 (CV and course report) have no
surviving code or output; they are reported as not reproducible, not measured.

## Statistics
Bootstrap: 2,000 resamples, seed 0, percentile 95% intervals; paired resampling for differences.

## Output
`results/m2_legacy_audit.json` (code commit, Python and library versions, data hashes, run id),
produced only by the `eval` workflow on GitHub Actions. Report tables are generated from it by script.
