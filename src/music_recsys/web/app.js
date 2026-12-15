// Web player demo for music-recsys (ADR-0005). Calls only the service API.
// Yambda tracks are anonymous ids with no audio: covers and sound are generated from the id.

const $ = (s) => document.querySelector(s);
const PREVIEW = 30; // seconds of illustrative audio per track
const fmt = (x, d = 2) => Number(x).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
const esc = (x) => String(x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

// ---------- API ----------
async function get(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return keep(await r.json());
}
function keep(j) {
  remember(j.items);
  remember(j.tracks);
  return j;
}
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return keep(await r.json());
}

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
  for (const it of items || []) if (it.title) info.set(it.item_id, { title: it.title, artist: it.artist, spotify_id: it.spotify_id });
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
    next();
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
const synth = new Synth();
const state = {
  user: null,
  history: [],
  historyTotal: 0,
  played: [],
  current: null,
  queue: [],
  queueFallback: true,
  view: "home",
  liked: new Set(loadLiked()),
};
function loadLiked() {
  try {
    return JSON.parse(localStorage.getItem("music-recsys-liked") || "[]");
  } catch {
    return [];
  }
}
function saveLiked() {
  try {
    localStorage.setItem("music-recsys-liked", JSON.stringify([...state.liked]));
  } catch {
    /* storage unavailable: likes stay for this visit */
  }
}

let toastTimer;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1800);
}

// ---------- rendering helpers ----------
function card(item, sub) {
  const on = item.item_id === state.current;
  return `<div class="card${on ? " playing" : ""}" data-open="${item.item_id}" role="button" tabindex="0">
    ${cover(item.item_id)}
    <button class="fab" data-play="${item.item_id}" aria-label="Phát ${esc(title(item.item_id))}"><span class="ico ${on && player.playing ? "ico-pause" : "ico-play"}"></span></button>
    <div class="card-title">${esc(title(item.item_id))}</div>
    <div class="card-sub">${esc(artistOf(item.item_id) || sub(item))}</div>
  </div>`;
}
function row(item, i, sub) {
  const id = item.item_id;
  const liked = state.liked.has(id);
  return `<li><div class="track-row${id === state.current ? " playing" : ""}" data-play="${id}" role="button" tabindex="0">
    <span class="t-num">${i === undefined ? "" : i + 1}</span>
    ${cover(id, i === undefined ? "xs" : "sm")}
    <span><div class="t-title">${esc(title(id))}${hasLink(id) ? ' <span class="link-dot" title="Có link Spotify"></span>' : ""}</div><div class="t-sub">${esc(artistOf(id) || sub(item))}</div></span>
    <span class="t-score">${item.score ? fmt(item.score) : ""}</span>
    <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>
  </div></li>`;
}
const scoreSub = (it) => (it.score > 0 ? `Điểm kNN ${fmt(it.score)}` : "Phổ biến 7 ngày qua");
const reasonSub = (it) => (it.score > 0 ? "Gợi ý item kNN" : "Phổ biến 7 ngày qua");
let catalogSize = 0;
let datasetName = "Yambda";
function section(head, sub, body) {
  return `<section class="section"><div class="section-head"><h2>${head}</h2></div>${sub ? `<p class="section-sub">${sub}</p>` : ""}${body}</section>`;
}
const grid = (items, sub) => (items.length ? `<div class="grid">${items.map((it) => card(it, sub)).join("")}</div>` : `<p class="empty">Không có bài nào.</p>`);

