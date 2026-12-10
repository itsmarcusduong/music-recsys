# ADR-0003: Real listening data from Yambda-50M

Status: Accepted (2026-12-11).

## Context
Quality has to be measured on real, timestamped behaviour ([ADR-0002](ADR-0002-no-simulated-interactions.md)).

## Decision
Use the 50M subset of [Yambda](https://huggingface.co/datasets/yandex/yambda), flat layout.

Checked on 2026-12-11 on the dataset card and the [paper](https://arxiv.org/abs/2505.22238):
- license field `apache-2.0`; the card also says the data is published for scientific and research
  purposes, so this repository uses it for research and demonstration only (commercial use:
  NEEDS_REVIEW);
- 10,000 users, 934,057 items, 46,467,212 listens, 881,456 likes, 107,776 dislikes;
- events carry timestamps (5-second units) and an `is_organic` flag;
- the paper evaluates with a global temporal split: 300 days train, 30 minute gap, 1 day test.

M3 starts from that temporal split, with validation cut from the end of the training period. The
exact protocol, the positive-event definition and the dataset revision are fixed in the M3 protocol.

## Alternatives
- Last.fm 1K: has artist and track names, but only about 1,000 users, data up to 2009 and
  non-commercial terms.
- Keeping the old Spotify tracks file: it has no user interactions.

## Consequences and risks
- Item IDs are anonymised: the demo cannot show song names.
- Whether the subset fits a free GitHub Actions runner is not measured yet. If it does not, a
  documented user subsample is the fallback, decided before looking at results.
- A single test day may give wide confidence intervals; report them as they are.
