"""HTTP API for the served model.

MUSIC_RECSYS_MODEL=models/knn30d.npz uvicorn music_recsys.api:app
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from music_recsys.serving import KnnArtifact

MAX_K = 100


class Item(BaseModel):
    item_id: int
    score: float


class Recommendations(BaseModel):
    items: list[Item]
    fallback: bool = Field(description="true when the list is popularity, not the kNN model")


class Session(BaseModel):
    recent_items: list[int] = Field(max_length=500)
    k: int = Field(10, ge=1, le=MAX_K)


state: dict[str, KnnArtifact] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if "model" not in state:
        state["model"] = KnnArtifact.load(os.environ.get("MUSIC_RECSYS_MODEL", "models/knn30d.npz"))
    yield


app = FastAPI(title="music-recsys", version="1.0.0", lifespan=lifespan)


def _model() -> KnnArtifact:
    if "model" not in state:
        raise HTTPException(503, "model not loaded")
    return state["model"]


def _out(pairs, fallback) -> Recommendations:
    return Recommendations(items=[Item(item_id=i, score=s) for i, s in pairs], fallback=fallback)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": _model().meta}


@app.get("/users/{user_id}/recommendations", response_model=Recommendations)
def user_recommendations(user_id: int, k: int = Query(10, ge=1, le=MAX_K)) -> Recommendations:
    return _out(*_model().recommend_user(user_id, k))


@app.post("/recommendations", response_model=Recommendations)
def session_recommendations(session: Session) -> Recommendations:
    return _out(*_model().recommend_items(session.recent_items, session.k))