// ---------- views ----------
async function renderHome() {
  $("#main").style.setProperty("--hero", "#1f3b2b");
  const jobs = [state.user !== null ? get(`/users/${state.user}/recommendations?k=12`) : get("/popular?k=12"), get("/popular?k=12")];
  const last = state.played.at(-1);
  if (last !== undefined) jobs.push(post("/recommendations", { recent_items: [last], k: 6 }));
  const [mine, pop, because] = await Promise.all(jobs);
  if (state.view !== "home") return;
  let html = "";
  const who = state.user !== null ? `người nghe #${state.user}` : "khách";
  html += section(
    mine.fallback ? "Phổ biến cho bạn" : "Dành cho bạn",
    mine.fallback
      ? `${who[0].toUpperCase() + who.slice(1)} chưa có lượt nghe trong 30 ngày: danh sách phổ biến (fallback).`
      : `Item kNN (cosine, K = 50) trên ${state.historyTotal} bài ${who} nghe trong 30 ngày; bài đã nghe bị loại.`,
    grid(mine.items, scoreSub),
  );
  if (because) html += section(`Vì bạn vừa nghe ${esc(title(last))}`, "Láng giềng gần nhất của bài vừa phát.", grid(because.items, scoreSub));
  html += section("Phổ biến 7 ngày qua", "Danh sách dự phòng cho người dùng mới.", grid(pop.items, () => "Phổ biến 7 ngày qua"));
  if (state.played.length) {
    const recent = [...new Set([...state.played].reverse())].slice(0, 12).map((id) => ({ item_id: id, score: 0 }));
    html += section("Nghe lại trong phiên này", "", grid(recent, () => "Đã phát trong phiên"));
  }
  $("#view").innerHTML = html;
}

async function renderTrack(id) {
  const p = palette(id);
  $("#main").style.setProperty("--hero", p.c1);
  const [sim, self] = await Promise.all([post("/recommendations", { recent_items: [id], k: 10 }), get(`/items/${id}`)]);
  remember([self]);
  if (state.view !== "track") return;
  const liked = state.liked.has(id);
  const playingThis = state.current === id && player.playing;
  $("#view").innerHTML = `
    <div class="hero">${cover(id)}<div>
      <div class="hero-kicker">Bài hát</div>
      <h1>${esc(title(id))}</h1>
      <div class="hero-meta">${artistOf(id) ? `${esc(artistOf(id))} · ` : `ID ẩn danh của ${datasetName} · `}${sim.fallback ? "ngoài" : "trong"} catalog ${catalogSize.toLocaleString("vi-VN")} bài của mô hình · ${hasLink(id) ? "phát qua trình phát nhúng của Spotify" : `${PREVIEW} giây âm thanh minh họa`}</div>
    </div></div>
    <div class="actions">
      <button class="big-play" data-play="${id}" aria-label="Phát"><span class="ico ${playingThis ? "ico-pause" : "ico-play"}"></span></button>
      <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>
    </div>
    ${section(
      "Bài tương tự",
      sim.fallback ? "Bài này không nằm trong catalog: hiển thị bài phổ biến (fallback)." : "10 láng giềng gần nhất theo cosine trên lượt nghe 30 ngày.",
      `<ol class="track-list">${sim.items.map((it, i) => row(it, i, reasonSub)).join("")}</ol>`,
    )}`;
}

function renderSearch() {
  $("#main").style.setProperty("--hero", "#2b2b3f");
  $("#view").innerHTML = `
    ${section("Tìm bài theo ID", "Yambda chỉ có ID ẩn danh, nên tìm theo số ID của bài.", `
      <form class="search-box" id="search-form"><input id="search-input" inputmode="numeric" autocomplete="off" placeholder="Ví dụ: ${state.queue[0]?.item_id ?? 12345}" aria-label="ID bài"><button>Mở</button></form>`)}
    <div id="search-hint"></div>`;
  $("#search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const id = parseInt($("#search-input").value, 10);
    if (Number.isFinite(id) && id >= 0) go("track", id);
  });
  get("/popular?k=8").then((pop) => {
    if (state.view === "search") $("#search-hint").innerHTML = section("Gợi ý để thử", "", grid(pop.items, () => "Phổ biến 7 ngày qua"));
  });
}

function renderLiked() {
  $("#main").style.setProperty("--hero", "#3b2a6b");
  const items = [...state.liked].reverse().map((id) => ({ item_id: id, score: 0 }));
  $("#view").innerHTML = section(
    "Bài đã thích",
    "Lưu trong trình duyệt này; không gửi về máy chủ và không dùng để gợi ý.",
    items.length ? `<ol class="track-list">${items.map((it, i) => row(it, i, () => "Đã thích")).join("")}</ol>` : `<p class="empty">Chưa có bài nào. Bấm biểu tượng trái tim ở một bài để lưu.</p>`,
  );
}

let trackId = null;
function go(view, id) {
  state.view = view;
  if (view === "track") trackId = id;
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $("#main").scrollTop = 0;
  rerender();
}
function rerender() {
  const v = state.view;
  const done = v === "home" ? renderHome() : v === "track" ? renderTrack(trackId) : v === "search" ? renderSearch() : renderLiked();
  Promise.resolve(done).catch((e) => toast(`Lỗi: ${e.message}`));
}

