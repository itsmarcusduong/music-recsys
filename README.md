# music-recsys

Music recommendation, rebuilt so that its offline numbers can be trusted.

**Status:** v1.2.0 (M8: the web player becomes a small music app with accounts, feedback, charts,
search and a one-click launcher, model unchanged; [report](docs/reports/v1.2.0.md),
[model card](docs/MODEL_CARD.md)). Earlier: M6 web player and M7 replication on ListenBrainz
([v1.1.0](docs/reports/v1.1.0.md)). All planned milestones are done.
Selected model for new tracks: item kNN on the last 30 days ([ADR-0004](docs/decisions/ADR-0004-adopt-recent-item-knn.md)).

In short: an audit showed that the earlier project's 99.6% measured nothing (M2); on 46 million real
listening events, recent-listening item kNN doubles NDCG@10 over popularity on a held-out day (M3,
M4); a FastAPI service returns that exact model in a few milliseconds (M5); the same comparison,
run once on 105 million ListenBrainz listens, gives the same gain (M7); a web app with accounts,
feedback, charts and search puts that unchanged model in front of a listener (M6, M8). Every number below is
copied by script from a results file written by GitHub Actions, with its 95% confidence interval.

## Why a rebuild

An earlier [course project](https://github.com/itsmarcusduong/Music_Recommendation_System)
reported Precision@10 of about 99.6%. That figure does not measure recommendation quality: users
were simulated from favourite genres, and "relevant" was defined as "same genre as the query song",
while genre was also the most heavily weighted input feature. See
[docs/legacy_audit.md](docs/legacy_audit.md).

## Results

### M7: the result holds on a second dataset (ListenBrainz)
The M4 comparison, fixed in advance and run once on the test day, on 105.7 million listens of
53,645 ListenBrainz users from 2026-08-31 to 2026-11-15
([protocol](docs/protocols/m7_listenbrainz.md), [results file](results/m7_listenbrainz.json),
[dataset decision](docs/decisions/ADR-0006-second-dataset-listenbrainz.md)):

| Model (ListenBrainz test day, new tracks) | NDCG@10 | Recall@100 |
|---|---|---|
| popularity, last 7 days | 0.0004 [0.0002, 0.0005] | 0.0018 [0.0014, 0.0022] |
| item kNN K = 50, last 30 days only | 0.0121 [0.0113, 0.0130] | 0.0394 [0.0377, 0.0412] |
| Δ (kNN - popularity) | +0.0118 [+0.0109, +0.0126] | |

Outcome under the protocol: **replicated**.

The absolute gain matches Yambda (+0.0117), but popularity is almost useless here: ListenBrainz
users are self-selected enthusiasts with little overlap in taste. Catalog 20,000 items (the
protocol's fallback after the first run timed out); only 14.4% of the next day's new tracks fall in
it, so absolute values are low. On validation (exploratory), item kNN on all 75 days is close
behind the 30-day version, so the recency effect is weaker than on Yambda.

### M5: the service is the evaluated model
The serving code reproduces the M4 test NDCG@10 exactly and answers in a few milliseconds
([report](docs/reports/v1.0.0.md), [model card](docs/MODEL_CARD.md),
[results file](results/m5_service.json)):

| Measure | Value |
|---|---|
| Model file | 26.3 MiB, 9,209 users, 50,000 tracks |
| Build time / load time | 234 s / 0.18 s |
| Known user, k = 10 (n = 1000) | p50 2.6 ms, p95 4.4 ms, p99 5.5 ms |
| Session with 20 tracks (n = 200) | p50 2.2 ms, p95 2.4 ms, p99 2.5 ms |
| Known users answered by a fallback | 4.8% |
| Budget p95 <= 100 ms | met |

### M4: recent listening beats popularity
Item kNN built from each user's and each track's last 30 days of listening, against the M3 choice
([report](docs/reports/v0.4.0.md), [results file](results/m4_recency.json),
[decision](docs/decisions/ADR-0004-adopt-recent-item-knn.md)):

| Model (test day, new tracks) | NDCG@10 | Recall@100 |
|---|---|---|
| popularity, last 7 days (M3 choice) | 0.0122 [0.0101, 0.0143] | 0.0578 [0.0527, 0.0633] |
| item kNN K = 50, last 30 days only | 0.0239 [0.0212, 0.0266] | 0.1019 [0.0953, 0.1083] |
| Δ (kNN - popularity) | +0.0117 [+0.0087, +0.0148] | |

The same models trained on all 300 days only tied with popularity (M3); restricting them to recent
listening doubles NDCG@10 on the unseen test day. The next day's new tracks are mostly old tracks
(median age 292 days), so what changes is the user's interest, not the catalogue.

### M3: baselines on real listening data (Yambda-50M)
Next-day listening, global temporal split, one test day run once
([report](docs/reports/v0.3.0.md), [results file](results/m3_baselines.json); 95% bootstrap CIs over
users):

| Model | Split, task | NDCG@10 | Recall@100 |
|---|---|---|---|
| popularity, whole training part | test, new items | 0.0052 [0.0038, 0.0067] | 0.0205 [0.0174, 0.0236] |
| popularity, last 7 days | test, new items | 0.0122 [0.0101, 0.0143] | 0.0578 [0.0527, 0.0633] |
| ALS, 128 factors (not selected) | validation, new items | 0.0121 [0.0105, 0.0139] | 0.0747 [0.0691, 0.0804] |
| user's own most listened tracks | test, all items (exploratory) | 0.0897 [0.0838, 0.0959] | 0.1635 [0.1573, 0.1699] |

On new tracks, 7-day popularity is the selected baseline: item kNN and ALS tie with it at the top
10 and, on validation, retrieve more relevant tracks within the top 100 (exploratory). Repeats
dominate real listening: a user's own most listened tracks score 3.8 times higher than 7-day
popularity when they count.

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
Second dataset (M7): the most recent 75 days of the
[ListenBrainz](https://listenbrainz.org) dumps (CC0, named tracks), to replicate the M3/M4 result
on other listeners ([ADR-0006](docs/decisions/ADR-0006-second-dataset-listenbrainz.md)); Yambda stays
the primary evaluation.

## Plan

Milestones and their done criteria are in [PLAN.md](PLAN.md).

## Quick start

**Web demo in one click.** Put a model file in `models/` (`knn30d_listenbrainz.npz` from the
Artifacts of Actions run 49544420723, or `knn30d.npz` from the `m5-service` job), then double-click
`start_demo.bat` on Windows or run `./start_demo.sh` on macOS/Linux. The first run creates `.venv`
and installs `.[serve]` (needs Python 3.10+ and internet); later runs start in seconds. The script
([scripts/demo.py](scripts/demo.py)) picks the model, finds a free port from 8010, keeps accounts
in `data/app.db` and opens the browser. With no model in `models/` it serves a synthetic demo model
with invented names and says so. Options: `--model PATH`, `--port N`, `--no-browser`.

Development:

```bash
pip install -e ".[dev,legacy,yambda,serve,listenbrainz]"
ruff check . && ruff format --check . && pytest
```

Extras: `.[serve]` is the HTTP service only (numpy, FastAPI); `.[yambda]` reads Yambda and runs
the M3 to M5 experiments; `.[legacy]` reproduces the earlier project (M2); `.[listenbrainz]` reads
ListenBrainz dumps for the second dataset (M7). Experiments are run by the
`eval` workflow (Actions > eval > Run workflow, choose a job), which downloads the data at a pinned
revision and commits the results file; nothing is computed by hand.

## Service

The adopted model is served by FastAPI ([ADR-0004](docs/decisions/ADR-0004-adopt-recent-item-knn.md)).
The model file (`knn30d.npz`) is built by the `eval` workflow (job `m5-service`), attached to that
run as an artifact, and never committed. Put it in `models/` before starting the container.

```bash
docker build -t music-recsys .
docker run -p 8000:8000 -v "$PWD/models:/models" -v music-recsys-data:/home/app/data music-recsys
curl "localhost:8000/users/42/recommendations?k=10"
curl -X POST localhost:8000/recommendations -H "Content-Type: application/json" \
     -d '{"recent_items": [1, 2, 3], "k": 10}'
```

`fallback: true` in a response means the list is popularity, not the kNN model: unknown users and
sessions get 7-day popularity, known users without listens in the last 30 days get whole-period
popularity without the tracks they already heard.

### Web player

Open `http://localhost:8000/` for a web player over the same API
([ADR-0005](docs/decisions/ADR-0005-web-demo.md), [ADR-0007](docs/decisions/ADR-0007-product-features.md)):

- **Accounts**: sign up or log in (local SQLite at `MUSIC_RECSYS_DB`, default `data/app.db`,
  passwords hashed with scrypt, `HttpOnly` session cookie); a new account can pick artists so its
  first recommendations are personal. Without an account, a guest plays as one of the dataset's
  listeners.
- **Feedback**: like, "not interested" and skips (left before 10 s) change the account's next
  recommendations by fixed rules: they choose the model's input profile and excluded tracks, the
  model itself is unchanged.
- **Charts**: top of the week, top of the data period and artists, from the orders stored in the
  model file (no listen counts are shown because none are stored).
- **Search** by title or artist, accents ignored; **artist pages**; **reasons** ("Because you
  listened to X", X being the profile track with the largest term in the score). The model's
  description moved to an "About the model" dialog.

Tracks with a Spotify link play through Spotify's embed; the others play a short clip synthesized
in the browser, labelled as an illustration. The page shows behaviour, not quality: no number in this
README comes from it, and whether feedback improves recommendations is not measured.

![Web player home after onboarding, synthetic demo model](docs/img/web_player.png)

| Onboarding | Charts |
|---|---|
| ![Artist picks for a new account](docs/img/web_player_onboarding.png) | ![Weekly chart](docs/img/web_player_charts.png) |

*Screenshots with the synthetic demo model and invented names (`scripts/make_demo_artifact.py
models/demo.npz --titles`), not a real model.*

#### With real titles: the ListenBrainz model
The K50-30d model evaluated on ListenBrainz in M7 can be served instead, with track titles,
artists and, where ListenBrainz listens carry one, a Spotify track id: linked tracks play through
Spotify's embedded player (a preview, or the full track for a signed-in Spotify user), the others
keep the illustrative clip. If the browser blocks the embed or its autoplay, the player says so
after a few seconds and offers "Open in Spotify" or the illustrative clip instead of staying silent ([protocol](docs/protocols/m7_service.md),
[results file](results/m7_service.json)):

| Measure | Value |
|---|---|
| Parity: M7 test NDCG@10 / serving code | 0.012116062 / 0.012116062 (passed) |
| Model file | 26.5 MiB, 53,645 users, 20,000 tracks, 20,000 with a title |
| Spotify links read | 30 incremental dumps, 256,131,424 JSON listens |
| Catalog tracks with a Spotify link | 18,190 (91.0%) |
| Last-30-day catalog listens on linked tracks | 91.9% |
| Known user, k = 10 (n = 1000) | p50 1.7 ms, p95 2.5 ms |
| Known users answered by a fallback | 19.1% |

The file is `models/knn30d_listenbrainz.npz` in the Artifacts of Actions run 49544420723; start the
service with `MUSIC_RECSYS_MODEL=models/knn30d_listenbrainz.npz`. Links come from the listens'
own `spotify_id` or Spotify `origin_url`, joined by `recording_msid`; no track was checked by hand.
The 19.1% fallback share is users with no listens in the last 30 days of the 75-day slice.

Without Docker: `pip install -e ".[serve]"`, then
`MUSIC_RECSYS_MODEL=models/knn30d.npz uvicorn music_recsys.api:app` (PowerShell:
`$env:MUSIC_RECSYS_MODEL="models\knn30d.npz"; uvicorn music_recsys.api:app`). Endpoints used by
the page: `GET /popular`, `/charts`, `/search`, `/artists`, `/artist`, `/items/{id}`,
`/users/sample`, `/users/{id}/history`, `/users/{id}/recommendations`, `POST /recommendations`;
accounts: `POST /auth/register`, `/auth/login`, `/auth/logout`, `GET /me`, `/me/library`,
`POST /me/events`, `/me/recommendations`. The full list is at `/docs`.

## Project layout

| Path | Content |
|---|---|
| `src/music_recsys/` | library code; `serving.py` and `api.py` are the service, `accounts.py` and `browse.py` the web player's accounts and charts/search, `web/` the web player, `listenbrainz.py` the ListenBrainz readers |
| `start_demo.bat`, `start_demo.sh` | one-click web demo (prepare `.venv`, then `scripts/demo.py`) |
| `scripts/` | experiment scripts (`run_m*.py`, `probe_yambda.py`, `probe_listenbrainz.py`, `check_m4_data.py`), report (`report_m*.py`), demo launcher (`demo.py`, `make_demo_artifact.py`) and release helpers |
| `Dockerfile` | service image (model mounted at `/models`) |
| `results/` | results files, written only by the `eval` workflow |
| `tests/` | unit tests, including README checks |
| `docs/` | audit, decisions (ADR), protocols, milestone reports |

## License

Code: [MIT](LICENSE). Datasets keep their own licenses and are never committed.
