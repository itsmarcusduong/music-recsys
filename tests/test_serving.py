import importlib.util
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from music_recsys import api, models
from music_recsys.artifact import build_artifact
from music_recsys.serving import KnnArtifact
from music_recsys.temporal import DAY, build_phase

_spec = importlib.util.spec_from_file_location(
    "run_m4_recency", Path(__file__).parents[1] / "scripts" / "run_m4_recency.py"
)
run4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run4)

T = 200 * DAY
BOUNDS = {"train_end": T - 2 * DAY, "start": T - DAY, "end": T}


def _events():
    rng = np.random.default_rng(0)
    n = 40_000
    uid = rng.integers(0, 300, n)
    item = (uid % 10) * 300 + rng.integers(0, 400, n)
    ts = rng.integers(T - 90 * DAY, T + 1, n)
    # users 290-299 have no listens in the 30 days before the train end: empty profiles
    old = (uid >= 290) & (ts <= BOUNDS["train_end"])
    ts[old] = rng.integers(T - 90 * DAY, BOUNDS["train_end"] - 31 * DAY, int(old.sum()))
    return uid, item, ts


@pytest.fixture(scope="module")
def setup():
    uid, item, ts = _events()
    phase = build_phase(uid, item, ts, BOUNDS, catalog_size=2500)
    art = build_artifact(uid, item, ts, BOUNDS["train_end"], catalog_size=2500)
    return uid, item, ts, phase, art


def test_service_lists_equal_the_offline_model(setup):
    """Same lists as the evaluated model, except the order of scores tied within float32 precision.

    Offline scores are float32 sparse products whose rounding depends on the BLAS kernel of the
    machine, so exactly tied items can differ by about 1e-7 and swap at any rank, the top 10
    included (#32); the service sums in float64 and keeps the popularity tie-break. Any other
    difference fails: a different item at a rank must have an offline score within 1e-5.
    """
    uid, item, ts, phase, art = setup
    score = run4.candidate("K50-30d", phase, uid, item, ts, BOUNDS["train_end"])
    rows = np.arange(len(phase.users))
    offline_scores = score(rows)
    offline = phase.catalog[models.rank(offline_scores, phase.train, k=100)]
    col = {int(i): c for c, i in enumerate(phase.catalog)}
    empty = swaps = compared = 0
    for r, u in enumerate(phase.users.tolist()):
        served, fallback = art.recommend_user(u, k=100)
        got = [i for i, _ in served]
        assert len(got) == len(offline[r])
        for a, b in zip(got, offline[r].tolist(), strict=True):
            compared += 1
            if a != b:
                swaps += 1
                gap = abs(offline_scores[r][col[a]] - offline_scores[r][col[b]])
                assert gap < 1e-5, f"user {u}: {a} vs {b} differ by {gap}"
        empty += fallback
    assert empty > 0  # the empty-profile path is exercised
    assert swaps > 0  # float32 ties do occur, so the tolerance is needed and tested
    assert swaps < 0.05 * compared, f"{swaps} of {compared} ranks differ: more than ties"


def test_save_load_round_trip(setup, tmp_path):
    art = setup[4]
    art.save(tmp_path / "a.npz")
    back = KnnArtifact.load(tmp_path / "a.npz")
    assert back.meta == art.meta
    u = int(art.users[0])
    assert back.recommend_user(u, 20) == art.recommend_user(u, 20)


def test_unknown_user_gets_7_day_popularity_and_known_empty_user_whole_period(setup):
    uid, item, ts, phase, art = setup
    items, fb = art.recommend_user(10**9, k=5)
    assert fb and [i for i, _ in items] == art.catalog[art.fallback[:5]].tolist()
    user = 295
    items, fb = art.recommend_user(user, k=5)
    row = art.user_row(user)
    seen = set(art.catalog[art.seen_cols[art.seen_ptr[row] : art.seen_ptr[row + 1]]].tolist())
    expected = [i for i in art.catalog.tolist() if i not in seen][:5]
    assert fb and [i for i, _ in items] == expected


def test_session_recommendations_exclude_recent_and_ignore_unknown_items(setup):
    art = setup[4]
    recent = art.catalog[:3].tolist()
    items, fb = art.recommend_items(recent + [10**9], k=10)
    assert not fb and not set(recent) & {i for i, _ in items} and len(items) == 10
    scores = [s for _, s in items]
    assert scores == sorted(scores, reverse=True)
    assert art.recommend_items([10**9], k=3)[1] is True


