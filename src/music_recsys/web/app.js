// Web player for music-recsys (ADR-0005, ADR-0007). Calls only the service API.
// Covers are generated from the track id; tracks without a Spotify link play an illustrative clip.

const $ = (s) => document.querySelector(s);
const PREVIEW = 30; // seconds of illustrative audio per track
const fmt = (x, d = 2) => Number(x).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
const esc = (x) => String(x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

// ---------- API ----------
class HttpError extends Error {
  constructor(status, detail) {
    super(detail || `HTTP ${status}`);
    this.status = status;
  }
}
async function call(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let detail = "";
    try {
      detail = (await r.json()).detail;
    } catch {
      /* no JSON body */
    }
    throw new HttpError(r.status, typeof detail === "string" ? detail : `${path}: ${r.status}`);
  }
  return r.status === 204 ? {} : keep(await r.json());
}
const get = (path) => call(path);
function keep(j) {
  if (Array.isArray(j)) return j;
  for (const key of ["items", "tracks", "week", "period", "recent", "liked", "disliked"]) remember(j[key]);
  if (j.item_id !== undefined) remember([j]);
  return j;
}
const post = (path, body) => call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });

// ---------- deterministic randomness from the track id ----------
function hash(n) {
  let h = (Math.imul(n >>> 0, 2654435761) ^ (n >>> 16)) >>> 0;
  h = Math.imul(h ^ (h >>> 15), 2246822507) >>> 0;
  return (h ^ (h >>> 13)) >>> 0;
}
function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------- covers ----------
function palette(id) {
  const h = hash(id);
  const h1 = h % 360;
  const h2 = (h1 + 40 + ((h >>> 9) % 140)) % 360;
  return {
    c1: `hsl(${h1} 48% 26%)`,
    c2: `hsl(${h2} 72% 58%)`,
    c3: `hsl(${(h1 + 180) % 360} 62% 46%)`,
    px: `${20 + ((h >>> 3) % 60)}%`,
    py: `${15 + ((h >>> 11) % 50)}%`,
  };
}
function cover(id, cls = "") {
  const p = palette(id);
  const style = `--c1:${p.c1};--c2:${p.c2};--c3:${p.c3};--px:${p.px};--py:${p.py}`;
  return `<div class="cover ${cls}" style="${style}" data-mark="#${String(id).slice(-4)}" aria-hidden="true"></div>`;
}
const info = new Map(); // item id -> {title, artist, spotify_id} when the model stores them
function remember(items) {
  for (const it of Array.isArray(items) ? items : []) if (it?.title) info.set(it.item_id, { title: it.title, artist: it.artist, spotify_id: it.spotify_id });
  return items;
}
const title = (id) => info.get(id)?.title || `Bài #${id}`;
const artistOf = (id) => info.get(id)?.artist || "";
const hasLink = (id) => Boolean(info.get(id)?.spotify_id);

// ---------- illustrative audio: a short loop synthesized from the id ----------
const SCALES = [[0, 2, 4, 5, 7, 9, 11], [0, 2, 3, 5, 7, 8, 10], [0, 2, 3, 5, 7, 9, 10], [0, 2, 4, 7, 9, 11, 14]];
const PROGRESSIONS = [[0, 5, 3, 4], [0, 3, 4, 3], [0, 4, 5, 3], [5, 3, 0, 4], [0, 2, 5, 4]];
const midi = (m) => 440 * 2 ** ((m - 69) / 12);

function makeSong(id) {
  const r = rng(hash(id));
  const pick = (a) => a[Math.floor(r() * a.length)];
  const bpm = 84 + Math.floor(r() * 48);
  const scale = pick(SCALES);
  const prog = pick(PROGRESSIONS);
  const root = 45 + Math.floor(r() * 12);
  const note = (deg, oct = 0) => root + scale[((deg % 7) + 7) % 7] + 12 * (oct + Math.floor(deg / 7));
  const density = 0.3 + r() * 0.35;
  const lead = pick(["triangle", "square", "sawtooth"]);
  const melody = Array.from({ length: 32 }, () => (r() < density ? Math.floor(r() * 7) + pick([0, 2, 4]) : null));
  const kick = pick([[0, 8], [0, 8, 10], [0, 6, 8], [0, 4, 8, 12]]);
  const swing = r() < 0.4;
  return { bpm, stepDur: 60 / bpm / 4, prog, note, melody, kick, lead, swing };
}

