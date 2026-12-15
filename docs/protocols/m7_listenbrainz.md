# Protocol M7: replicate the M4 result on ListenBrainz (issue #36)

Written and merged before any model is fitted on ListenBrainz (ADR-0001, ADR-0006). Not to be
changed after results exist.

## Question
On other listeners (ListenBrainz), does 30-day item kNN (K50-30d, adopted in ADR-0004 on Yambda)
also beat 7-day popularity (P-7d) at recommending new tracks for the next day?

This is a replication of one pre-specified comparison, not a new model search. Yambda stays the
primary evaluation; nothing here changes its results or the served Yambda model.

## Data (held fixed)
- ListenBrainz full spark dump 2789 (2026-11-15),
  `listenbrainz-spark-dump-2789-20261115-000003-full.tar` under
  https://data.metabrainz.org/pub/musicbrainz/listenbrainz/fullexport/ , licence CC0 1.0
  (`COPYING` in the archive; [ADR-0006](../decisions/ADR-0006-second-dataset-listenbrainz.md)).
- **Slice:** the archive from byte offset 254,376,861,184 to its end (archive size 262,961,530,880
  bytes), i.e. the 49 Parquet files `1521.parquet` to `1569.parquet` read by the probe
  ([results/m7_data_probe.json](../../results/m7_data_probe.json), Actions run 49398492077).
- Columns used: `listened_at`, `user_id`, `recording_mbid`, `recording_msid`. Titles and artist
  names are not used for modelling.

## Data gate
The script must read 49 Parquet files and 105,658,444 rows, with first and last `listened_at`
2026-08-31T17:37:43Z and 2026-11-15T00:00:00Z (the probe). Otherwise status FAILED and no model is
fitted.

## Definitions forced by the data (differences from M3/M4)
- **Item key:** `recording_mbid` when present, else `recording_msid` [DECISION: 78.9% of listens
  have an MBID; the MSID keeps the rest instead of dropping a fifth of the data. Two MSIDs of one
  song stay two items, which can only make the task harder for every candidate alike.]
- **Positive event:** every listen. ListenBrainz has no played ratio, so Yambda's rule (played at
  least 50%) cannot be copied. Exact duplicates (same user, item and `listened_at`) are counted once;
  their number is reported.
- **Time unit:** seconds since 1970 (`listened_at`), so the M3 split arithmetic applies unchanged.

## Held fixed (from M3/M4)
Split with `T = 1,794,700,800` (2026-11-15T00:00:00Z, the last listen): test window
`(T - 86,400, T]`, 30-minute gaps, validation the day before, exactly as
[m3_baselines.md](m3_baselines.md). Primary task "new", evaluated users, exclusion of training
positives, the 50,000-item catalog (most positives in the training part), popularity tie-break,
metrics (NDCG@10, Recall@10, Recall@100, Coverage@10), 2,000 paired bootstrap resamples of users,
seed 0. Candidate definitions as in [m4_recency.md](m4_recency.md) and M3, code unchanged.

Listens submitted after the dump with an earlier `listened_at` are missing, which thins the last
days; this applies to every candidate alike and is reported as a limitation.

## Candidates
| ID | Role |
|---|---|
| P-7d | reference (the Yambda M3 choice) |
| K50-30d | the Yambda M4 choice, compared in the confirmatory test |
| P-all, P-1d, K50, A64-30d | context on validation only (exploratory), never run on the test window |

## Confirmatory comparison (test window, run once)
P-7d and K50-30d are refitted on "train for test" and scored on the test window. **Replicated** if
the paired ΔNDCG@10 (K50-30d minus P-7d) has a 95% CI above 0; **not replicated** if the CI
contains 0; **reversed** if it is below 0. The outcome is reported as is, whatever it is; no other
candidate is run on the test window.

## Validation (reported before the test is read)
All six candidates on the validation window, with paired differences against P-7d. Validation does
not gate the test: the comparison was fixed by the Yambda result, so the test runs whatever
validation shows.

## Reported
Data gate, duplicates removed, users, items, catalog share of training listens and of targets, both
windows' statistics, validation for all candidates, the test comparison, environment.

## Budget and fallback
One `eval` job, 60 minutes, same runner. If it does not finish in time, the catalog becomes 20,000
items for every candidate (decided here, before any result).
