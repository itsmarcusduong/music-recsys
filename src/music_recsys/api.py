"""HTTP API for the served model, and the web player demo (ADR-0005).

MUSIC_RECSYS_MODEL=models/knn30d.npz uvicorn music_recsys.api:app
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from music_recsys.serving import KnnArtifact

MAX_K = 100
WEB = Path(__file__).parent / "web"


class Item(BaseModel):
    item_id: int
    score: float
    title: str | None = None
    artist: str | None = None
    spotify_id: str | None = Field(None, description="Spotify track id, when known (ListenBrainz)")


class Recommendations(BaseModel):
    items: list[Item]
    fallback: bool = Field(description="true when the list is popularity, not the kNN model")


class Session(BaseModel):
    recent_items: list[int] = Field(max_length=500)
    k: int = Field(10, ge=1, le=MAX_K)


class Listener(BaseModel):
    user_id: int
    recent_tracks: int


class Listeners(BaseModel):
    users: list[Listener]


class History(BaseModel):
    user_id: int
    known: bool
    total: int
    items: list[int] = Field(description="recent tracks in catalog (popularity) order, not by time")
    tracks: list[Item] = Field(default_factory=list, description="the same tracks with metadata")


state: dict[str, KnnArtifact] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if "model" not in state:
        state["model"] = KnnArtifact.load(os.environ.get("MUSIC_RECSYS_MODEL", "models/knn30d.npz"))
    yield


app = FastAPI(title="music-recsys", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


def _model() -> KnnArtifact:
    if "model" not in state:
        raise HTTPException(503, "model not loaded")
    return state["model"]


def _item(i: int, s: float) -> Item:
    return Item(item_id=i, score=s, **_model().item_info(i))


def _out(pairs, fallback) -> Recommendations:
    return Recommendations(items=[_item(i, s) for i, s in pairs], fallback=fallback)


@app.get("/", include_in_schema=False)
def web_player() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": _model().meta}


@app.get("/popular", response_model=Recommendations)
def popular(k: int = Query(10, ge=1, le=MAX_K)) -> Recommendations:
    return _out(_model().popular(k), True)


@app.get("/items/{item_id}", response_model=Item)
def item(item_id: int) -> Item:
    """One track with its metadata when the model stores it (score is 0)."""
    return _item(item_id, 0.0)


@app.get("/users/sample", response_model=Listeners)
def sample_users(n: int = Query(8, ge=1, le=50)) -> Listeners:
    pairs = _model().sample_users(n)
    return Listeners(users=[Listener(user_id=u, recent_tracks=c) for u, c in pairs])


@app.get("/users/{user_id}/history", response_model=History)
def user_history(user_id: int, k: int = Query(50, ge=1, le=500)) -> History:
    items = _model().recent_items(user_id)
    if items is None:
        return History(user_id=user_id, known=False, total=0, items=[])
    head = items[:k]
    tracks = [_item(i, 0.0) for i in head]
    return History(user_id=user_id, known=True, total=len(items), items=head, tracks=tracks)


@app.get("/users/{user_id}/recommendations", response_model=Recommendations)
def user_recommendations(user_id: int, k: int = Query(10, ge=1, le=MAX_K)) -> Recommendations:
    return _out(*_model().recommend_user(user_id, k))


@app.post("/recommendations", response_model=Recommendations)
def session_recommendations(session: Session) -> Recommendations:
    return _out(*_model().recommend_items(session.recent_items, session.k))
