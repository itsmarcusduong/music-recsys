# ADR-0004: Adopt item kNN on the last 30 days

Status: Accepted (2026-12-11).

## Context
M3 selected 7-day popularity: item kNN and ALS trained on all 300 days only tied with it. A data check
showed that the next day's new tracks are mostly old tracks (median age 292 days), so recency of the
user's interest, not of the catalogue, was the open question. M4 tested six recency-aware variants
under [m4_recency.md](../protocols/m4_recency.md).

## Decision
Recommend new tracks with item kNN (cosine, K = 50) whose neighbours and user profiles use only the
last 30 days of positive listens, with whole-period popularity as tie-break. On the test day (run
once) NDCG@10 is 0.0239 against 0.0122 for 7-day popularity, paired Δ +0.0117 [+0.0087, +0.0148]
([results/m4_recency.json](../../results/m4_recency.json), Actions run 48652584532).

## Consequences
- The service (M5) serves this model; its neighbours must be rebuilt as the 30-day window moves.
- ALS on the last 30 days and ALS with a 7-day half-life were statistically tied with it on
  validation; kNN was chosen by the pre-set rule (highest mean), not because it is clearly better.
- Repeat listening (two thirds of next-day pairs) is outside this decision.