class Synth {
  constructor() {
    this.ctx = null;
    this.volume = 0.6;
    this.playing = false;
    this.offset = 0;
    this.song = null;
  }
  ensure() {
    if (this.ctx) return;
    this.ctx = new (window.AudioContext || window.webkitAudioContext)();
    this.master = this.ctx.createGain();
    this.master.gain.value = this.volume * 0.55;
    this.master.connect(this.ctx.destination);
    const len = this.ctx.sampleRate;
    this.noise = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
    const d = this.noise.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
  }
  load(id) {
    this.kill();
    this.song = makeSong(id);
    this.offset = 0;
  }
  setVolume(v) {
    this.volume = v;
    if (this.master) this.master.gain.setTargetAtTime(v * 0.55, this.ctx.currentTime, 0.02);
  }
  position() {
    return this.playing ? Math.min(PREVIEW, this.ctx.currentTime - this.startRef) : this.offset;
  }
  play() {
    if (!this.song) return;
    this.ensure();
    this.ctx.resume();
    const now = this.ctx.currentTime;
    this.bus = this.ctx.createGain();
    this.bus.gain.setValueAtTime(0, now);
    this.bus.gain.linearRampToValueAtTime(1, now + 0.08);
    this.bus.connect(this.master);
    this.startRef = now - this.offset;
    this.step = Math.ceil(this.offset / this.song.stepDur);
    this.playing = true;
    this.timer = setInterval(() => this.schedule(), 25);
    this.schedule();
  }
  pause() {
    if (!this.playing) return;
    this.offset = this.position();
    this.kill();
  }
  seek(t) {
    const was = this.playing;
    this.kill();
    this.offset = Math.max(0, Math.min(PREVIEW, t));
    if (was) this.play();
  }
  kill() {
    clearInterval(this.timer);
    this.timer = null;
    if (this.bus) {
      const bus = this.bus;
      bus.gain.setTargetAtTime(0, this.ctx.currentTime, 0.015);
      setTimeout(() => bus.disconnect(), 250);
      this.bus = null;
    }
    this.playing = false;
  }
  schedule() {
    const s = this.song;
    const horizon = this.ctx.currentTime + 0.15;
    const total = Math.floor(PREVIEW / s.stepDur);
    while (this.step < total) {
      const swing = s.swing && this.step % 2 ? s.stepDur * 0.18 : 0;
      const t = this.startRef + this.step * s.stepDur + swing;
      if (t > horizon) break;
      if (t >= this.ctx.currentTime - 0.01) this.voice(this.step, t);
      this.step++;
    }
  }
  voice(step, t) {
    const s = this.song;
    const i = step % 16;
    const bar = Math.floor(step / 16);
    const deg = s.prog[bar % s.prog.length];
    const fade = t - this.startRef > PREVIEW - 2 ? Math.max(0, (PREVIEW - (t - this.startRef)) / 2) : 1;
    if (i === 0) for (const k of [0, 2, 4]) this.tone(midi(s.note(deg + k, 1)), t, s.stepDur * 16, "sine", 0.05 * fade, 1800);
    if (i % 4 === 0) this.tone(midi(s.note(deg, -1)), t, s.stepDur * 3, "triangle", 0.22 * fade, 700);
    const m = s.melody[(bar % 2) * 16 + i];
    if (m !== null) this.tone(midi(s.note(deg + m, 2)), t, s.stepDur * 1.6, s.lead, 0.055 * fade, 2600);
    if (s.kick.includes(i)) this.kick(t, 0.8 * fade);
    if (i === 4 || i === 12) this.hit(t, 0.25 * fade, 1800, 0.12);
    if (i % 2 === 0) this.hit(t, 0.07 * fade, 8000, 0.03);
  }
  tone(freq, t, dur, type, gain, cutoff) {
    const o = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    const f = this.ctx.createBiquadFilter();
    o.type = type;
    o.frequency.value = freq;
    f.type = "lowpass";
    f.frequency.value = cutoff;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(gain + 0.0001, t + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(f).connect(g).connect(this.bus);
    o.start(t);
    o.stop(t + dur + 0.05);
  }
  kick(t, gain) {
    const o = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    o.frequency.setValueAtTime(140, t);
    o.frequency.exponentialRampToValueAtTime(42, t + 0.12);
    g.gain.setValueAtTime(gain + 0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
    o.connect(g).connect(this.bus);
    o.start(t);
    o.stop(t + 0.25);
  }
  hit(t, gain, freq, dur) {
    const n = this.ctx.createBufferSource();
    const f = this.ctx.createBiquadFilter();
    const g = this.ctx.createGain();
    n.buffer = this.noise;
    f.type = freq > 4000 ? "highpass" : "bandpass";
    f.frequency.value = freq;
    g.gain.setValueAtTime(gain + 0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    n.connect(f).connect(g).connect(this.bus);
    n.start(t, Math.random() * 0.5);
    n.stop(t + dur + 0.02);
  }
}


// ---------- playback: Spotify embed when the track has a link, else the illustrative synth ----------
const spot = { api: null, ctrl: null, ready: null, playing: false, pos: 0, dur: 30, started: false, down: false, stalled: false, watch: 0 };
const SPOTIFY_LOAD_MS = 10000; // iFrame API script
const SPOTIFY_EMBED_MS = 8000; // createController callback (the embed iframe answering)
const SPOTIFY_START_MS = 6000; // play() -> first playback_update with progress
const spotifyUrl = (sid) => `https://open.spotify.com/track/${encodeURIComponent(sid)}`;
function loadSpotify() {
  if (!spot.ready) {
    spot.ready = new Promise((resolve, reject) => {
      window.onSpotifyIframeApiReady = (api) => {
        spot.api = api;
        resolve(api);
      };
      const tag = document.createElement("script");
      tag.src = "https://open.spotify.com/embed/iframe-api/v1";
      tag.async = true;
      tag.onerror = () => reject(new Error("Spotify embed API unreachable"));
      setTimeout(() => reject(new Error("Spotify embed API timeout")), SPOTIFY_LOAD_MS);
      document.body.appendChild(tag);
    });
    spot.ready.catch(() => {
      spot.down = true; // unreachable (offline, blocked): illustrative audio for the rest of the visit
    });
  }
  return spot.ready;
}
function setStalled(v) {
  if (spot.stalled === v) return;
  spot.stalled = v;
  renderNow();
}
function onSpotifyUpdate(e) {
  const d = e.data;
  spot.playing = !d.isPaused;
  spot.pos = d.position / 1000;
  if (d.duration > 0) spot.dur = d.duration / 1000;
  if (!d.isPaused && d.position > 0) {
    spot.started = true;
    setStalled(false);
  }
  if (spot.started && d.isPaused && d.duration > 0 && d.position >= d.duration - 800) {
    spot.started = false;
    next(true);
  }
  setPlayIcons();
}
async function spotifyStart(sid) {
  const api = await loadSpotify();
  const uri = `spotify:track:${sid}`;
  spot.started = false;
  spot.pos = 0;
  setStalled(false);
  if (!spot.ctrl) {
    // Some browsers load the script but block the embed iframe, so the callback never fires.
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        $("#spotify-slot").replaceChildren();
        reject(new Error("Spotify embed did not answer"));
      }, SPOTIFY_EMBED_MS);
      const el = document.createElement("div");
      $("#spotify-slot").replaceChildren(el);
      api.createController(el, { uri, width: "100%", height: 152 }, (c) => {
        clearTimeout(timer);
        spot.ctrl = c;
        c.addListener("playback_update", onSpotifyUpdate);
        resolve();
      });
    }).catch((err) => {
      spot.down = true;
      throw err;
    });
  } else {
    spot.ctrl.loadUri(uri);
  }
  spot.ctrl.play();
  // Autoplay or third-party restrictions can leave the embed loaded but silent: say so instead of waiting.
  clearTimeout(spot.watch);
  spot.watch = setTimeout(() => {
    if (player.mode === "spotify" && !spot.started && info.get(state.current)?.spotify_id === sid) setStalled(true);
  }, SPOTIFY_START_MS);
}
const player = {
  mode: "synth",
  get playing() {
    return this.mode === "spotify" ? spot.playing : synth.playing;
  },
  start(id) {
    const sid = spot.down ? null : info.get(id)?.spotify_id;
    if (sid) {
      synth.kill();
      this.mode = "spotify";
      spotifyStart(sid).catch(() => {
        toast("Không tải được trình phát Spotify; dùng âm thanh minh họa");
        if (state.current === id) {
          this.startSynth(id);
          renderNow();
          setPlayIcons();
        }
      });
    } else {
      this.startSynth(id);
    }
  },
  startSynth(id) {
    if (spot.ctrl) spot.ctrl.pause();
    clearTimeout(spot.watch);
    spot.playing = false;
    spot.stalled = false;
    this.mode = "synth";
    synth.load(id);
    synth.play();
  },
  toggle() {
    if (this.mode === "spotify") spot.ctrl?.togglePlay();
    else if (synth.playing) synth.pause();
    else synth.play();
  },
  position() {
    return this.mode === "spotify" ? spot.pos : synth.song ? synth.position() : 0;
  },
  duration() {
    return this.mode === "spotify" ? spot.dur : PREVIEW;
  },
  seek(t) {
    if (this.mode === "spotify") spot.ctrl?.seek(t);
    else synth.seek(t);
  },
};