def test_api(setup):
    art = setup[4]
    api.state["model"] = art
    with TestClient(api.app) as client:
        assert client.get("/health").json()["status"] == "ok"
        u = int(art.users[0])
        r = client.get(f"/users/{u}/recommendations", params={"k": 7}).json()
        assert [x["item_id"] for x in r["items"]] == [i for i, _ in art.recommend_user(u, 7)[0]]
        assert client.get(f"/users/{u}/recommendations", params={"k": 0}).status_code == 422
        s = client.post("/recommendations", json={"recent_items": [int(art.catalog[0])], "k": 3})
        assert s.status_code == 200 and len(s.json()["items"]) == 3
    api.state.clear()


def test_browse_helpers(setup):
    art = setup[4]
    assert art.popular(5) == art.recommend_user(-1, 5)[0]
    sizes = np.diff(art.profile_ptr)
    sample = art.sample_users(4)
    assert 1 <= len(sample) <= 4
    assert len({u for u, _ in sample}) == len(sample)
    for u, n in sample:
        row = art.user_row(u)
        assert n == sizes[row] > 0
        assert len(art.recent_items(u)) == n
    counts = [n for _, n in sample]
    assert counts == sorted(counts, reverse=True)  # heavy to light
    assert art.recent_items(-1) is None
    empty = next(int(u) for u, s in zip(art.users, sizes, strict=True) if s == 0)
    assert art.recent_items(empty) == []
    # catalog order: most popular first
    u = sample[0][0]
    pos = {int(i): p for p, i in enumerate(art.catalog)}
    assert [pos[i] for i in art.recent_items(u)] == sorted(pos[i] for i in art.recent_items(u))


def test_web_and_browse_endpoints(setup):
    art = setup[4]
    api.state["model"] = art
    with TestClient(api.app) as client:
        page = client.get("/")
        assert page.status_code == 200 and "text/html" in page.headers["content-type"]
        assert "/static/app.js" in page.text
        for f in ("app.js", "style.css"):
            assert client.get(f"/static/{f}").status_code == 200
        pop = client.get("/popular", params={"k": 4}).json()
        assert pop["fallback"] is True and len(pop["items"]) == 4
        users = client.get("/users/sample", params={"n": 3}).json()["users"]
        assert users and all(x["recent_tracks"] > 0 for x in users)
        u = users[0]["user_id"]
        h = client.get(f"/users/{u}/history", params={"k": 2}).json()
        assert h["known"] and h["total"] == users[0]["recent_tracks"] and len(h["items"]) <= 2
        assert client.get("/users/-5/history").json() == {
            "user_id": -5,
            "known": False,
            "total": 0,
            "items": [],
            "tracks": [],
        }
        assert client.get("/popular", params={"k": 0}).status_code == 422
    api.state.clear()


def test_item_metadata_roundtrip_and_api(setup, tmp_path):
    art = setup[4]
    n = len(art.catalog)
    titled = KnnArtifact(
        **{k: v for k, v in art.__dict__.items() if not k.startswith("_")},
    )
    titled.item_title = np.array([f"Song {i}" for i in range(n)], dtype=np.str_)
    titled.item_artist = np.array(["Band"] * n, dtype=np.str_)
    titled.item_spotify = np.array(
        ["A" * 22 if i % 2 == 0 else "" for i in range(n)], dtype=np.str_
    )
    titled.save(tmp_path / "t.npz")
    back = KnnArtifact.load(tmp_path / "t.npz")
    first = int(back.catalog[0])
    assert back.item_info(first) == {"title": "Song 0", "artist": "Band", "spotify_id": "A" * 22}
    assert "spotify_id" not in back.item_info(int(back.catalog[1]))
    assert back.item_info(-1) == {} and art.item_info(first) == {}
    api.state["model"] = back
    with TestClient(api.app) as client:
        pop = client.get("/popular", params={"k": 3}).json()["items"]
        assert all(x["title"].startswith("Song ") and x["artist"] == "Band" for x in pop)
        assert client.get(f"/items/{first}").json()["spotify_id"] == "A" * 22
        assert client.get("/items/-1").json() == {
            "item_id": -1,
            "score": 0.0,
            "title": None,
            "artist": None,
            "spotify_id": None,
            "because_id": None,
            "because_title": None,
        }
        u = client.get("/users/sample", params={"n": 1}).json()["users"][0]["user_id"]
        h = client.get(f"/users/{u}/history", params={"k": 1}).json()
        assert h["total"] >= len(h["items"]) == len(h["tracks"]) == 1
        assert h["tracks"][0]["item_id"] == h["items"][0] and h["tracks"][0]["title"]
    api.state.clear()
