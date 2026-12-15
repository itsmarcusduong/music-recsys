"""Tables for the M8 report (v1.2.0), read from the code so they cannot drift from it.

python scripts/report_m8.py
M8 adds no measurement: the tables are the feedback rules (accounts.py, browse.py) and the
HTTP endpoints (api.py).
"""

from __future__ import annotations

import sys

from music_recsys import accounts, browse
from music_recsys.api import app


def rules_table() -> str:
    s, a = accounts.SCRYPT, accounts
    skip = f"left before {a.PLAY_SECONDS} s: not recommended for {a.SKIP_DAYS} days"
    skip += ", not in the profile"
    profile = (
        f"played, liked or onboarding tracks of the last {a.RECENT_DAYS} days, plus the session"
    )
    scrypt = f"scrypt n = 2^{s['n'].bit_length() - 1}, r = {s['r']}, p = {s['p']}, 16-byte salt"
    rows = [
        ("Play", f"logged after {accounts.PLAY_SECONDS} s or at the end of the track"),
        ("Skip", skip),
        ("Like / unlike", "adds the track to the profile / removes it"),
        ("Not interested", "out of the profile, never recommended again; undo restores it"),
        ("Profile", profile),
        ("Onboarding", f"{browse.SEED_TRACKS} most popular catalog tracks per picked artist"),
        ("Artists chart", f"tracks in the weekly top {browse.WEEKLY_TOP}, ties by best rank"),
        ("Password", f"{scrypt}; at least {a.MIN_PASSWORD} characters"),
        ("Session", f"random token, SHA-256 stored, HttpOnly cookie, {accounts.SESSION_DAYS} days"),
    ]
    return "\n".join(["| Rule | Value |", "|---|---|", *[f"| {a} | {b} |" for a, b in rows]])


def endpoints_table() -> str:
    rows = []
    for r in app.routes:
        methods = sorted(getattr(r, "methods", None) or [])
        path = getattr(r, "path", "")
        if not methods or path.startswith(("/docs", "/redoc", "/openapi")) or path == "/static":
            continue
        group = (
            "session cookie"
            if path.startswith("/me")
            else "accounts"
            if path.startswith("/auth")
            else "public"
        )
        rows.append(f"| {', '.join(m for m in methods if m != 'HEAD')} | `{path}` | {group} |")
    return "\n".join(["| Method | Path | Access |", "|---|---|---|", *rows])


def tables() -> list[str]:
    return [rules_table(), endpoints_table()]


def main() -> int:
    print("\n\n".join(tables()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
