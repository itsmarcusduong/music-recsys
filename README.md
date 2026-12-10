# music-recsys

Music recommendation, rebuilt so that its offline numbers can be trusted.

**Status:** v0.2.0 (M2: audit of the earlier project). Next: M3, real listening data and baselines.
No recommendation quality is claimed yet: M2 is an audit.

## Why a rebuild

An earlier [course project](https://github.com/itsmarcusduong/Music_Recommendation_System)
reported Precision@10 of about 99.6%. That figure does not measure recommendation quality: users
were simulated from favourite genres, and "relevant" was defined as "same genre as the query song",
while genre was also the most heavily weighted input feature. See
[docs/legacy_audit.md](docs/legacy_audit.md).

## Results

### M2: the earlier project's numbers do not measure recommendation quality
The published values were reproduced exactly, then each audit finding was measured
([report](docs/reports/v0.2.0.md), [results file](results/m2_legacy_audit.json); 95% bootstrap CIs):

| Check | Result |
|---|---|
| Precision@10 as published (V0, substring genre rule) | 0.9966 [0.9941, 0.9987] |
| Same, genre removed from the input features (V2) | 0.1531 [0.1397, 0.1663] |
| Same, 10 random tracks (R) | 0.0103 [0.0083, 0.0125] |
| RMSE as published (C0) | 0.9474 [0.8864, 1.0078] |
| RMSE of predicting the training mean (B1) | 0.8977 [0.8285, 0.9616] |
| ΔRMSE published - training mean | +0.0497 [+0.0211, +0.0790] |

Precision@10 counts recommendations of the query song's genre while genre is an input feature; the
rating model is worse than a constant even with its test ratings leaked into training. Both numbers
are withdrawn. Real data starts in M3.

## Data

From M3: [Yambda-50M](https://huggingface.co/datasets/yandex/yambda), real timestamped listening
events from 10,000 anonymised users ([ADR-0003](docs/decisions/ADR-0003-dataset-yambda.md)).

## Plan

Milestones and their done criteria are in [PLAN.md](PLAN.md).

## Quick start

```bash
pip install -e ".[dev,legacy,yambda]"
ruff check . && ruff format --check . && pytest
```

`.[legacy]` installs what the M2 reproduction needs; `.[yambda]` reads the M3 dataset and
runs its baselines (`scripts/run_m3_baselines.py`, also executed by `eval`). The M2 run itself
(`python scripts/run_m2_legacy.py`) is executed by the `eval` workflow and downloads the old
project's CSV files at a pinned commit, checking their SHA-256.

## Project layout

| Path | Content |
|---|---|
| `src/music_recsys/` | library code |
| `scripts/` | experiment scripts (`run_m2_legacy.py`, `probe_yambda.py`, `run_m3_baselines.py`) and release helpers |
| `results/` | results files, written only by the `eval` workflow |
| `tests/` | unit tests, including README checks |
| `docs/` | audit, decisions (ADR), protocols, milestone reports |

## License

Code: [MIT](LICENSE). Datasets keep their own licenses and are never committed.
