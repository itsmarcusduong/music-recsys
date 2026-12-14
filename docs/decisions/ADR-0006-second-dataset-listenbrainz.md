# ADR-0006: Second dataset: ListenBrainz, to replicate M3/M4 with named tracks

Status: Proposed (2026-12-15). Accepted or rejected after the probe (#33).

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
2025-06-10. Licence: the MetaBrainz authors state that all ListenBrainz data is CC0 (Ohri and Kaye,
"The ListenBrainz Listens Dataset", ISMIR 2024); to be confirmed from the licence file inside the
archive by the probe.

## Decision (proposed)
Use ListenBrainz as a second dataset if the probe shows a slice that fits the Actions runner
(16 GB memory, about 14 GB disk) with enough users and a span of at least 32 days (30-day window,
validation day, test day). Evaluate it with the M3/M4 protocol unchanged except for what the data
forces (positive event definition, catalogue size), written in a new protocol before any run.

## Consequences
- The full dump does not fit the runner; any slice (first Parquet files of the spark dump, i.e.
  the lowest user ids, or recent incrementals) is a sample whose bias must be reported.
- ListenBrainz users install a scrobbler or link a service themselves; they are not a random sample
  of listeners. Imported histories (bulk uploads) and duplicates must be measured and handled.
- A listen has no "played ratio": the positive-event rule of Yambda (played at least 50%) cannot be
  copied and must be redefined in the protocol.
- Playing music in the web player depends on the share of listens with a Spotify track id and on
  Spotify's embed terms; titles without a link are shown without audio.
