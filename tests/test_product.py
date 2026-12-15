"""Accounts, feedback rules, reasons, charts and search (ADR-0007)."""

import numpy as np
import pytest
from fastapi.testclient import TestClient

from music_recsys import api
from music_recsys.accounts import (
    DAY,
    AccountStore,
    AuthError,
    feedback_from_events,
    hash_password,
)
from music_recsys.browse import Browser, fold
from music_recsys.serving import KnnArtifact


def tiny() -> KnnArtifact:
    """Five tracks with hand-set neighbours, so scores and reasons can be computed by hand.

    catalog positions 0..4 = items 10, 20, 30, 40, 50 (most popular first)
    neighbours (position: [(neighbour, sim), ...]):
      0: 2 (0.5), 3 (0.1)    1: 2 (0.3), 4 (0.6)    2: 0 (0.5), 1 (0.3)
      3: 0 (0.1), 4 (0.2)    4: 1 (0.6), 3 (0.2)
    """
    return KnnArtifact(
        catalog=np.array([10, 20, 30, 40, 50]),
        neigh_idx=np.array([[2, 3], [2, 4], [0, 1], [0, 4], [1, 3]], dtype=np.int32),
        neigh_sim=np.array(
            [[0.5, 0.1], [0.3, 0.6], [0.5, 0.3], [0.1, 0.2], [0.6, 0.2]], dtype=np.float32
        ),
        fallback=np.array([4, 2, 0, 1, 3]),
        users=np.array([7]),
        profile_ptr=np.array([0, 2]),
        profile_cols=np.array([0, 1], dtype=np.int32),
        seen_ptr=np.array([0, 2]),
        seen_cols=np.array([0, 1], dtype=np.int32),
        meta={"model": "item kNN", "catalog_size": 5, "dataset": "ListenBrainz"},
        item_title=np.array(
            ["Sơn ca", "Blue Night", "Đêm trắng", "Rain", "Mưa đêm"], dtype=np.str_
        ),
        item_artist=np.array(["Hà Anh", "The Moons", "Hà Anh", "The Moons", "Lan"], dtype=np.str_),
        item_spotify=np.array(["", "", "", "", ""], dtype=np.str_),
    )


# ---------- reasons ----------
def test_explain_matches_hand_computed_terms():
    art = tiny()
    # profile {10, 20}: score(30) = 0.5 (from 10) + 0.3 (from 20); score(50) = 0.6 (from 20);
    # score(40) = 0.1 (from 10)
    pairs, fallback = art.recommend_items([10, 20], k=5)
    assert not fallback
    got = {i: round(s, 6) for i, s in pairs}
    assert got == {30: 0.8, 50: 0.6, 40: 0.1}
    assert art.explain([10, 20], [30, 50, 40]) == {30: 10, 50: 20, 40: 10}


def test_explain_tie_goes_to_the_more_popular_track_and_zero_scores_are_left_out():
    art = tiny()
    # item 10 (pos 0) gets 0.5 from 30 and 0.1 from 40: largest is 30
    assert art.explain([30, 40], [10]) == {10: 30}
    # item 50 is no neighbour of 30: no reason
    assert art.explain([30], [50]) == {}


def test_recommend_items_extra_exclusions_and_fallback():
    art = tiny()
    pairs, _ = art.recommend_items([10, 20], k=5, exclude={30})
    assert [i for i, _ in pairs] == [50, 40]
    pairs, fallback = art.recommend_items([], k=3, exclude={50})
    assert fallback and [i for i, _ in pairs] == [30, 10, 20]


# ---------- charts, search, artists ----------
def test_charts_use_the_stored_orders_only():
    b = Browser(tiny())
    assert b.top_week(3) == [50, 30, 10]
    assert b.top_period(3) == [10, 20, 30]
    # weekly order 50 (Lan), 30 (Hà Anh), 10 (Hà Anh), 20 (The Moons), 40 (The Moons)
    assert b.top_artists(5) == [
        {"artist": "Hà Anh", "tracks_in_top": 2, "best_rank": 2, "top_item": 30},
        {"artist": "The Moons", "tracks_in_top": 2, "best_rank": 4, "top_item": 20},
        {"artist": "Lan", "tracks_in_top": 1, "best_rank": 1, "top_item": 50},
    ]


