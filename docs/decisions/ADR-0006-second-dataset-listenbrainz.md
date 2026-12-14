# ADR-0006: Second dataset: ListenBrainz, to replicate M3/M4 with named tracks

Status: Accepted (2026-12-15), after the probe (#33, [results/m7_data_probe.json](../../results/m7_data_probe.json), Actions run 49398492077).

## Context
Yambda-50M (ADR-0003) stays the primary evaluation: its results (M3, M4) and the served model
(ADR-0004, M5) do not change. Its ids are anonymous, so the web player (ADR-0005) cannot show titles
or play music. A second dataset with named tracks would (1) test whether the M4 conclusion holds on
other listeners, and (2) let the web player show real titles and, where a Spotify link exists, embed
the public Spotify player.

Candidates checked at the source on 2026-12-15:

| Dataset | Named tracks | Latest data | Availability |
|---|---|---|---|
| ListenBrainz dumps | yes; some listens carry a Spotify link | full dump 2026-11-15, incrementals daily | public download |
| Spotify Million Playlist | yes (playlists, not listens) | 2017 | no longer distributed by AIcrowd |
| LFM-2b (Last.fm) | yes | 2020 | withdrawn for licence reasons |
| Spotify MSSD | anonymous | 2018 | download link reported broken |

No public listening-history dataset from Apple Music was found.

ListenBrainz facts (https://data.metabrainz.org/pub/musicbrainz/listenbrainz/, accessed 2026-12-15):
full dump 2789 of 2026-11-15 is 246 GB (listens, JSON lines in tar.zst) or 245 GB (spark, Parquet
in tar); only the last ~15 days of incremental dumps are kept; a 235 MB sample dump dates from
2025-06-10. Licence: the `COPYING` file inside the full spark dump, the incremental listens dump
and the sample dump is the CC0 1.0 Universal text (read by the probe), matching the MetaBrainz
authors (Ohri and Kaye, "The ListenBrainz Listens Dataset", ISMIR 2024).

## Probe findings (#33)
Four probe runs on the Actions runner; each run's file is in the history of the
`results/m7-probe` branch, the last one is the committed result.

- The spark dump is ordered by listening time, oldest first (its head holds 2002 to 2007), and
  the server accepts HTTP range requests, so the most recent months can be read from the tail
  without downloading the 245 GB.
- The last 8.0 GiB of dump 2789 (49 Parquet files, read in 811 s at 10.1 MB/s) hold 105,658,444
  listens of 53,645 users from 2026-08-31 to 2026-11-15 (75 days); 42,732,937 listens and 47,182
  users in the last 30 days; 4,835,411 distinct recording MBIDs; 78.9% of listens carry a
  recording MBID, all carry track and artist names and a `recording_msid`. Peak memory 1.6 GB.
- The spark dump has no Spotify field. Spotify links exist only in the JSON listens: in the
  incremental dump of 2026-12-14, 16.7% of 10,921,610 listens carry a Spotify track id (345,794
  distinct tracks), mostly from the Spotify Extended Streaming History importer.
- Incremental dumps follow submission time, not listening time: that one spans 2005 to 2026 and
  69% of its listens come from the Last.fm importer. They are not a time slice.
- 0.7% exact duplicates (same user, time, title, artist) in that incremental dump.

## Decision
Use the last 8 GiB of the ListenBrainz full spark dump 2789 (2026-11-15), i.e. listens from
2026-08-31 to 2026-11-15, as the second dataset. Replicate the M3/M4 comparison on it with the
same split rules, metrics and statistics; what the data forces to change (positive event, catalogue,
item key) is fixed in a new protocol merged before any run. Yambda stays the primary evaluation.
Spotify links for the web player come from a separate mapping `recording_msid` to Spotify track id
built from JSON listens; its coverage is measured, never assumed.

## Consequences
- The slice is the most recent 75 days of one dump, not all users' history: profiles are at most
  75 days long and the 30-day window is the natural fit; older history is not used.
- ListenBrainz users install a scrobbler or link a service themselves; they are not a random sample
  of listeners. Imported histories (bulk uploads) and duplicates must be measured and handled.
- A listen has no "played ratio": the positive-event rule of Yambda (played at least 50%) cannot be
  copied and must be redefined in the protocol.
- Playing music in the web player depends on the mapping coverage and on Spotify's embed terms;
  titles without a link are shown without audio.
- The dump is refreshed twice a month; the dump id (2789) is pinned so the numbers can be rerun.
