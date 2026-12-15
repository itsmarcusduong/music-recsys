# ADR-0007: Product features in the web player, model unchanged

Status: Accepted (2026-12-15).

## Context
The M6 web player ([ADR-0005](ADR-0005-web-demo.md)) shows the evaluated model to a reviewer: pick a
listener, see recommendations, play tracks. With the ListenBrainz artifact
([ADR-0006](ADR-0006-second-dataset-listenbrainz.md)) tracks have titles, artists and Spotify links, so
the page can behave like a music app for a person who signs in, listens, likes and skips. The owner
asked for sign-in, charts, search, onboarding and feedback, and for the kNN wording to leave the main
screens. The owner also chose not to change how the model ranks tracks in this milestone.

## Decision
1. **The model is unchanged.** Every list still comes from the M4 item kNN (ADR-0004) or its
   popularity fallback, through `KnnArtifact`. Features below only choose the *input profile* and the
   *excluded tracks*, which the evaluated model already takes as inputs. No number in the README,
   report or model card changes, and nothing stored by the app is used for evaluation or training
   (ADR-0002).
2. **Accounts.** Local accounts in SQLite at `MUSIC_RECSYS_DB` (default `data/app.db`, git-ignored).
   Username 3–32 characters `[a-z0-9_.-]`, password at least 8 characters. Passwords are hashed with
   `hashlib.scrypt` (n = 2^14, r = 8, p = 1, 16-byte random salt) and compared in constant time. A
   login creates a random 32-byte token; the database keeps only its SHA-256; the browser gets it in an
   `HttpOnly`, `SameSite=Lax` cookie valid 30 days. Logging out deletes the session. This is a local
   demo: no e-mail, no password reset, no rate limit, no HTTPS of its own.
3. **Guest mode.** Without an account the page plays as one of the dataset's listeners, as in M6;
   likes and "not interested" stay in the browser.
4. **Feedback rules for an account** (events with a timestamp):
   - *play*: logged once a track has played 10 s or reached its end;
   - *skip*: the listener moves on before 10 s; the track is not recommended again for 7 days and is
     not added to the profile;
   - *like*: adds the track to the profile; *unlike* removes it;
   - *not interested*: removes the track from the profile and never recommends it again; undo
     restores it.
   - Profile = tracks played, liked or picked at onboarding in the last 30 days (the model's recent
     window) plus the tracks of the current session, minus "not interested". Excluded = every track
     ever played, liked or picked, plus "not interested" and skips of the last 7 days. An empty
     profile gets the 7-day popularity list without excluded tracks.
5. **Onboarding.** A new account may pick artists from the most popular catalog artists. The three
   most popular catalog tracks of each picked artist enter the profile as onboarding picks.
6. **Charts** use only what the artifact stores, without counts: top of the week = the fallback list
   (7-day popularity order); top of the period = catalog order (popularity over the training window);
   artists = number of their tracks in the weekly top 200, ties by best rank.
7. **Search** matches the query against titles and artists after lower-casing and removing accents;
   a numeric query also opens that track id.
8. **Reasons.** For each recommended track the page names the profile track with the largest
   similarity contribution to its score (`neigh_sim` of that pair). This is an exact decomposition of
   the model's score into its largest term, not a separate model.
9. The kNN description, scores and model metadata move to an "About the model" dialog.

## Consequences
- The app shows behaviour, not quality, as in M6; feedback improves the input of the evaluated model,
  but whether it improves recommendations is **not measured**. Measuring it needs logged
  interactions from real users and a protocol, which this project does not have.
- Changing the ranking itself (diversity, feedback weights, re-ranking) is a model change: a new
  protocol and offline evaluation before it is served.
- Accounts hold personal data (usernames, listening events). The database stays on the machine that
  runs the server and is never committed.
