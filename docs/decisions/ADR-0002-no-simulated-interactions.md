# ADR-0002: No quality claims from simulated interactions

Status: Proposed (2026-12-11).

## Context
The earlier project simulated users from genre labels ([audit](../legacy_audit.md)).

## Decision
Simulated ratings are used only in M2, to reproduce and explain the old numbers. From M3, quality
is measured on real, timestamped listening data. The dataset is chosen in a later ADR after its
license is checked at the source.

## Consequences
The old numbers cannot be compared with new ones: data, task and metric all differ.
