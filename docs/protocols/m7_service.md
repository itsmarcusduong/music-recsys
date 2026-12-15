# Protocol M7 service: ListenBrainz artifact with titles and Spotify links (issue #40)

Written and merged before the run (ADR-0001). Not to be changed after results exist.

## Question
Can the K50-30d model evaluated on ListenBrainz in M7 be served with real track titles, and how
many of its tracks can be played through the Spotify embed?

This adds no quality claim. The quality of the model on ListenBrainz is the M7 test result
([m7_listenbrainz.md](m7_listenbrainz.md)), whatever its outcome; the web player shows that outcome.
The default served model stays the Yambda model of ADR-0004.

## Data
- The same pinned slice, data gate, item key, duplicates rule and `T` as
  [m7_listenbrainz.md](m7_listenbrainz.md), plus the columns `recording_name` and `artist_name`.
- Title and artist of a catalog item: the first values seen in the slice for that item.
- Spotify links: JSON listens of the newest ListenBrainz incremental dumps
  (https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/), newest first, for at most
  25 minutes of reading. A listen gives a link when its `spotify_id` or `origin_url` holds a Spotify
  track id; it is attached to a catalog item through its `recording_msid` (an MSID seen with that
  item in the slice). When an MSID has several Spotify ids, the most frequent wins. No title
  matching and no other source.

## Parity gate
With the M7 catalog size (`settings.catalog_size` of `results/m7_listenbrainz.json`), the artifact
built from "train for test" and scored by the serving code on the M7 test window must give the
same NDCG@10 as the M7 test result of K50-30d within 5e-5. Otherwise status FAILED and nothing is
saved.

## Served artifact
Built like the Yambda one (`build_artifact`, K50, 30 days, 7-day popularity fallback) from all
positives up to `T`, with the item metadata added. Saved as `models/knn30d_listenbrainz.npz` in the
workflow artifact only (never committed); its metadata records the dataset and the M7 outcome.

## Reported
Parity details; artifact size, users, items with a title; incremental dumps read and their listens;
MSIDs with a link; catalog items with a link (count, share); share of the last 30 days' catalog
listens that fall on linked items; links among the 10 fallback tracks; latency as in M5 (budget
p95 at most 100 ms).

## Budget
One `eval` job, 150 minutes (download of the slice about 26 minutes, link reading 25 minutes).