def test_search_folds_accents_and_ranks_titles_first():
    b = Browser(tiny())
    assert fold("Đêm Trắng") == "dem trang"
    assert b.search("dem")["tracks"] == [30, 50]
    res = b.search("ha anh")
    assert res["tracks"] == [10, 30]
    assert res["artists"][0]["artist"] == "Hà Anh"
    assert b.search("moons rain")["tracks"] == [40]
    assert b.search("zzz") == {"tracks": [], "artists": []}
    assert b.search("   ") == {"tracks": [], "artists": []}


def test_artists_and_seed_tracks_follow_catalog_order():
    b = Browser(tiny())
    assert [a["artist"] for a in b.popular_artists(5)] == ["Hà Anh", "The Moons", "Lan"]
    assert b.seed_tracks(["Hà Anh", "Lan", "Nobody"]) == [10, 30, 50]


def test_browser_without_metadata_is_empty():
    art = tiny()
    art.item_title = art.item_artist = art.item_spotify = None
    b = Browser(art)
    assert not b.has_metadata
    assert b.search("x") == {"tracks": [], "artists": []} and b.top_artists(5) == []
    assert b.top_week(2) == [50, 30]


# ---------- accounts ----------
def test_password_hash_is_salted_and_deterministic():
    assert hash_password("secret123", b"a" * 16) == hash_password("secret123", b"a" * 16)
    assert hash_password("secret123", b"a" * 16) != hash_password("secret123", b"b" * 16)


def test_register_login_and_errors():
    store = AccountStore(":memory:")
    acc = store.register("  Quang ", "correct horse")
    assert acc.username == "quang"
    with pytest.raises(AuthError):
        store.register("quang", "another pass")
    for bad in ("ab", "has space", "x" * 33):
        with pytest.raises(AuthError):
            store.register(bad, "long enough")
    with pytest.raises(AuthError):
        store.register("short_pw", "1234567")
    assert store.verify("QUANG", "correct horse").id == acc.id
    with pytest.raises(AuthError):
        store.verify("quang", "wrong password")
    with pytest.raises(AuthError):
        store.verify("nobody", "whatever1")
    row = store._db.execute("SELECT pw_hash FROM accounts").fetchone()[0]
    assert b"correct horse" not in row


def test_sessions_expire_and_end():
    now = [1_000_000.0]
    store = AccountStore(":memory:", clock=lambda: now[0])
    acc = store.register("user1", "password1")
    token = store.new_session(acc)
    assert store.account_for(token).id == acc.id
    assert store.account_for("forged") is None and store.account_for(None) is None
    assert token not in str(store._db.execute("SELECT token_hash FROM sessions").fetchall())
    now[0] += 31 * DAY
    assert store.account_for(token) is None
    token = store.new_session(acc)
    store.end_session(token)
    assert store.account_for(token) is None


# ---------- feedback rules (ADR-0007, decision 4) ----------
NOW = 100 * DAY


def fb(events):
    return feedback_from_events(events, NOW)


def test_profile_is_recent_plays_likes_and_picks_most_recent_first():
    f = fb([(1, "play", NOW - 40 * DAY), (2, "seed", NOW - 5 * DAY), (3, "play", NOW - DAY),
            (4, "like", NOW - 2 * DAY)])  # fmt: skip
    assert f.profile == [3, 4, 2]  # item 1 is older than 30 days
    assert f.exclude == {1, 2, 3, 4}
    assert f.plays == [3, 1] and f.liked == [4]


def test_dislike_removes_from_profile_and_blocks_until_undone():
    f = fb([(1, "play", NOW - DAY), (1, "dislike", NOW - 1), (2, "like", NOW - DAY),
            (2, "dislike", NOW)])  # fmt: skip
    assert f.profile == [] and f.liked == [] and f.disliked == [2, 1]
    assert {1, 2} <= f.exclude
    f = fb([(1, "play", NOW - DAY), (1, "dislike", NOW - 2), (1, "undislike", NOW - 1)])
    assert f.profile == [1] and f.disliked == []


