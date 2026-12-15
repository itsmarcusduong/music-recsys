# Changelog

All notable changes to this project. Format: [Keep a Changelog](https://keepachangelog.com/);
versions follow SemVer.

## [Unreleased]

## [1.2.0] - 2026-12-16

### Added
- M8 product features in the web player (#46, [ADR-0007](docs/decisions/ADR-0007-product-features.md)):
  local accounts (`music_recsys.accounts`, SQLite at `MUSIC_RECSYS_DB`, scrypt password hashes,
  `HttpOnly` session cookie) with guest mode; onboarding by artist; like, "not interested" and skip
  feedback that sets the model's input profile and exclusions; charts, accent-insensitive search
  and artist pages (`music_recsys.browse`); "Because you listened to X" reasons
  (`KnnArtifact.explain`); "About the model" dialog replacing the kNN wording on the main screens.
- Endpoints `/charts`, `/search`, `/artists`, `/artist`, `/auth/*`, `/me`, `/me/library`,
  `/me/events`, `/me/recommendations`; recommendation items carry `because_id` and `because_title`.
- `scripts/make_demo_artifact.py --titles` for screenshots with invented names.
- One-click web demo (#48): `start_demo.bat` (Windows) and `start_demo.sh` create `.venv` once and
  run `scripts/demo.py`, which picks the model in `models/`, finds a free port from 8010, keeps
  accounts in `data/app.db` and opens the browser.

### Changed
- `KnnArtifact.recommend_items` takes extra tracks to exclude; scores and order are unchanged.

### Fixed
- Web player (#44): the Spotify embed could stay silent in browsers that block its iframe or
  autoplay (reported in Cốc Cốc). Creating the embed now times out after 8 s and falls back to the
  illustrative clip; if playback has not started 6 s after `play()`, the now-playing card says so
  and offers "Use illustrative audio"; linked tracks always show an "Open in Spotify" link.

## [1.1.0] - 2026-12-15

### Added
- Milestone report [docs/reports/v1.1.0.md](docs/reports/v1.1.0.md).
- M6 web player demo (#30): `GET /` serves a dark web player (plain HTML, CSS, JavaScript inside the
  package) over the existing API; illustrative synthesized audio because Yambda has no audio
  (ADR-0005). Read-only endpoints `GET /popular`, `GET /users/sample`, `GET /users/{id}/history`.
  The CI Docker smoke test also requests the page.
- M7 probe (#33): `music_recsys.listenbrainz` (listen statistics, Spotify links, streamed tar and
  Parquet readers), `scripts/probe_listenbrainz.py`, eval job `m7-probe`, extra `.[listenbrainz]`,
  ADR-0006 accepted: the last 8 GiB of the ListenBrainz spark dump 2789 (105.7 M listens, 53,645
  users, 2026-08-31 to 2026-11-15) read by HTTP range; licence CC0 checked in the archives
  (`results/m7_data_probe.json`, Actions run 49398492077).
- M7 protocol (#36): replicate K50-30d vs P-7d on the pinned ListenBrainz slice, test run once,
  three pre-stated outcomes. M7 runner (#38): `read_spark_listens` (MBID-else-MSID item key, dense
  ids), `drop_exact_duplicates`, `scripts/run_m7_replication.py` reusing the M3/M4 code, eval job
  `m7-replication`.
- M7 result (#38, `results/m7_listenbrainz.json`, Actions run 49489827793): on the ListenBrainz test
  day K50-30d 0.0121 vs P-7d 0.0004 NDCG@10, Δ +0.0118 [+0.0109, +0.0126]: **replicated**. Catalog
  20,000 items after the first run (49480863138) exceeded the 60-minute budget, as the protocol
  prescribes.
- M7 service (#40, protocol #41, `results/m7_service.json`, Actions run 49544420723): ListenBrainz
  artifact with titles, artists and Spotify track ids (91.0% of 20,000 catalog tracks linked);
  parity with the M7 test NDCG@10 exact (0.012116062); p95 2.5 ms. API `Item.title/artist/spotify_id`,
  `GET /items/{id}`; web player embeds Spotify for linked tracks, illustrative clip otherwise. A first
  run (49528754487) ran out of memory; the fix frees raw arrays and keys MSIDs as int64.

## [1.0.0] - 2026-12-11

### Added
- M5 service (#24): numpy-only serving code (`music_recsys.serving`), FastAPI app
  (`music_recsys.api`), artifact builder, Dockerfile, CI job that builds the image and smoke-tests
  it, `scripts/run_m5_service.py` (parity gate, production artifact, latency).
- M5 results (`results/m5_service.json`, Actions run 48657814410): parity gate passed exactly;
  p95 latency 4.4 ms (known user) and 2.4 ms (session); model card `docs/MODEL_CARD.md`.

### Fixed
- `build_phase` failed on an empty window (no evaluated users); found by the serving tests.

## [0.4.0] - 2026-12-11

### Added
- M4 data check (#17): age of the validation window's new targets and share of repeat listens
  (`music_recsys.analysis`, `scripts/check_m4_data.py`).
- M4 code (#19): time-filtered and time-decayed training matrices (`weighted_train`),
  `scripts/run_m4_recency.py` with a reproduction gate on the M3 validation numbers.
- M4 results (`results/m4_recency.json`, Actions run 48652584532), report and ADR-0004: item kNN on
  the last 30 days adopted; test NDCG@10 0.0239 vs 0.0122 for 7-day popularity
  (Δ +0.0117 [+0.0087, +0.0148]). `scripts/report_m4.py` generates the tables.

## [0.3.0] - 2026-12-11

### Added
- `scripts/probe_yambda.py`: measures whether Yambda-50M fits the Actions runner (#9).

### Fixed
- Yambda timestamps are seconds (5-second resolution), not 5-second units; day counts were 5x too
  coarse in the first probe run (#9).
- `eval` workflow runs a job chosen by input or by the `results/<job>` branch name.
- M3 code (#12): temporal split (`music_recsys.temporal`), popularity, item kNN and implicit ALS
  (`music_recsys.models`), NDCG@10 and recall@k with hand-computed tests, `scripts/run_m3_baselines.py`.
- M3 results (`results/m3_baselines.json`, Actions run 48647944523) and report: 7-day popularity
  selected (validation NDCG@10 0.0129; kNN and ALS tie); test NDCG@10 0.0122 vs 0.0052 for
  whole-period popularity. `scripts/report_m3.py` generates the tables.

## [0.2.0] - 2026-12-11

### Added
- Metrics with bootstrap CIs (`music_recsys.metrics`), tested against hand-computed values.
- Faithful re-implementation of the earlier project's model and evaluation (`music_recsys.legacy`).
- `scripts/run_m2_legacy.py` and the `eval` workflow (M2 protocol, #2).
- M2 results (`results/m2_legacy_audit.json`, Actions run 48643054607) and report: published
  Precision@10 0.9966 drops to 0.1531 without genre as input; published RMSE 0.9474 is worse than
  predicting the training mean (0.8977). `scripts/report_m2.py` generates the tables.

## [0.1.0] - 2026-12-11

### Added
- Project scaffold: package, CI (Python 3.10 and 3.12), release workflow, issue and PR templates.
- Written audit (code reading) of the earlier course project's evaluation.
- Plan, decision records and protocol and report folders.
- Data decision: Yambda-50M; no quality claims from simulated interactions (ADR-0002, ADR-0003).
