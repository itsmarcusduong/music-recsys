import numpy as np
import pandas as pd
import pytest

from music_recsys import legacy


def _tracks():
    rng = np.random.default_rng(0)
    rows = []
    for g in ("pop", "k-pop", "rock", "jazz"):
        for i in range(15):
            rows.append(
                {"track_id": f"{g}{i}", "track_name": f"{g} {i}", "artists": "a", "track_genre": g}
            )
    tracks = pd.DataFrame(rows)
    scaled = tracks.copy()
    for c in legacy.NUMERIC_COLS:
        scaled[c] = rng.random(len(tracks))
    return tracks, scaled


def _ratings():
    # every track is rated, so the CF model has more than 50 items like the real data
    pairs = ((0, "pop"), (0, "k-pop"), (1, "rock"), (2, "jazz"))
    rows = [(u, f"{g}{i}", 5 if i % 4 else 4) for u, g in pairs for i in range(15)]
    rows += [(0, "rock0", 1), (1, "jazz0", 2), (2, "pop0", 1)]
    return pd.DataFrame(rows, columns=["user_id", "track_id", "rating"])


def test_relevance_rules():
    assert legacy.fuzzy_match("pop", "k-pop") and legacy.fuzzy_match("K-Pop", "pop")
    assert not legacy.exact_match("pop", "k-pop")
    assert legacy.exact_match("Rock", "rock")
    assert not legacy.fuzzy_match("jazz", "rock")


def test_content_features_shapes_and_guard():
    tracks, scaled = _tracks()
    # TF-IDF keeps tokens of 2+ characters: "k-pop" becomes "pop", as in the notebook
    assert legacy.content_features(tracks, scaled).shape == (60, 7 + 3)
    assert legacy.content_features(tracks, scaled, use_genre=False).shape == (60, 7)
    assert legacy.content_features(tracks, scaled, use_audio=False).shape == (60, 3)
    with pytest.raises(ValueError):
        legacy.content_features(tracks, scaled, use_audio=False, use_genre=False)


def test_genre_weight_drives_same_genre_recommendations():
    tracks, scaled = _tracks()
    model = legacy.LegacyHybrid(tracks, legacy.content_features(tracks, scaled), _ratings())
    content = model.content_recs("jazz0")
    assert "jazz0" not in set(content["track_id"]) and len(content) == 50
    assert content["cbr_score"].is_monotonic_decreasing
    recs = model.recommend("jazz0", k=5)
    assert "jazz0" not in set(recs["track_id"])
    assert set(recs["track_genre"]) == {"jazz"}
    no_genre = legacy.LegacyHybrid(
        tracks, legacy.content_features(tracks, scaled, use_genre=False), _ratings()
    )
    assert set(no_genre.recommend("jazz0", k=5)["track_genre"]) != {"jazz"}


def test_cf_recs_empty_for_unrated_track():
    tracks, scaled = _tracks()
    model = legacy.LegacyHybrid(tracks, legacy.content_features(tracks, scaled), _ratings())
    assert model.cf_recs("unknown").empty
    assert len(model.cf_recs("pop1")) == 50


def test_score_ranking_hand_values():
    tracks, _ = _tracks()
    recs = {"pop0": ["k-pop0", "pop1", "rock0"] + ["jazz0"] * 7}
    fuzzy = legacy.score_ranking(tracks, ["pop0"], recs.__getitem__, legacy.fuzzy_match)
    exact = legacy.score_ranking(tracks, ["pop0"], recs.__getitem__, legacy.exact_match)
    assert fuzzy["precision"] == [0.2] and exact["precision"] == [0.1]
    # notebook recall denominator: tracks whose genre contains "pop" (pop + k-pop = 30)
    assert fuzzy["recall"] == [pytest.approx(2 / 30)]


def test_random_recommender_excludes_query_and_repeats():
    tracks, _ = _tracks()
    rec = legacy.random_recommender(tracks, seed=1)("pop0")
    assert len(rec) == 10 and len(set(rec)) == 10 and "pop0" not in rec


def test_published_rmse_leaks_and_clean_rmse_does_not():
    ratings = _ratings()
    test_index = ratings.sample(frac=0.3, random_state=0).index
    changed = ratings.copy()
    changed.loc[test_index, "rating"] = 3
    clean_a = legacy.rating_predictions(ratings, test_index, leakage_free=True)
    clean_b = legacy.rating_predictions(changed, test_index, leakage_free=True)
    # predictions must not depend on the test ratings
    np.testing.assert_array_equal(clean_a["y_pred"], clean_b["y_pred"])
    pub_a = legacy.rating_predictions(ratings, test_index)
    pub_b = legacy.rating_predictions(changed, test_index)
    assert not np.array_equal(pub_a["y_pred"], pub_b["y_pred"])
    # published fallback copies the truth
    fb = pub_a["fallback"]
    np.testing.assert_array_equal(pub_a["y_pred"][fb], pub_a["y_true"][fb])