// ---------- state ----------
// mode: "account" (signed in, feedback stored on the server), "listener" (plays as a dataset
// listener), "guest" (new listener with no history). Only "account" sends feedback to the server.
const synth = new Synth();
const state = {
  mode: "guest",
  me: null,
  user: null,
  history: [],
  historyTotal: 0,
  played: [],
  current: null,
  logged: false, // the current track's play or skip is recorded
  queue: [],
  queueFallback: true,
  view: "home",
  chartTab: "week",
  libTab: "liked",
  liked: new Set(),
  disliked: new Set(),
  hasMeta: false,
  meta: {},
};
const LOCAL = { liked: "music-recsys-liked", disliked: "music-recsys-hidden" };
function loadLocal(key) {
  try {
    return JSON.parse(localStorage.getItem(key) || "[]");
  } catch {
    return [];
  }
}
function saveLocal() {
  if (state.mode === "account") return;
  try {
    localStorage.setItem(LOCAL.liked, JSON.stringify([...state.liked]));
    localStorage.setItem(LOCAL.disliked, JSON.stringify([...state.disliked]));
  } catch {
    /* storage unavailable: kept for this visit */
  }
}

let toastTimer;
function toast(msg, undo) {
  const el = $("#toast");
  el.innerHTML = `${esc(msg)}${undo ? ` <button class="toast-undo" data-undo="${undo}">Hoàn tác</button>` : ""}`;
  el.classList.add("show");
  el.style.pointerEvents = undo ? "auto" : "none";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), undo ? 4500 : 1800);
}
const fail = (e) => toast(`Lỗi: ${e.message}`);

// ---------- feedback (ADR-0007, decision 4) ----------
async function sendEvent(id, kind) {
  if (state.mode !== "account") return;
  try {
    await post("/me/events", { item_id: id, kind });
  } catch (e) {
    if (e.status === 401) return signedOut();
    fail(e);
  }
}
async function toggleLike(id) {
  const on = !state.liked.has(id);
  if (on) {
    state.liked.add(id);
    state.disliked.delete(id);
  } else state.liked.delete(id);
  saveLocal();
  document.querySelectorAll(`[data-like="${id}"]`).forEach((b) => b.classList.toggle("on", on));
  toast(on ? `Đã thích ${title(id)}` : `Đã bỏ thích ${title(id)}`);
  await sendEvent(id, on ? "like" : "unlike");
  afterFeedback();
}
async function hide(id) {
  state.disliked.add(id);
  state.liked.delete(id);
  saveLocal();
  state.queue = state.queue.filter((it) => it.item_id !== id);
  renderQueue();
  if (state.view !== "library")
    document.querySelectorAll(`.view .card[data-open="${id}"], .view .track-row[data-play="${id}"], #history .track-row[data-play="${id}"]`).forEach((el) => (el.closest("li") || el).remove());
  toast(`Đã ẩn ${title(id)}: sẽ không gợi ý lại`, id);
  if (state.current === id) {
    state.logged = true; // hidden, not played or skipped
    next();
  }
  await sendEvent(id, "dislike");
  afterFeedback();
}
async function unhide(id) {
  state.disliked.delete(id);
  saveLocal();
  toast(`Đã hiện lại ${title(id)}`);
  await sendEvent(id, "undislike");
  afterFeedback();
}
function afterFeedback() {
  refreshQueue().catch(fail);
  if (state.view === "library") renderLibrary();
  refreshStats();
}
function logPlay(kind) {
  if (state.logged || state.current === null) return;
  state.logged = true;
  sendEvent(state.current, kind).then(() => kind === "play" && refreshHistory());
}