// ---------- listener, history, queue ----------
async function selectUser(id) {
  state.user = id;
  document.querySelectorAll("#listeners .chip").forEach((c) => c.classList.toggle("active", Number(c.dataset.user) === id));
  $("#guest").classList.toggle("active", id === null);
  if (id === null) {
    state.history = [];
    state.historyTotal = 0;
    $("#greeting").textContent = "Xin chào, khách";
    $("#who").textContent = "Chưa có lịch sử: mọi danh sách là fallback";
  } else {
    const h = await get(`/users/${id}/history?k=200`);
    state.history = h.items;
    state.historyTotal = h.total;
    $("#greeting").textContent = `Xin chào, người nghe #${id}`;
    $("#who").textContent = h.known ? `${h.total} bài nghe trong 30 ngày` : "User id không có trong mô hình: fallback";
  }
  $("#history-count").textContent = state.historyTotal ? `· ${state.historyTotal}` : "";
  $("#history").innerHTML = state.history.length
    ? state.history.slice(0, 40).map((id) => row({ item_id: id, score: 0 }, undefined, () => "Đã nghe trong 30 ngày")).join("")
    : `<li class="empty">Không có lượt nghe trong 30 ngày.</li>`;
  state.played = [];
  await refreshQueue();
  go("home");
}

