# ADR-0005: A web player demo with anonymous tracks and illustrative audio

Status: Accepted (2026-12-15).

## Context
The earlier course project had a Streamlit app that showed real track names and embedded a
third-party player, because its data (Spotify Tracks) had names and public track ids. The model
evaluated here (ADR-0004) is trained on Yambda-50M, which has anonymous ids only: no titles, no
artists' names, no audio and no mapping to any public catalogue. A live demo is still useful to show
the service end to end: pick a listener, get recommendations, play tracks, see the next tracks
change as the session grows.

## Decision
Serve a single-page web player from the existing FastAPI app (`GET /`), written in plain
HTML, CSS and JavaScript shipped inside the package. It only calls the API:

- tracks are shown as "Track #id" with a cover generated from the id;
- playback is a short clip synthesized in the browser from the id (Web Audio), labelled on the page
  as an illustration, because the data contains no audio;
- "Up next" comes from `POST /recommendations` on the session's recent tracks, and every list shows
  whether it is personalised or the popularity fallback;
- three read-only endpoints feed the page: `GET /popular`, `GET /users/sample`,
  `GET /users/{id}/history`.

No third-party brand assets (logos, wordmarks, images from other services) are used.

## Consequences
- The demo shows behaviour, not quality: no number in the README comes from the page.
- Names and audio are not real; anyone presenting the demo must say so, as the page does.
- Real-music playback would need a dataset with interactions and public track ids; switching data is a
  new ADR and a new evaluation, not a front-end change.
