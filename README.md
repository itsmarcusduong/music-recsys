# music-recsys

Music recommendation, rebuilt so that its offline numbers can be trusted.

**Status:** unreleased; M1 (scaffold) in progress. Next: M2, reproduce and audit the earlier course project.
No recommendation results of this repository are published yet.

## Why a rebuild

An earlier [course project](https://github.com/itsmarcusduong/Music_Recommendation_System)
reported Precision@10 of about 99.6%. That figure does not measure recommendation quality: users
were simulated from favourite genres, and "relevant" was defined as "same genre as the query song",
while genre was also the most heavily weighted input feature. See
[docs/legacy_audit.md](docs/legacy_audit.md).

## Plan

Milestones and their done criteria are in [PLAN.md](PLAN.md).

## Quick start

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check . && pytest
```

## Project layout

| Path | Content |
|---|---|
| `src/music_recsys/` | library code |
| `scripts/` | release helpers (experiment scripts from M2) |
| `tests/` | unit tests, including README checks |
| `docs/` | audit, decisions (ADR), protocols, milestone reports |

## License

Code: [MIT](LICENSE). Datasets keep their own licenses and are never committed.