// ---------- rendering helpers ----------
const reason = (it) => (it.because_id != null ? `Vì bạn đã nghe ${it.because_title || title(it.because_id)}` : "");
function card(item, sub) {
  const id = item.item_id;
  const on = id === state.current;
  const why = sub === undefined ? reason(item) : sub;
  return `<div class="card${on ? " playing" : ""}" data-open="${id}" role="button" tabindex="0">
    ${cover(id)}
    <button class="fab" data-play="${id}" aria-label="Phát ${esc(title(id))}"><span class="ico ${on && player.playing ? "ico-pause" : "ico-play"}"></span></button>
    <div class="card-title">${esc(title(id))}</div>
    <div class="card-sub">${esc(artistOf(id) || "")}</div>
    ${why ? `<div class="card-why">${esc(why)}</div>` : ""}
  </div>`;
}
function row(item, i, opts = {}) {
  const id = item.item_id;
  const liked = state.liked.has(id);
  const sub = opts.sub ?? (reason(item) || artistOf(id));
  const extra = opts.unhide
    ? `<button class="pill-btn" data-unhide="${id}">Hiện lại</button>`
    : `<button class="hide-btn" data-hide="${id}" aria-label="Không quan tâm" title="Không quan tâm"><span class="ico ico-ban"></span></button>`;
  return `<li><div class="track-row${id === state.current ? " playing" : ""}" data-play="${id}" role="button" tabindex="0">
    <span class="t-num">${i === undefined ? "" : i + 1}</span>
    ${cover(id, i === undefined ? "xs" : "sm")}
    <span><div class="t-title">${esc(title(id))}${hasLink(id) ? ' <span class="link-dot" title="Có link Spotify"></span>' : ""}</div><div class="t-sub">${esc(opts.artistLine ? artistOf(id) : sub)}</div></span>
    ${extra}
    <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>
  </div></li>`;
}
function section(head, sub, body, more) {
  return `<section class="section"><div class="section-head"><h2>${head}</h2>${more || ""}</div>${sub ? `<p class="section-sub">${sub}</p>` : ""}${body}</section>`;
}
const visible = (items) => items.filter((it) => !state.disliked.has(it.item_id));
const grid = (items, sub) => {
  const xs = visible(items);
  return xs.length ? `<div class="grid">${xs.map((it) => card(it, sub)).join("")}</div>` : `<p class="empty">Không có bài nào.</p>`;
};
const list = (items, opts) => {
  const xs = opts?.unhide ? items : visible(items);
  return xs.length ? `<ol class="track-list">${xs.map((it, i) => row(it, opts?.numbered === false ? undefined : i, opts)).join("")}</ol>` : `<p class="empty">${opts?.empty ?? "Không có bài nào."}</p>`;
};
const artistChip = (a, sub) =>
  `<button class="artist-chip" data-artist="${esc(a.artist)}">${cover(a.top_item, "xs")}<span><span class="t-title">${esc(a.artist)}</span><span class="t-sub">${esc(sub)}</span></span></button>`;
function setHero(color) {
  $("#main").style.setProperty("--hero", color);
}

// ---------- recommendations for the current mode ----------
function sessionSeeds() {
  return [...new Set([...state.played].reverse())].slice(0, 10);
}
async function recommend(k, extraSeeds = []) {
  if (state.mode === "account") {
    const res = await post("/me/recommendations", { recent_items: [...extraSeeds, ...sessionSeeds()], k: k + state.disliked.size });
    return { ...res, items: visible(res.items).slice(0, k) };
  }
  const seeds = [...new Set([...extraSeeds, ...sessionSeeds(), ...state.history.slice(0, 40)])];
  let res;
  if (state.mode === "listener" && !extraSeeds.length && !state.played.length) res = await get(`/users/${state.user}/recommendations?k=${k + state.disliked.size}`);
  else if (seeds.length) res = await post("/recommendations", { recent_items: seeds, k: k + state.disliked.size });
  else res = await get(`/popular?k=${k + state.disliked.size}`);
  return { ...res, items: visible(res.items).slice(0, k) };
}

// ---------- views ----------
async function renderHome() {
  setHero("#1f3b2b");
  const last = state.played.at(-1);
  const jobs = [recommend(12), get("/charts?k=12")];
  if (last !== undefined) jobs.push(post("/recommendations", { recent_items: [last], k: 12 }));
  const [mine, charts, because] = await Promise.all(jobs);
  if (state.view !== "home") return;
  const fresh = mine.fallback;
  let html = section(
    fresh ? "Bắt đầu từ những bài đang thịnh hành" : "Dành cho bạn",
    fresh
      ? state.mode === "account"
        ? "Nghe, thích hoặc chọn nghệ sĩ để nhận gợi ý riêng."
        : "Chưa có lịch sử nghe: đây là các bài đang thịnh hành."
      : state.mode === "account"
        ? "Dựa trên những bài bạn nghe, thích và nghệ sĩ bạn chọn."
        : "Dựa trên những bài người nghe này nghe gần đây.",
    grid(mine.items, fresh ? "" : undefined),
  );
  if (because) {
    const xs = visible(because.items).filter((it) => it.item_id !== last).slice(0, 6);
    html += section(`Vì bạn vừa nghe ${esc(title(last))}`, "Thường được nghe cùng bài này.", grid(xs, ""));
  }
  html += section("Thịnh hành tuần này", "", grid(charts.week.slice(0, 6), ""), `<button class="more" data-go="charts">Xem bảng xếp hạng</button>`);
  if (charts.artists.length)
    html += section("Nghệ sĩ nổi bật", "", `<div class="artist-grid">${charts.artists.slice(0, 8).map((a) => artistChip(a, `${a.tracks_in_top} bài trong top ${charts.weekly_top}`)).join("")}</div>`);
  if (state.played.length) {
    const recent = sessionSeeds().slice(0, 6).map((id) => ({ item_id: id, score: 0 }));
    html += section("Nghe lại", "", grid(recent, ""));
  }
  $("#view").innerHTML = html;
}

async function renderCharts() {
  setHero("#4a2a1f");
  const c = await get("/charts?k=50");
  if (state.view !== "charts") return;
  const tabs = [
    ["week", "Top tuần"],
    ["period", "Top toàn kỳ"],
    ["artists", "Nghệ sĩ"],
  ];
  const head = `<div class="tabs">${tabs.map(([k, l]) => `<button class="tab${state.chartTab === k ? " active" : ""}" data-chart="${k}">${l}</button>`).join("")}</div>`;
  let body;
  if (state.chartTab === "artists")
    body = c.artists.length
      ? `<p class="section-sub">Xếp theo số bài của nghệ sĩ trong top ${c.weekly_top} tuần này.</p><ol class="artist-list">${c.artists.map((a, i) => `<li><span class="t-num">${i + 1}</span>${artistChip(a, `${a.tracks_in_top} bài trong top ${c.weekly_top} · cao nhất #${a.best_rank}`)}</li>`).join("")}</ol>`
      : `<p class="empty">Mô hình này không có tên nghệ sĩ.</p>`;
  else {
    const sub = state.chartTab === "week" ? "50 bài được nghe nhiều nhất 7 ngày qua." : "50 bài được nghe nhiều nhất trong toàn bộ khoảng dữ liệu.";
    body = `<p class="section-sub">${sub}</p>${list(c[state.chartTab], { artistLine: true })}`;
  }
  $("#view").innerHTML = section("Bảng xếp hạng", "", head + body);
}

