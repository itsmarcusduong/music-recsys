# Protocol M4: recency-aware candidates (issue #19)

Written and merged before the run (ADR-0001). Not to be changed after results exist.

## Question
Does any recency-aware variant beat the M3 choice, 7-day popularity (P-7d), at recommending new
tracks for the next day?

## Evidence used to choose the candidates
[results/m4_data_check.json](../../results/m4_data_check.json) (training part and validation window
only; the test window was not read): only 4.2% of the validation "new" targets are tracks never seen
in training and 3.0% first appeared in the last 7 days; the median target track is 292 days old. The
M3 recency effect is therefore not about new releases [INFERENCE: it is about which existing tracks
are being played now]. 67% of window user-track pairs are repeats (outside this task).

## Held fixed (from M3)
Data, positives, split, "new" task, evaluated users, 50,000-item catalog, exclusion of training
positives, popularity tie-break, metrics and bootstrap: [m3_baselines.md](m3_baselines.md).

## Reproduction gate
The script first recomputes M3 validation NDCG@10 for P-7d (0.012946617) and A64 (0.012389079)
from [results/m3_baselines.json](../../results/m3_baselines.json); both must match within 5e-5,
otherwise the run stops with status FAILED.

## Candidates (each changes one factor of P-7d or of the M3 A64 / K50)
| ID | Changed from | Change |
|---|---|---|
| P-7d | - | reference (M3 choice) |
| P-1d | P-7d | popularity window 1 day |
| P-3d | P-7d | popularity window 3 days |
| A64-log | A64 | confidence = log(1 + count) |
| A64-30d | A64 | trained on the last 30 days of the training part only |
| A64-decay | A64 | confidence = sum over positive listens of 0.5^(age in days / 7), age measured from the end of the training part |
| K50-30d | K50 | neighbours and user profiles from the last 30 days only |

Users without any positive in the last 30 days get an all-zero profile in the 30-day variants; their
lists then follow the tie-break (whole-period popularity).

## Selection (validation)
Eligible: candidates whose paired ΔNDCG@10 against P-7d has a 95% CI above 0. Selected: the eligible
candidate with the highest NDCG@10. If none is eligible, P-7d stays and the test window is not run
again (its M3 test result stands).

## Decision (test, run once, only if a candidate is selected)
The selected candidate and P-7d are refitted on "train for test". Adopt it (ADR) if the paired
ΔNDCG@10 against P-7d has a 95% CI above 0; otherwise P-7d stays.

## Reported
Validation, all candidates: NDCG@10, Recall@10, Recall@100, Coverage@10, paired Δ vs P-7d.
Recall@100 and coverage are reported, never used to select.

## Budget
One `eval` job, 60 minutes, same runner as M3.
