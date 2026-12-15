"""HTTP API for the served model, and the web player (ADR-0005, ADR-0007).

MUSIC_RECSYS_MODEL=models/knn30d.npz uvicorn music_recsys.api:app

Accounts are stored in SQLite at MUSIC_RECSYS_DB (default data/app.db).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from music_recsys.accounts import SESSION_DAYS, Account, AccountStore, AuthError
from music_recsys.browse import WEEKLY_TOP, Browser
from music_recsys.serving import KnnArtifact

MAX_K = 100
COOKIE = "mr_session"
WEB = Path(__file__).parent / "web"


class Item(BaseModel):
    item_id: int
    score: float
    title: str | None = None
    artist: str | None = None
    spotify_id: str | None = Field(None, description="Spotify track id, when known (ListenBrainz)")
    because_id: int | None = Field(None, description="profile track with the largest score term")
    because_title: str | None = None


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


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class Registration(Credentials):
    artists: list[str] = Field(default_factory=list, max_length=30)


class Me(BaseModel):
    username: str
    plays: int
    liked: int
    disliked: int
    profile: int = Field(description="tracks in the recent profile used for recommendations")


class Event(BaseModel):
    item_id: int
    kind: str = Field(pattern="^(play|skip|like|unlike|dislike|undislike)$")


class Library(BaseModel):
    recent: list[Item]
    liked: list[Item]
    disliked: list[Item]


class ArtistEntry(BaseModel):
    artist: str
    tracks: int | None = None
    tracks_in_top: int | None = None
    best_rank: int | None = None
    top_item: int


class Charts(BaseModel):
    week: list[Item]
    period: list[Item]
    artists: list[ArtistEntry]
    weekly_top: int


class SearchResult(BaseModel):
    available: bool = Field(description="false when the model stores no titles (Yambda)")
    tracks: list[Item]
    artists: list[ArtistEntry]


class ArtistPage(BaseModel):
    artist: str
    tracks: list[Item]


state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if "model" not in state:
        state["model"] = KnnArtifact.load(os.environ.get("MUSIC_RECSYS_MODEL", "models/knn30d.npz"))
    if "accounts" not in state:
        state["accounts"] = AccountStore(os.environ.get("MUSIC_RECSYS_DB", "data/app.db"))
    yield


app = FastAPI(title="music-recsys", version="1.2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


def _model() -> KnnArtifact:
    if "model" not in state:
        raise HTTPException(503, "model not loaded")
    return state["model"]


def _browser() -> Browser:
    if "browser" not in state or state["browser"].art is not _model():
        state["browser"] = Browser(_model())
    return state["browser"]


def _accounts() -> AccountStore:
    if "accounts" not in state:
        raise HTTPException(503, "account store not open")
    return state["accounts"]


def _item(i: int, s: float, because: int | None = None) -> Item:
    out = Item(item_id=i, score=s, **_model().item_info(i))
    if because is not None:
        out.because_id = because
        out.because_title = _model().item_info(because).get("title")
    return out


def _out(pairs, fallback, profile: list[int] | None = None) -> Recommendations:
    why = {} if fallback or not profile else _model().explain(profile, [i for i, _ in pairs])
    return Recommendations(items=[_item(i, s, why.get(i)) for i, s in pairs], fallback=fallback)


def _items(ids: list[int]) -> list[Item]:
    return [_item(i, 0.0) for i in ids]


def _me(mr_session: str | None) -> Account:
    acc = _accounts().account_for(mr_session)
    if acc is None:
        raise HTTPException(401, "not logged in")
    return acc


def _login(response: Response, acc: Account) -> None:
    token = _accounts().new_session(acc)
    response.set_cookie(
        COOKIE, token, max_age=SESSION_DAYS * 86_400, httponly=True, samesite="lax", path="/"
    )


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
    return _out(*_model().recommend_user(user_id, k), _model().profile_of(user_id))


@app.post("/recommendations", response_model=Recommendations)
def session_recommendations(session: Session) -> Recommendations:
    return _out(*_model().recommend_items(session.recent_items, session.k), session.recent_items)


# ---------- charts, search, artists (ADR-0007) ----------
@app.get("/charts", response_model=Charts)
def charts(k: int = Query(50, ge=1, le=MAX_K)) -> Charts:
    b = _browser()
    return Charts(
        week=_items(b.top_week(k)),
        period=_items(b.top_period(k)),
        artists=[ArtistEntry(**a) for a in b.top_artists(k)],
        weekly_top=WEEKLY_TOP,
    )


@app.get("/search", response_model=SearchResult)
def search(q: str = Query(..., min_length=1, max_length=100), k: int = Query(20, ge=1, le=50)):
    b = _browser()
    res = b.search(q, k)
    return SearchResult(
        available=b.has_metadata,
        tracks=_items(res["tracks"]),
        artists=[ArtistEntry(**a) for a in res["artists"]],
    )


@app.get("/artists", response_model=list[ArtistEntry])
def popular_artists(k: int = Query(40, ge=1, le=200)) -> list[ArtistEntry]:
    return [ArtistEntry(**a) for a in _browser().popular_artists(k)]


@app.get("/artist", response_model=ArtistPage)
def artist(name: str = Query(..., min_length=1, max_length=200), k: int = Query(50, ge=1, le=200)):
    ids = _browser().artist_tracks(name, k)
    if not ids:
        raise HTTPException(404, "artist not in catalog")
    return ArtistPage(artist=name, tracks=_items(ids))


# ---------- accounts and feedback (ADR-0007) ----------
@app.post("/auth/register", response_model=Me)
def register(body: Registration, response: Response) -> Me:
    try:
        acc = _accounts().register(body.username, body.password)
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
    for item in _browser().seed_tracks(body.artists):
        _accounts().add_event(acc, item, "seed")
    _login(response, acc)
    return _me_out(acc)


@app.post("/auth/login", response_model=Me)
def login(body: Credentials, response: Response) -> Me:
    try:
        acc = _accounts().verify(body.username, body.password)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    _login(response, acc)
    return _me_out(acc)


@app.post("/auth/logout", status_code=204)
def logout(response: Response, mr_session: str | None = Cookie(None)) -> Response:
    _accounts().end_session(mr_session)
    response.delete_cookie(COOKIE, path="/")
    response.status_code = 204
    return response


def _me_out(acc: Account) -> Me:
    fb = _accounts().feedback(acc)
    return Me(
        username=acc.username,
        plays=len(fb.plays),
        liked=len(fb.liked),
        disliked=len(fb.disliked),
        profile=len(fb.profile),
    )


@app.get("/me", response_model=Me)
def me(mr_session: str | None = Cookie(None)) -> Me:
    return _me_out(_me(mr_session))


@app.post("/me/events", status_code=204)
def add_event(event: Event, mr_session: str | None = Cookie(None)) -> Response:
    _accounts().add_event(_me(mr_session), event.item_id, event.kind)
    return Response(status_code=204)


@app.get("/me/library", response_model=Library)
def library(mr_session: str | None = Cookie(None), k: int = Query(50, ge=1, le=500)) -> Library:
    fb = _accounts().feedback(_me(mr_session))
    return Library(
        recent=_items(fb.plays[:k]), liked=_items(fb.liked[:k]), disliked=_items(fb.disliked[:k])
    )


@app.post("/me/recommendations", response_model=Recommendations)
def my_recommendations(session: Session, mr_session: str | None = Cookie(None)) -> Recommendations:
    """The account's profile plus this session's tracks, through the unchanged model."""
    fb = _accounts().feedback(_me(mr_session))
    blocked = set(fb.disliked)
    profile = [i for i in session.recent_items if i not in blocked] + fb.profile
    pairs, fallback = _model().recommend_items(profile, session.k, exclude=fb.exclude)
    return _out(pairs, fallback, profile)