let searchTimer;
function renderSearch() {
  setHero("#2b2b3f");
  $("#view").innerHTML = section(
    "Tìm kiếm",
    state.hasMeta ? "" : "Mô hình này chỉ có ID ẩn danh: tìm theo số ID của bài.",
    `<form class="search-box" id="search-form"><input id="search-input" type="search" autocomplete="off" placeholder="${state.hasMeta ? "Tên bài hoặc nghệ sĩ" : "ID bài, ví dụ 12345"}" aria-label="Tìm kiếm"><button>Tìm</button></form><div id="search-results"></div>`,
  );
  const input = $("#search-input");
  input.focus();
  const run = () => runSearch(input.value.trim()).catch(fail);
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(run, 250);
  });
  $("#search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    run();
  });
  runSearch("").catch(fail);
}
async function runSearch(q) {
  const out = $("#search-results");
  if (!q) {
    const c = await get("/charts?k=8");
    if (state.view === "search" && !$("#search-input").value.trim()) out.innerHTML = section("Đang thịnh hành", "", grid(c.week, ""));
    return;
  }
  let html = "";
  if (/^\d+$/.test(q)) html += `<p><button class="pill-btn" data-open="${q}">Mở bài #${q}</button></p>`;
  if (state.hasMeta) {
    const r = await get(`/search?q=${encodeURIComponent(q)}&k=20`);
    if (state.view !== "search" || $("#search-input").value.trim() !== q) return;
    if (r.artists.length) html += section("Nghệ sĩ", "", `<div class="artist-grid">${r.artists.map((a) => artistChip(a, `${a.tracks} bài`)).join("")}</div>`);
    html += section("Bài hát", "", list(r.tracks, { artistLine: true, empty: `Không tìm thấy “${esc(q)}”.` }));
  }
  out.innerHTML = html;
}

async function renderArtist(name) {
  setHero("#203a4a");
  const a = await get(`/artist?name=${encodeURIComponent(name)}&k=50`);
  if (state.view !== "artist") return;
  const first = visible(a.tracks)[0];
  $("#view").innerHTML = `
    <div class="hero">${cover(a.tracks[0]?.item_id ?? 0)}<div>
      <div class="hero-kicker">Nghệ sĩ</div>
      <h1>${esc(a.artist)}</h1>
      <div class="hero-meta">${a.tracks.length} bài trong thư viện, xếp theo độ phổ biến</div>
    </div></div>
    <div class="actions">${first ? `<button class="big-play" data-play="${first.item_id}" aria-label="Phát"><span class="ico ico-play"></span></button>` : ""}</div>
    ${section("Bài nổi bật", "", list(a.tracks, { artistLine: false, sub: "" }))}`;
}

async function renderTrack(id) {
  setHero(palette(id).c1);
  const [sim, self] = await Promise.all([post("/recommendations", { recent_items: [id], k: 10 }), get(`/items/${id}`)]);
  if (state.view !== "track") return;
  const liked = state.liked.has(id);
  const playingThis = state.current === id && player.playing;
  const artist = self.artist;
  $("#view").innerHTML = `
    <div class="hero">${cover(id)}<div>
      <div class="hero-kicker">Bài hát</div>
      <h1>${esc(title(id))}</h1>
      <div class="hero-meta">${artist ? `<button class="link-btn inline" data-artist="${esc(artist)}">${esc(artist)}</button> · ` : ""}${hasLink(id) ? "phát qua Spotify" : `${PREVIEW} giây âm thanh minh họa`}</div>
    </div></div>
    <div class="actions">
      <button class="big-play" data-play="${id}" aria-label="Phát"><span class="ico ${playingThis ? "ico-pause" : "ico-play"}"></span></button>
      <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>
      <button class="hide-btn" data-hide="${id}" aria-label="Không quan tâm" title="Không quan tâm"><span class="ico ico-ban"></span></button>
    </div>
    ${section("Bài tương tự", sim.fallback ? "Chưa đủ dữ liệu về bài này: hiển thị bài đang thịnh hành." : "Thường được nghe cùng bài này.", list(sim.items, { artistLine: true }))}`;
}

async function renderLibrary() {
  setHero("#3b2a6b");
  const tabs = [
    ["liked", "Đã thích"],
    ["recent", "Nghe gần đây"],
    ["disliked", "Đã ẩn"],
  ];
  const head = `<div class="tabs">${tabs.map(([k, l]) => `<button class="tab${state.libTab === k ? " active" : ""}" data-lib="${k}">${l}</button>`).join("")}</div>`;
  let lib;
  if (state.mode === "account") lib = await get("/me/library?k=200");
  else {
    const ids = (s) => [...s].reverse().map((id) => ({ item_id: id, score: 0 }));
    lib = { liked: ids(state.liked), disliked: ids(state.disliked), recent: sessionSeeds().map((id) => ({ item_id: id, score: 0 })) };
    await Promise.all([...state.liked, ...state.disliked].filter((id) => !info.has(id)).slice(0, 50).map((id) => get(`/items/${id}`).catch(() => null)));
  }
  if (state.view !== "library") return;
  const note = state.mode === "account" ? "Lưu trong tài khoản của bạn và được dùng để gợi ý." : "Chế độ khách: lưu trong trình duyệt này, chỉ dùng để lọc danh sách. Đăng nhập để lưu và cá nhân hóa.";
  const t = state.libTab;
  const empty = { liked: "Chưa có bài nào. Bấm trái tim ở một bài để lưu.", recent: "Chưa nghe bài nào.", disliked: "Chưa ẩn bài nào." }[t];
  $("#view").innerHTML = section("Thư viện", note, head + list(lib[t], { artistLine: true, unhide: t === "disliked", empty }));
}

let detailId = null;
function go(view, arg) {
  state.view = view;
  if (view === "track" || view === "artist") detailId = arg;
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $("#main").scrollTop = 0;
  rerender();
}
function rerender() {
  const v = state.view;
  const views = { home: renderHome, charts: renderCharts, search: renderSearch, library: renderLibrary, track: () => renderTrack(detailId), artist: () => renderArtist(detailId) };
  Promise.resolve((views[v] || renderHome)()).catch(fail);
}

