# Audit of the earlier course project

Sources, read on 2026-12-11:
- code: [Music_Recommendation_System](https://github.com/itsmarcusduong/Music_Recommendation_System)
- evaluation notebook (version 3):
  [Kaggle](https://www.kaggle.com/code/minhquangdng/music-recommendation-system)

The notebook's saved output shows Precision@10 = 0.9966, Recall@10 = 0.0131, RMSE = 0.9474.
This page records findings from reading the code. They are measured in the
[M2 report](reports/v0.2.0.md).

## Precision@10
1. **Circular relevance.** A recommendation counts as a hit when its genre matches the query song's
   genre. Genre is an input of the content model, weighted 5x. The metric reads the input back.
2. **No users involved.** The queries are 1,000 random songs. No user history is held out.
3. **Substring matching.** `pop` matches `k-pop` or `pop-film`.

## RMSE
1. **Test rows are in the training matrix.** The 20% "test" ratings are sampled after the user-item
   matrix is built from all ratings.
2. **Truth used as prediction.** When no neighbour was rated by the user, the prediction is set to
   the true rating.
3. **No baseline.** Nothing shows whether the model beats predicting a constant.

## Data
Ratings are simulated: 200 users, each with 2-4 favourite genres rated 4-5, plus 3 random low
ratings. There are no timestamps and no real preferences, so no split of this data can measure how
well real listeners are served.

## Not reproducible
The "4.2% before the index fix" figure has no surviving code.
