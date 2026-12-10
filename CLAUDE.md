# CLAUDE.md - how to work in this repository

Portfolio repository of Duong Minh Quang. Talk in Vietnamese; code, commits and docs in English.
Plan: [PLAN.md](PLAN.md). Decisions: `docs/decisions/`. Protocols: `docs/protocols/`.

## Invariants
1. No invented numbers. Published numbers come from `results/*.json` plus script and commit;
   otherwise write "not measured".
2. No leakage: split by time or user, fit everything on training data only, test once per milestone.
3. Never commit data, `.env`, tokens or model files.
4. Every metric has a test against hand-computed values.
5. Record the source and license of every dataset, checked on its own page, with the access date.

## Workflow
Milestone -> issue with done criteria -> branch `issue-<n>-<topic>` -> commit
`<type>(scope): ... (#n)` -> PR -> CI green and self-review -> squash merge. No direct push to
`main`. Author is Duong Minh Quang only. Every PR asks: is the README still accurate?
Release: PR `chore(release): vX.Y.Z`.