// ---------- modes, history, queue ----------
function setModeUI() {
  const acc = state.mode === "account";
  $("#account-box").hidden = !acc;
  $("#guest-box").hidden = acc;
  if (acc) {
    $("#account-name").textContent = state.me.username;
    $("#avatar").textContent = state.me.username[0].toUpperCase();
  }
}
async function refreshStats() {
  if (state.mode !== "account") return;
  try {
    state.me = await get("/me");
    $("#account-stats").textContent = `${state.me.plays} bài đã nghe · ${state.me.liked} đã thích`;
  } catch (e) {
    if (e.status === 401) signedOut();
  }
}
async function refreshHistory() {
  if (state.mode !== "account") return;
  const lib = await get("/me/library?k=40");
  state.history = lib.recent.map((it) => it.item_id);
  renderHistory();
  refreshStats();
}
function renderHistory() {
  $("#history-count").textContent = state.historyTotal ? `· ${state.historyTotal}` : "";
  $("#history").innerHTML = state.history.length
    ? state.history.slice(0, 40).map((id) => row({ item_id: id, score: 0 }, undefined, { artistLine: true })).join("")
    : `<li class="empty">Chưa có lượt nghe.</li>`;
}
async function enterAccount(me) {
  state.mode = "account";
  state.me = me;
  state.user = null;
  state.played = [];
  const lib = await get("/me/library?k=500");
  state.liked = new Set(lib.liked.map((it) => it.item_id));
  state.disliked = new Set(lib.disliked.map((it) => it.item_id));
  state.history = lib.recent.map((it) => it.item_id);
  state.historyTotal = 0;
  setModeUI();
  $("#greeting").textContent = `Xin chào, ${me.username}`;
  $("#who").textContent = "";
  renderHistory();
  refreshStats();
  await refreshQueue();
  go("home");
}
async function selectUser(id) {
  state.mode = id === null ? "guest" : "listener";
  state.me = null;
  state.user = id;
  state.liked = new Set(loadLocal(LOCAL.liked));
  state.disliked = new Set(loadLocal(LOCAL.disliked));
  setModeUI();
  document.querySelectorAll("#listeners .chip").forEach((c) => c.classList.toggle("active", Number(c.dataset.user) === id));
  $("#guest").classList.toggle("active", id === null);
  if (id === null) {
    state.history = [];
    state.historyTotal = 0;
    $("#greeting").textContent = "Xin chào";
    $("#who").textContent = "Khách · người mới, chưa có lịch sử nghe";
  } else {
    const h = await get(`/users/${id}/history?k=200`);
    state.history = h.items;
    state.historyTotal = h.total;
    $("#greeting").textContent = `Xin chào, người nghe #${id}`;
    $("#who").textContent = h.known ? `Khách · đóng vai người nghe #${id}` : "User id không có trong dữ liệu";
  }
  renderHistory();
  state.played = [];
  await refreshQueue();
  go("home");
}
async function refreshQueue() {
  const res = await recommend(20);
  const heard = new Set(state.played);
  state.queue = res.items.filter((it) => !heard.has(it.item_id) && it.item_id !== state.current);
  state.queueFallback = res.fallback;
  const badge = $("#queue-badge");
  badge.textContent = state.queueFallback ? "Thịnh hành" : "Cá nhân hóa";
  badge.className = `badge ${state.queueFallback ? "fallback" : "personal"}`;
  $("#queue-why").textContent = state.queueFallback ? "Đang thịnh hành tuần này." : "Dựa trên bài đang nghe và lịch sử của bạn.";
  renderQueue();
}
function renderQueue() {
  $("#queue").innerHTML = state.queue.length ? state.queue.map((it, i) => row(it, i)).join("") : `<li class="empty">Hàng đợi trống.</li>`;
}

// ---------- player ----------
function renderNow() {
  const id = state.current;
  if (id === null) {
    $("#now-card").innerHTML = `<p class="empty">Chọn một bài để phát. Hàng đợi bên dưới đổi theo từng bài bạn nghe.</p>`;
    $("#player-left").innerHTML = "";
    return;
  }
  const sid = info.get(id)?.spotify_id;
  const link = Boolean(sid) && !spot.down;
  const open = sid ? ` · <a class="open-spotify" href="${spotifyUrl(sid)}" target="_blank" rel="noopener">Mở trên Spotify ↗</a>` : "";
  const sub = link ? `Phát qua Spotify${open}` : `Âm thanh minh họa ${PREVIEW} giây${open}`;
  const warn =
    link && spot.stalled
      ? `<div class="stall" role="status">Spotify chưa phát được trong trình duyệt này (thường do chặn tự phát hoặc chặn khung nhúng/cookie bên thứ ba). Bấm ▶ trong khung Spotify, mở bài trên Spotify, hoặc <button class="stall-btn" data-synth>Dùng âm thanh minh họa</button></div>`
      : "";
  const artist = artistOf(id);
  $("#now-card").innerHTML = `${link ? "" : cover(id)}<div class="now-title">${esc(title(id))}</div><div class="now-sub">${artist ? `<button class="link-btn inline" data-artist="${esc(artist)}">${esc(artist)}</button>` : ""}</div><div class="now-sub">${sub}</div>${warn}`;
  $("#spotify-slot").hidden = !link;
  $(".note").textContent = link ? "Phát qua Spotify" : "Âm thanh minh họa";
  const liked = state.liked.has(id);
  $("#player-left").innerHTML = `${cover(id, "sm")}<div class="meta"><div class="t-title">${esc(title(id))}</div><div class="t-sub">${esc(artist)}</div></div>
    <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>
    <button class="hide-btn" data-hide="${id}" aria-label="Không quan tâm" title="Không quan tâm"><span class="ico ico-ban"></span></button>`;
}
function setPlayIcons() {
  const playing = player.playing;
  $("#btn-play .ico").className = `ico ${playing ? "ico-pause" : "ico-play"}`;
  $("#btn-play").setAttribute("aria-label", playing ? "Tạm dừng" : "Phát");
  document.querySelectorAll(".fab .ico, .big-play .ico").forEach((el) => {
    const id = Number(el.closest("[data-play]").dataset.play);
    el.className = `ico ${playing && id === state.current ? "ico-pause" : "ico-play"}`;
  });
  document.querySelectorAll(".card, .track-row").forEach((el) => {
    const id = Number(el.dataset.open ?? el.dataset.play);
    el.classList.toggle("playing", id === state.current);
  });
}

