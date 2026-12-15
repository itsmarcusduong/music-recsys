import os

# API tests open the account store through the app's lifespan: keep it in memory, never data/app.db
os.environ.setdefault("MUSIC_RECSYS_DB", ":memory:")