async function refreshQueue() {
  const seeds = [...new Set([...[...state.played].reverse().slice(0, 10), ...state.history.slice(0, 40)])];
  let res;
  if (seeds.length) res = await post("/recommendations", { recent_items: seeds, k: 30 });
  else res = await get("/popular?k=30");
  const heard = new Set(state.played);
  state.queue = res.items.filter((it) => !heard.has(it.item_id) && it.item_id !== state.current).slice(0, 20);
  state.queueFallback = res.fallback || !seeds.length;
  const badge = $("#queue-badge");
  badge.textContent = state.queueFallback ? "Phổ biến (fallback)" : "Cá nhân hóa";
  badge.className = `badge ${state.queueFallback ? "fallback" : "personal"}`;
  const fromSession = Math.min(state.played.length, 10);
  $("#queue-why").textContent = state.queueFallback
    ? "Chưa có bài nào để làm hồ sơ: dùng danh sách phổ biến 7 ngày."
    : `Item kNN trên ${seeds.length} bài: ${fromSession} bài vừa phát trong phiên + ${seeds.length - fromSession} bài người nghe đã nghe trong 30 ngày.`;
  renderQueue();
}
function renderQueue() {
  $("#queue").innerHTML = state.queue.length
    ? state.queue.map((it, i) => row(it, i, reasonSub)).join("")
    : `<li class="empty">Hàng đợi trống.</li>`;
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
  const sub = link
    ? `Phát qua trình phát nhúng của Spotify${open}`
    : `${sid ? "" : artistOf(id) ? "Không có link Spotify · " : ""}âm thanh minh họa ${PREVIEW} giây${open}`;
  const warn =
    link && spot.stalled
      ? `<div class="stall" role="status">Spotify chưa phát được trong trình duyệt này (thường do chặn tự phát hoặc chặn khung nhúng/cookie bên thứ ba). Bấm ▶ trong khung Spotify, mở bài trên Spotify, hoặc <button class="stall-btn" data-synth>Dùng âm thanh minh họa</button></div>`
      : "";
  $("#now-card").innerHTML = `${link ? "" : cover(id)}<div class="now-title">${esc(title(id))}</div><div class="now-sub">${esc(artistOf(id) || datasetName)}</div><div class="now-sub">${sub}</div>${warn}`;
  $("#spotify-slot").hidden = !link;
  $(".note").textContent = link ? "Phát qua Spotify" : "Âm thanh minh họa tổng hợp";
  const liked = state.liked.has(id);
  $("#player-left").innerHTML = `${cover(id, "sm")}<div class="meta"><div class="t-title">${esc(title(id))}</div><div class="t-sub">${esc(artistOf(id) || `${state.played.length} bài trong phiên`)}</div></div>
    <button class="heart${liked ? " on" : ""}" data-like="${id}" aria-label="Thích"><span class="ico ico-heart"></span></button>`;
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
  state.current = id;
  if (state.played.at(-1) !== id) state.played.push(id);
  renderNow();
  player.start(id);
  setPlayIcons();
  try {
    await refreshQueue();
    if (state.view === "home") await renderHome();
    setPlayIcons();
  } catch (e) {
    toast(`Lỗi: ${e.message}`);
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
function next() {
  const first = state.queue[0];
  if (first) play(first.item_id);
}
function prev() {
  if (player.position() > 3 || state.played.length < 2) {
    player.seek(0);
    return;
  }
  const back = state.played[state.played.length - 2];
  state.played.splice(-2, 2);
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
  if (player.mode === "synth" && synth.playing && pos >= PREVIEW - 0.05) next();
  requestAnimationFrame(tick);
}

// ---------- events ----------
document.addEventListener("click", (e) => {
  if (e.target.closest("[data-synth]")) {
    spot.down = true; // the user chose illustrative audio for the rest of the visit
    if (state.current !== null) player.startSynth(state.current);
    renderNow();
    setPlayIcons();
    return;
  }
  const like = e.target.closest("[data-like]");
  if (like) {
    e.stopPropagation();
    const id = Number(like.dataset.like);
    if (state.liked.has(id)) state.liked.delete(id);
    else state.liked.add(id);
    saveLiked();
    document.querySelectorAll(`[data-like="${id}"]`).forEach((b) => b.classList.toggle("on", state.liked.has(id)));
    toast(state.liked.has(id) ? `Đã thêm ${title(id)} vào Bài đã thích` : `Đã bỏ thích ${title(id)}`);
    if (state.view === "liked") renderLiked();
    return;
  }
  const p = e.target.closest("[data-play]");
  if (p) {
    e.stopPropagation();
    play(Number(p.dataset.play));
    return;
  }
  const open = e.target.closest("[data-open]");
  if (open) go("track", Number(open.dataset.open));
  const nav = e.target.closest(".nav-item");
  if (nav) go(nav.dataset.view);
});
document.addEventListener("keydown", (e) => {
  const typing = ["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName);
  if (e.code === "Space" && !typing) {
    e.preventDefault();
    togglePlay();
  } else if (e.key === "Enter" && !typing) {
    const el = document.activeElement?.closest?.("[data-open], [data-play]");
    if (el) el.click();
  }
});
$("#btn-play").addEventListener("click", togglePlay);
$("#btn-next").addEventListener("click", next);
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
  if (Number.isFinite(id) && id >= 0) selectUser(id).catch((err) => toast(`Lỗi: ${err.message}`));
});
$("#guest").addEventListener("click", () => selectUser(null));

// ---------- start ----------
async function start() {
  $("#t-dur").textContent = clock(PREVIEW);
  renderNow();
  try {
    const health = await get("/health");
    const m = health.model || {};
    const chip = $("#model-chip");
    catalogSize = Number(m.catalog_size ?? 0);
    if (m.dataset) datasetName = m.dataset;
    chip.textContent = `${m.dataset ?? "Yambda"} · ${m.model ?? "item kNN"} · catalog ${Number(m.catalog_size ?? 0).toLocaleString("vi-VN")} bài`;
    if (m.m7_test_outcome) chip.textContent += ` · kiểm định M7: ${m.m7_test_outcome}`;
    if (m.demo) {
      chip.textContent += " · MÔ HÌNH DEMO trên dữ liệu tổng hợp";
      chip.classList.add("warn");
    }
    const { users } = await get("/users/sample?n=6");
    $("#listeners").innerHTML = users
      .map((u) => `<button class="chip" role="listitem" data-user="${u.user_id}">#${u.user_id}<small>${u.recent_tracks} bài</small></button>`)
      .join("");
    document.querySelectorAll("#listeners .chip").forEach((c) => c.addEventListener("click", () => selectUser(Number(c.dataset.user))));
    await selectUser(users.length ? users[Math.floor(users.length / 2)].user_id : null);
  } catch (e) {
    $("#view").innerHTML = `<p class="empty">Không tải được mô hình (${e.message}). Kiểm tra biến MUSIC_RECSYS_MODEL.</p>`;
  }
  requestAnimationFrame(tick);
}
start();