async function play(id) {
  if (id === state.current) {
    togglePlay();
    return;
  }
  if (state.current !== null && !state.logged) logPlay(player.position() >= 10 ? "play" : "skip");
  state.current = id;
  state.logged = false;
  if (state.played.at(-1) !== id) state.played.push(id);
  renderNow();
  player.start(id);
  setPlayIcons();
  try {
    await refreshQueue();
    if (state.view === "home") await renderHome();
    setPlayIcons();
  } catch (e) {
    fail(e);
  }
}
function togglePlay() {
  if (state.current === null) {
    const first = state.queue[0];
    if (first) play(first.item_id);
    return;
  }
  player.toggle();
  setPlayIcons();
}
function next(ended = false) {
  if (ended === true) logPlay("play");
  const first = state.queue.find((it) => it.item_id !== state.current);
  if (first) play(first.item_id);
}
function prev() {
  if (player.position() > 3 || state.played.length < 2) {
    player.seek(0);
    return;
  }
  const back = state.played[state.played.length - 2];
  state.played.splice(-2, 2);
  logPlay(player.position() >= 10 ? "play" : "skip");
  state.current = null;
  play(back);
}

function tick() {
  const pos = state.current === null ? 0 : player.position();
  const dur = player.duration();
  const seek = $("#seek");
  seek.max = dur;
  $("#t-dur").textContent = clock(dur);
  if (document.activeElement !== seek) seek.value = pos;
  seek.style.setProperty("--fill", `${(pos / dur) * 100}%`);
  $("#t-cur").textContent = clock(pos);
  if (!state.logged && pos >= 10) logPlay("play");
  if (player.mode === "synth" && synth.playing && pos >= PREVIEW - 0.05) next(true);
  requestAnimationFrame(tick);
}

// ---------- auth ----------
let authTab = "login";
let picked = new Set();
function openAuth(tab = "login") {
  setAuthTab(tab);
  $("#auth-step-1").hidden = false;
  $("#auth-step-2").hidden = true;
  $("#auth-error").textContent = "";
  $("#auth").hidden = false;
  $("#auth-user").focus();
}
function closeAuth() {
  $("#auth").hidden = true;
}
function setAuthTab(tab) {
  authTab = tab;
  document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b.dataset.authTab === tab));
  $("#auth-submit").textContent = tab === "login" ? "Đăng nhập" : "Tiếp tục";
  $("#auth-pass").autocomplete = tab === "login" ? "current-password" : "new-password";
  $("#auth-hint").hidden = tab === "login";
  $("#auth-error").textContent = "";
}
const AUTH_MSG = {
  "wrong username or password": "Sai tên đăng nhập hoặc mật khẩu.",
  "username already taken": "Tên đăng nhập đã có người dùng.",
};
const authMsg = (e) => AUTH_MSG[e.message] || (e.status === 422 ? "Thông tin chưa hợp lệ." : e.message);
async function submitAuth(e) {
  e.preventDefault();
  const username = $("#auth-user").value.trim();
  const password = $("#auth-pass").value;
  $("#auth-error").textContent = "";
  if (authTab === "login") {
    try {
      const me = await post("/auth/login", { username, password });
      closeAuth();
      $("#auth-pass").value = "";
      await enterAccount(me);
      toast(`Đã đăng nhập: ${me.username}`);
    } catch (err) {
      $("#auth-error").textContent = authMsg(err);
    }
    return;
  }
  if (!/^[A-Za-z0-9_.-]{3,32}$/.test(username)) return ($("#auth-error").textContent = "Tên 3–32 ký tự: chữ, số, _ . -");
  if (password.length < 8) return ($("#auth-error").textContent = "Mật khẩu tối thiểu 8 ký tự.");
  picked = new Set();
  const artists = state.hasMeta ? await get("/artists?k=40") : [];
  if (!artists.length) return register([]);
  $("#artist-picks").innerHTML = artists.map((a) => `<button type="button" class="pick" data-pick="${esc(a.artist)}">${cover(a.top_item, "xs")}<span>${esc(a.artist)}</span></button>`).join("");
  $("#artist-count").textContent = "Chưa chọn nghệ sĩ nào.";
  $("#reg-error").textContent = "";
  $("#auth-step-1").hidden = true;
  $("#auth-step-2").hidden = false;
}
async function register(artists) {
  try {
    const me = await post("/auth/register", { username: $("#auth-user").value.trim(), password: $("#auth-pass").value, artists });
    closeAuth();
    $("#auth-pass").value = "";
    await enterAccount(me);
    toast(`Chào mừng ${me.username}!`);
  } catch (err) {
    const target = $("#auth-step-2").hidden ? "#auth-error" : "#reg-error";
    $(target).textContent = authMsg(err);
  }
}
async function logout() {
  try {
    await post("/auth/logout");
  } catch {
    /* already signed out */
  }
  signedOut();
}
function signedOut() {
  if (state.mode !== "account") return;
  state.mode = "guest";
  toast("Đã đăng xuất");
  startGuest().catch(fail);
}