def test_skip_blocks_for_seven_days_without_entering_the_profile():
    assert fb([(5, "skip", NOW - DAY)]).exclude == {5}
    f = fb([(5, "skip", NOW - 8 * DAY)])
    assert f.exclude == set() and f.profile == []


def test_unlike_of_a_track_never_played_leaves_profile_and_exclusions():
    f = fb([(6, "like", NOW - DAY), (6, "unlike", NOW)])
    assert f.profile == [] and f.exclude == set()
    f = fb([(6, "play", NOW - 2 * DAY), (6, "like", NOW - DAY), (6, "unlike", NOW)])
    assert f.profile == [6] and f.exclude == {6}


def test_unknown_event_kind_is_refused():
    store = AccountStore(":memory:")
    with pytest.raises(ValueError):
        store.add_event(store.register("user2", "password2"), 1, "rate")


# ---------- API ----------
@pytest.fixture
def client(tmp_path):
    api.state.clear()
    api.state["model"] = tiny()
    api.state["accounts"] = AccountStore(tmp_path / "app.db")
    with TestClient(api.app) as c:
        yield c
    api.state["accounts"].close()
    api.state.clear()


def test_api_account_flow(client):
    assert client.get("/me").status_code == 401
    r = client.post("/auth/register", json={"username": "quang", "password": "password1",
                                            "artists": ["Lan"]})  # fmt: skip
    assert r.status_code == 200 and r.json()["profile"] == 1
    assert "httponly" in r.headers["set-cookie"].lower()
    assert (
        client.post(
            "/auth/register", json={"username": "quang", "password": "password1"}
        ).status_code
        == 400
    )
    # onboarding pick 50 -> neighbours 20 (0.6) and 40 (0.2); 50 itself excluded; zero-score
    # tracks follow in catalog order, as in the evaluated model, with no reason
    rec = client.post("/me/recommendations", json={"recent_items": [], "k": 5}).json()
    assert not rec["fallback"]
    assert [(i["item_id"], i["because_id"], i["because_title"]) for i in rec["items"]] == [
        (20, 50, "Mưa đêm"),
        (40, 50, "Mưa đêm"),
        (10, None, None),
        (30, None, None),
    ]
    assert client.post("/me/events", json={"item_id": 20, "kind": "dislike"}).status_code == 204
    assert client.post("/me/events", json={"item_id": 20, "kind": "rate"}).status_code == 422
    rec = client.post("/me/recommendations", json={"recent_items": [], "k": 5}).json()
    assert [i["item_id"] for i in rec["items"]] == [40, 10, 30]
    lib = client.get("/me/library").json()
    assert [i["item_id"] for i in lib["disliked"]] == [20]
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/me").status_code == 401
    assert client.post("/me/events", json={"item_id": 1, "kind": "play"}).status_code == 401
    assert (
        client.post("/auth/login", json={"username": "quang", "password": "nope-nope"}).status_code
        == 401
    )
    assert (
        client.post("/auth/login", json={"username": "Quang", "password": "password1"}).json()[
            "username"
        ]
        == "quang"
    )


def test_api_browse(client):
    c = client.get("/charts", params={"k": 3}).json()
    assert [i["item_id"] for i in c["week"]] == [50, 30, 10]
    assert [i["item_id"] for i in c["period"]] == [10, 20, 30]
    assert c["artists"][0]["artist"] == "Hà Anh"
    s = client.get("/search", params={"q": "mua"}).json()
    assert s["available"] and [i["item_id"] for i in s["tracks"]] == [50]
    assert [a["artist"] for a in client.get("/artists", params={"k": 2}).json()] == [
        "Hà Anh",
        "The Moons",
    ]
    assert [
        i["item_id"] for i in client.get("/artist", params={"name": "The Moons"}).json()["tracks"]
    ] == [20, 40]
    assert client.get("/artist", params={"name": "Nobody"}).status_code == 404


def test_listener_and_session_recommendations_carry_reasons(client):
    rec = client.get("/users/7/recommendations", params={"k": 3}).json()
    assert [(i["item_id"], i["because_id"]) for i in rec["items"]] == [(30, 10), (50, 20), (40, 10)]
    pop = client.get("/users/999/recommendations", params={"k": 2}).json()
    assert pop["fallback"] and all(i["because_id"] is None for i in pop["items"])