// ---------- about the model ----------
function renderAbout() {
  const m = state.meta;
  const n = (x) => Number(x ?? 0).toLocaleString("vi-VN");
  $("#about-body").innerHTML = `
    <p><b>Dữ liệu:</b> ${esc(m.dataset ?? "Yambda")} · ${n(m.catalog_size)} bài trong catalog.${m.demo ? ' <b class="warn">Mô hình demo trên dữ liệu tổng hợp.</b>' : ""}</p>
    <p><b>Mô hình:</b> ${esc(m.model ?? "item kNN")}. Mỗi bài có ${m.k ?? 50} bài láng giềng gần nhất theo độ tương đồng cosine trên lượt nghe ${m.recent_days ?? 30} ngày gần nhất. Điểm của một bài gợi ý là tổng độ tương đồng từ các bài trong hồ sơ của bạn; bài đã nghe bị loại.</p>
    <p><b>Khi chưa có lịch sử:</b> danh sách phổ biến 7 ngày (fallback).</p>
    <p><b>Lý do gợi ý</b> (“Vì bạn đã nghe X”): X là bài trong hồ sơ đóng góp phần lớn nhất vào điểm của bài được gợi ý.</p>
    <p><b>Phản hồi:</b> thích thêm bài vào hồ sơ; “không quan tâm” loại bài khỏi hồ sơ và không gợi ý lại; bỏ qua trước 10 giây thì không gợi ý lại trong 7 ngày. Phản hồi chỉ đổi đầu vào của mô hình, không huấn luyện lại mô hình.</p>
    ${m.m7_test_outcome ? `<p><b>Kiểm định M7 trên ListenBrainz:</b> ${esc(m.m7_test_outcome)}.</p>` : ""}
    <p class="muted">Chi tiết và số đo: README, model card và báo cáo trong repo.</p>`;
}

// ---------- events ----------
document.addEventListener("click", (e) => {
  const t = e.target;
  if (t.closest("[data-synth]")) {
    spot.down = true; // the user chose illustrative audio for the rest of the visit
    if (state.current !== null) player.startSynth(state.current);
    renderNow();
    setPlayIcons();
    return;
  }
  const act = (sel, fn) => {
    const el = t.closest(sel);
    if (!el) return false;
    e.stopPropagation();
    fn(el);
    return true;
  };
  if (act("[data-like]", (el) => toggleLike(Number(el.dataset.like)))) return;
  if (act("[data-hide]", (el) => hide(Number(el.dataset.hide)))) return;
  if (act("[data-unhide]", (el) => unhide(Number(el.dataset.unhide)))) return;
  if (act("[data-undo]", (el) => unhide(Number(el.dataset.undo)))) return;
  if (act("[data-artist]", (el) => go("artist", el.dataset.artist))) return;
  if (act("[data-chart]", (el) => ((state.chartTab = el.dataset.chart), renderCharts().catch(fail)))) return;
  if (act("[data-lib]", (el) => ((state.libTab = el.dataset.lib), renderLibrary().catch(fail)))) return;
  if (act("[data-go]", (el) => go(el.dataset.go))) return;
  if (act("[data-auth-tab]", (el) => setAuthTab(el.dataset.authTab))) return;
  if (
    act("[data-pick]", (el) => {
      const a = el.dataset.pick;
      if (picked.has(a)) picked.delete(a);
      else picked.add(a);
      el.classList.toggle("on", picked.has(a));
      $("#artist-count").textContent = picked.size ? `Đã chọn ${picked.size} nghệ sĩ.` : "Chưa chọn nghệ sĩ nào.";
    })
  )
    return;
  if (act("[data-play]", (el) => play(Number(el.dataset.play)))) return;
  if (act("[data-open]", (el) => go("track", Number(el.dataset.open)))) return;
  act(".nav-item", (el) => go(el.dataset.view));
});
document.addEventListener("keydown", (e) => {
  const typing = ["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName);
  if (!$("#auth").hidden) return;
  if (e.code === "Space" && !typing) {
    e.preventDefault();
    togglePlay();
  } else if (e.key === "Enter" && !typing) {
    const el = document.activeElement?.closest?.("[data-open], [data-play]");
    if (el) el.click();
  }
});
$("#btn-play").addEventListener("click", togglePlay);
$("#btn-next").addEventListener("click", () => next());
$("#btn-prev").addEventListener("click", prev);
$("#seek").addEventListener("input", (e) => player.seek(Number(e.target.value)));
$("#volume").addEventListener("input", (e) => {
  synth.setVolume(Number(e.target.value));
  e.target.style.setProperty("--fill", `${e.target.value * 100}%`);
});
$("#volume").style.setProperty("--fill", "60%");
$("#user-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const id = parseInt($("#user-input").value, 10);
  if (Number.isFinite(id) && id >= 0) selectUser(id).catch(fail);
});
$("#guest").addEventListener("click", () => selectUser(null).catch(fail));
$("#open-auth").addEventListener("click", () => openAuth("login"));
$("#logout").addEventListener("click", logout);
$("#auth-form").addEventListener("submit", submitAuth);
$("#auth-guest").addEventListener("click", () => {
  closeAuth();
  if (state.mode !== "account" && state.user === null && !state.started) startGuest().catch(fail);
});
$("#reg-back").addEventListener("click", () => {
  $("#auth-step-1").hidden = false;
  $("#auth-step-2").hidden = true;
});
$("#reg-submit").addEventListener("click", () => register([...picked]));
$("#about-btn").addEventListener("click", () => {
  renderAbout();
  $("#about").showModal();
});

// ---------- start ----------
let listenersLoaded = false;
async function startGuest() {
  state.started = true;
  if (!listenersLoaded) {
    const { users } = await get("/users/sample?n=6");
    $("#listeners").innerHTML = users.map((u) => `<button class="chip" role="listitem" data-user="${u.user_id}">#${u.user_id}<small>${u.recent_tracks} bài</small></button>`).join("");
    document.querySelectorAll("#listeners .chip").forEach((c) => c.addEventListener("click", () => selectUser(Number(c.dataset.user)).catch(fail)));
    listenersLoaded = true;
    state.sampleUser = users.length ? users[Math.floor(users.length / 2)].user_id : null;
  }
  await selectUser(state.sampleUser ?? null);
}
async function start() {
  $("#t-dur").textContent = clock(PREVIEW);
  renderNow();
  try {
    const health = await get("/health");
    state.meta = health.model || {};
    const probe = await get("/search?q=a&k=1").catch(() => ({ available: false }));
    state.hasMeta = Boolean(probe.available);
  } catch (e) {
    $("#view").innerHTML = `<p class="empty">Không tải được mô hình (${esc(e.message)}). Kiểm tra biến MUSIC_RECSYS_MODEL.</p>`;
    requestAnimationFrame(tick);
    return;
  }
  try {
    const me = await get("/me");
    state.started = true;
    await enterAccount(me);
  } catch (e) {
    if (e.status !== 401) fail(e);
    await startGuest().catch(fail);
    openAuth("login");
  }
  requestAnimationFrame(tick);
}
start();
