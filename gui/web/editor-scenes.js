/* The Editor's scenes: the Thumbnail, Intro and Outro folds, with a live preview drawn
   over the video while a fold is open. The intro and outro play, with their music,
   and run on into (or come in from) the game's own kept seconds when their music
   overlaps it. Loaded after app.js, and works with its Editor: `ed` (the open game and
   its edit), api(), el(), node(), edSave(), edClock(), edSeek(), clock(), edCrestRev,
   edOnTime and edFocus.

   window.edScenes = {render(project), opened(fold|null), project(), thumbnailDone(p), seek(t), flush()} */
(function () {
  "use strict";

  const FONTS = [["barlow", "Barlow Semi Condensed"], ["bebas", "Bebas Neue"], ["anton", "Anton"],
    ["saira", "Saira Condensed"], ["titillium", "Titillium Web"], ["poppins", "Poppins"]];
  const PATTERNS = [["lines", "Slanted lines"], ["plain", "Plain"], ["hoops", "Hoops"], ["dots", "Dots"],
    ["zigzag", "Zigzag"], ["checks", "Checks"]];
  const SOUNDS = [["off", "Off"], ["low", "Quietly under the music"], ["full", "Full"]];
  const SOUND_GAIN = { off: 0, low: 0.2, full: 1 };     // as scene_render.SOUND
  const SHADE = -0.4;              // a team's second colour, when none is chosen: this much darker (as scenes.shade)
  const SAVE_AFTER = 150;          // ms of quiet before a change is saved, as the score bug's sliders
  const KINDS = ["thumbnail", "intro", "outro"];
  const CHOICE = { thumbnail: "design", intro: "scene", outro: "layout" };     // what the big buttons choose
  // Where the words of a line come from, when they aren't the person's to type.
  const FROM = { teams: "From the teams", match: "From the Match tab", marks: "From your marks",
    details: "From the match details below" };
  // Each choice's lines of text: [key, what it is, how its own words are typed ("line", "lines", or
  // "short": a line that ticks itself on when typed) or where they come from (a key of FROM)].
  const OUTRO_TEXTS = [["top", "Top line", "line"], ["score", "Score", "marks"], ["names", "Team names", "teams"],
    ["goals", "Goal minutes", "marks"], ["bottom", "Bottom line", "line"]];
  const TEXTS = {
    thumbnail: {
      floodlights: [["floodlights.title", "Title", "match"], ["floodlights.vs", "VS", "line"]],
      colours: [["colours.title", "Title", "match"], ["colours.names", "Team names", "teams"], ["colours.vs", "VS", "line"],
        ["colours.info", "Date and ground", "match"]],
      panel: [["panel.title", "Title line", "match"], ["panel.headline", "Headline", "lines"], ["panel.info", "Match line", "match"]],
    },
    intro: {
      teams: [["teams.home_name", "Your team's name", "teams"], ["teams.home_line", "Your team's line", "short"],
        ["teams.away_name", "Opponent's name", "teams"], ["teams.away_line", "Opponent's line", "short"]],
      vs: [["vs.title", "Title", "details"], ["vs.vs", "VS", "line"], ["vs.bubbles", "Info bubbles", "details"]],
    },
    outro: { classic: OUTRO_TEXTS, bar: OUTRO_TEXTS, split: OUTRO_TEXTS },
  };
  const SHORT_LINE = { "teams.home_line": "Est. 2015, U14 Boys…", "teams.away_line": "Est. 1998…" };
  // What stands behind an intro or outro whose picked photo, video or clip can't be shown: the
  // scene's own background, as the export uses (scenes.INTRO and scenes.OUTRO's background).
  const USUAL_BACKGROUND = {
    intro: { kind: "stadium", file: null, start: 3.0, soft: true, darken: 0, game_t: null, sound: "off" },
    outro: { kind: "glow", file: null, start: 0.0, color: "#111111", soft: true, darken: 0, pattern: "plain",
      motion: "moving", game_t: null, sound: "off" },
  };
  // How much darker an outro's background starts, by what it is.
  const OUTRO_DARKEN = { thumb: 15, photo: 35, video: 35, game: 35 };
  const VIDEOS = ["stadium", "video", "game"];        // backgrounds that are videos, played under the stage
  const SOFT = 8.64;               // soft focus: the stage's blur, in stage px (scene_render.SOFT)
  const DUCK = 0.25;               // how loud the game's sound stays under music (export.DUCK)
  const PICTURE = /\.(png|jpe?g|webp)$/i, MOVIE = /\.(mp4|mov|m4v)$/i;

  const folds = {};
  KINDS.forEach((kind) => {
    folds[kind] = { el: document.querySelector(`.sc-fold[data-scene="${kind}"]`), tab: kind === "thumbnail" ? "match" : "look",
      textsFor: null };
  });
  const fold = folds.thumbnail.el;
  const holder = el("edScene"), frame = el("edFrame"), video = el("edVideo");
  let stage = null;                // the preview, made the first time it is shown
  let showing = null;              // the scene over the video ("thumbnail", "intro", "outro"), or null for the game
  let drawn = 0, drawing = 0;      // goes up with each drawing, so only the newest is shown; the one being drawn
  const fallback = { intro: false, outro: false };   // the background shown is the usual one: the picked one can't be
  let shownLook = null;            // the intro's or outro's look as last drawn
  // Changes made here and not yet saved: an answer to an earlier save mustn't undo them.
  let rev = 0, sent = 0, local = null, wait = 0, gameId = null;
  let saving = Promise.resolve();  // the last save sent from here, answered once it is kept
  // Each scene's pictures as addresses, fetched again only when what they depend on changes.
  const assets = {};
  let assetsRev = 0, fetches = 0;

  const settings = (kind) => (ed.project && ed.project[kind]) || null;
  const ready = (s) => !!(s && s.texts);
  const clone = (v) => JSON.parse(JSON.stringify(v));

  // ---- settings by path -----------------------------------------------------

  // "texts.panel.title.on" -> ["texts", "panel.title", "on"]: a line's key has a dot of its own
  // (as do the outro's, which don't: "texts.top.on").
  function steps(path) {
    const parts = path.split(".");
    if (parts[0] !== "texts") return parts;
    return parts.length > 3 ? ["texts", parts[1] + "." + parts[2]].concat(parts.slice(3)) : parts;
  }
  function get(obj, path) {
    return steps(path).reduce((at, k) => (at == null ? at : at[k]), obj);
  }
  function put(obj, path, value) {
    const keys = steps(path), last = keys.pop();
    keys.reduce((at, k) => at[k], obj)[last] = value;
  }
  // "gradient" is on when true; "panel.right=frame" when that is its value; "kind=video|game" when it is either.
  // Several, with spaces between, must all hold.
  function holds(look, when) {
    return when.split(" ").every((one) => {
      const [path, value] = one.split("=");
      return value === undefined ? !!get(look, path) : value.split("|").indexOf(String(get(look, path))) >= 0;
    });
  }

  // ---- the look and facts handed to the templates (as scenes.look and scenes.facts) ----

  function shade(color) {
    const n = parseInt(color.slice(1), 16);
    return "#" + [n >> 16, (n >> 8) & 255, n & 255]
      .map((c) => Math.min(255, Math.max(0, Math.round(c * (1 + SHADE)))).toString(16).padStart(2, "0")).join("");
  }
  // `usual`: the scene's usual background stands in for a picked one that can't be shown (as drawn, not as set).
  function lookOf(project, kind, usual) {
    const look = clone(project[kind]);
    if ("match" in look) look.match = look.match || clone(project.thumbnail.match);
    for (const side of ["home", "away"]) {
      const team = look.teams[side];
      team.color = team.color || project[side].color;
      team.color2 = team.color2 || shade(team.color);
    }
    if (kind !== "thumbnail") {
      // "The thumbnail's picture" behind it is framed as the thumbnail's design frames it.
      const thumb = project.thumbnail;
      look.background.thumb_picture = clone(thumb[thumb.design].picture);
      if (usual) look.background = Object.assign(clone(USUAL_BACKGROUND[kind]), { thumb_picture: look.background.thumb_picture });
      // The Split outro's halves slide in over the end of the game, then cover everything (scenes.look).
      if (kind === "outro" && look.layout === "split") {
        const ends = project.marks.filter((m) => m.kind === "end");
        if (ends.length === 1) Object.assign(look.background, { kind: "game", game_t: ends[0].t, ending: true, soft: false, darken: 0, sound: "off" });
        else look.background.kind = "plain";
      }
    }
    return look;
  }
  // The goals' minutes as the score bug's clock shows them (scenes.goal_minutes).
  function goalMinutes(project) {
    const minutes = { home: [], away: [] };
    project.marks.slice().sort((a, b) => a.t - b.t).forEach((m) => {
      const side = { goal_home: "home", goal_away: "away" }[m.kind];
      const at = side ? edOutTime(m.t) : null;
      if (at != null) minutes[side].push(`${Math.floor(at / 60) + 1}'`);
    });
    return minutes;
  }
  function factsOf(project) {
    const team = (side) => ({ name: project[side].name, code: project[side].code, color: project[side].color });
    const goals = goalMinutes(project);
    return { home: team("home"), away: team("away"), match: Object.assign({}, project.thumbnail.match),
      score: { home: goals.home.length, away: goals.away.length }, goals };
  }

  // ---- changes and saving -----------------------------------------------------

  // Change a scene's settings: the preview follows at once, the save a moment later.
  function change(kind, fn) {
    const s = settings(kind);
    if (!ready(s)) return;          // just reset: nothing to change until the app answers with the settings
    say(kind, "");
    fn(s);
    rev += 1;
    local = JSON.stringify({ thumbnail: ed.project.thumbnail, intro: ed.project.intro, outro: ed.project.outro });
    controls(kind);
    if (kind === showing) draw();
    clearTimeout(wait);
    wait = setTimeout(send, SAVE_AFTER);
  }
  function send() {
    clearTimeout(wait);
    sent = rev;
    saving = edSave();
    return saving;
  }
  // A change still waiting to be saved is saved now (and one on its way is waited for):
  // the export reads the saved edit.
  function flush() {
    return rev !== sent ? send() : saving;
  }

  // ---- the preview over the video -----------------------------------------------

  // What a scene's pictures depend on: when it changes, they are asked for again.
  function assetsKey(project, kind) {
    const t = project.thumbnail;
    const key = [ed.id, project.crests.home, project.crests.away, t.crests, assetsRev, edCrestRev];
    if (kind === "thumbnail") {
      return JSON.stringify(key.concat([t.floodlights.picture.file, t.colours.picture.file, t.panel.picture.file,
        t.panel.right, t.panel.frame_t]));
    }
    const s = project[kind], bg = s.background;
    return JSON.stringify(key.concat([t.design, t[t.design].picture.file, t.panel.right, t.panel.frame_t,
      s.scene || "", bg.kind, bg.file, bg.game_t, s.length, s.layout || "",
      kind === "outro" && s.layout === "split" ? project.marks.filter((m) => m.kind === "end").map((m) => m.t) : []]));
  }

  // Whether a picked photo, video or clip can't be shown (it has gone, none was picked, or the
  // video won't play): then the usual background stands in, as it does in the export.
  const unplayable = new Set();    // the videos that wouldn't play here
  function missing(found, s, kind) {
    const bg = s.background;
    if (kind === "intro" && s.scene === "teams") return false;
    if (bg.kind === "photo") return !found.background;
    return (bg.kind === "video" || bg.kind === "game") && (!found.video || unplayable.has(found.video));
  }

  function assetsFor(project, kind) {
    const key = assetsKey(project, kind), kept = assets[kind];
    if (kept && kept.key === key) return kept.asked;
    const v = ++fetches;
    // A crest or frame is kept under the same name when it changes: ask for each afresh.
    // Not a video or song, which would load again from the start.
    const fresh = (a) => {
      if (typeof a === "string") return a + (a.indexOf("?") < 0 ? "?" : "&") + "v=" + v;
      if (a && typeof a === "object") Object.keys(a).forEach((k) => { if (k !== "video" && k !== "music") a[k] = fresh(a[k]); });
      return a;
    };
    const ask = (p) => Promise.resolve().then(() => api().scene_assets(ed.id, p, kind))
      .then((res) => (res && res.ok ? fresh(res.assets) : {}), () => ({}));
    const asked = ask(project).then((found) => {
      if (kind === "thumbnail" || !missing(found, project[kind], kind)) return found;
      const usual = clone(project);
      usual[kind].background = clone(USUAL_BACKGROUND[kind]);
      return ask(usual).then((other) => Object.assign(other, { usual: true }));
    });
    assets[kind] = { key, asked };
    return asked;
  }

  // The scene of the open fold, drawn afresh from the settings as they are now.
  function draw() {
    const kind = showing, project = ed.project, s = settings(kind);
    if (!kind || !ready(s) || !stage) return;
    const at = ++drawn;
    drawing = at;
    assetsFor(project, kind).then(async (found) => {
      if (at !== drawn) return;
      if (kind === "thumbnail") {
        drawCrests(found);
        return stage.show("thumbnail", lookOf(project, "thumbnail"), factsOf(project), found);
      }
      fallback[kind] = !!found.usual;
      gone(kind);
      const look = lookOf(project, kind, fallback[kind]);
      const behind = !(kind === "intro" && look.scene === "teams") && VIDEOS.indexOf(look.background.kind) >= 0 && found.video;
      if (behind) await backVideo(found, look);
      if (at !== drawn) return;
      await stage.show(kind, look, factsOf(project), Object.assign({}, found, { video: behind ? back : null }));
      if (at !== drawn) return;
      back.style.display = behind ? "" : "none";
      if (!behind) back.pause();
      shownLook = look;
      backLook(look);
    }).catch((e) => console.error("The preview couldn't be drawn:", e)).then(() => {
      if (at !== drawn) return;
      drawing = 0;
      if (showing === kind && kind !== "thumbnail") tick();
    });
  }

  // The stage sits in a box with the background video under it, and Play/Pause over it.
  const box = node("div", "sc-box");
  const back = document.createElement("video");
  back.className = "sc-back";
  back.playsInline = true;
  back.preload = "auto";
  back.loop = true;
  back.style.display = "none";
  // A video that is there but won't play is shown as one that has gone: the usual background stands in.
  back.addEventListener("error", () => {
    const url = back.dataset.src;
    if (!url || unplayable.has(url)) return;
    unplayable.add(url);
    assetsRev += 1;                // ask again, so the usual background's are fetched
    if (showing && showing !== "thumbnail") draw();
  });
  box.append(back);
  const music = document.createElement("audio");
  music.preload = "auto";
  const player = node("div", "sc-player");
  const playButton = node("button", "sc-play");
  playButton.type = "button";
  const bar = node("div", "sc-bar"), barFill = node("i"), barTime = node("span", "sc-time");
  bar.append(barFill);
  bar.title = "Go to this moment of the preview.";
  player.append(playButton, bar, barTime);
  holder.append(box, player, music);

  // The background video ready at the moment it starts: its own clip and speed, its sound.
  function backVideo(found, look) {
    const url = found.video;
    let loaded = Promise.resolve();
    if (back.dataset.src !== url) {
      back.dataset.src = url;
      back.src = url;
      loaded = new Promise((done) => {
        if (back.readyState >= 1) { done(); return; }
        const stop = setTimeout(done, 5000);
        const go = () => { clearTimeout(stop); done(); };
        back.addEventListener("loadedmetadata", go, { once: true });
        back.addEventListener("error", go, { once: true });
      });
    }
    return loaded.then(() => {
      back.pause();
      back.defaultPlaybackRate = back.playbackRate = found.video_speed || 1;
      // A clip from the game starts at its moment: the stage keeps it there from then on.
      back.currentTime = look.background.kind === "game" ? found.video_start || 0 : look.background.start;
    });
  }
  // Soft focus and darkening for the background video, and how loud it is.
  function backLook(look) {
    const bg = look.background, scale = stage ? stage.scale : 1;
    // The Match-up dims what is behind it to .85 (soft) or .8 before darkening it (scene_render.background_for).
    const darken = showing === "intro" ? 100 - (bg.soft ? 85 : 80) * (1 - bg.darken / 100) : bg.darken;
    back.style.webkitFilter = back.style.filter =
      (bg.soft ? `blur(${(SOFT * scale).toFixed(2)}px) ` : "") + `brightness(${Math.round(100 - darken) / 100})`;
    const gain = SOUND_GAIN[bg.sound] || 0;
    back.muted = !gain;
    back.volume = gain;
  }

  function show(kind) {
    if (kind === showing) return;
    stopPlaying();
    showing = kind;
    holder.hidden = !kind;
    frame.classList.toggle("sc-showing", !!kind);
    player.hidden = !kind || kind === "thumbnail";
    back.style.display = "none";
    back.pause();
    if (!kind) return;
    video.pause();
    if (!stage) {
      stage = TDScenes.mount(box);
      stage.onPictureDrag((which, x, y) => change("thumbnail", (s) => { s[which].picture.x = x; s[which].picture.y = y; }));
      if (window.ResizeObserver) new ResizeObserver(() => { stage.fit(); if (shownLook) backLook(shownLook); }).observe(holder);
    }
    stage.fit();
    shownLook = null;
    if (kind !== "thumbnail") {
      if (rev === sent) cueFor(kind, ed.project);      // otherwise once the change is saved: the app reads the saved edit
      startPlaying(0);
    }
    draw();
  }
  // The game stays paused under the scene, whatever key is pressed, except where the preview plays it.
  video.addEventListener("play", () => { if (showing && !play.game) video.pause(); });

  // ---- playing the intro or outro ----------------------------------------------

  // The preview runs the scene and, when its music overlaps the game, the game's first kept
  // seconds after the intro or its last kept seconds before the outro; then it starts again.
  const play = { on: false, from: 0, t: 0, raf: 0, game: false, seeking: false, home: 0, of: null };
  const cues = { intro: { key: "", cue: null, asked: 0 }, outro: { key: "", cue: null, asked: 0 } };

  function lengths(kind) {
    const s = settings(kind);
    return { scene: s.length, game: s.music.overlap, all: s.length + s.music.overlap };
  }
  function startPlaying(t) {
    play.on = true;
    play.from = performance.now() - t * 1000;
    play.t = t;
    music.pause();                 // a jump starts the song again where the preview is now
    playButton.textContent = "Pause";
    playButton.title = "Pause the preview.";
    player.classList.remove("is-paused");
    tick();
  }
  function pausePlaying() {
    play.on = false;
    playButton.textContent = "Play";
    playButton.title = "Play the preview.";
    player.classList.add("is-paused");
    cancelAnimationFrame(play.raf);
    play.raf = 0;
    music.pause();
    back.pause();
    if (play.game) video.pause();
    undip();
    tick();
  }
  function stopPlaying() {
    play.on = false;
    cancelAnimationFrame(play.raf);
    play.raf = 0;
    music.pause();
    back.pause();
    inGame(false);
  }
  playButton.onclick = (e) => {
    e.stopPropagation();
    if (play.on) pausePlaying(); else startPlaying(play.t);
  };
  bar.addEventListener("click", (e) => {
    e.stopPropagation();
    const box = bar.getBoundingClientRect();
    seek(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * lengths(showing).all);
  });
  player.addEventListener("click", (e) => e.stopPropagation());
  // Go to a moment of the playing preview (seconds from its start).
  function seek(t) {
    if (!showing || showing === "thumbnail" || !ready(settings(showing))) return;
    if (play.on) startPlaying(t); else { play.t = t; tick(); }
  }

  // Draw the preview at the moment it has reached, and keep the music, the background video
  // and the game in step with it. Called every frame while it plays.
  function tick() {
    cancelAnimationFrame(play.raf);
    play.raf = 0;
    const kind = showing, s = settings(kind);
    if (!kind || kind === "thumbnail" || !ready(s) || !stage) return;
    const span = lengths(kind);
    if (play.on) play.t = heardAt(kind, ((performance.now() - play.from) / 1000) % span.all);
    const t = play.t;
    // The intro is followed by the game; the outro comes in from it.
    const gameAt = kind === "intro" ? t - span.scene : t;
    const inTheGame = gameAt >= 0 && gameAt < span.game;
    const sceneAt = kind === "intro" ? Math.min(t, span.scene) : Math.max(0, t - span.game);
    const kept = keptLength();
    if (inTheGame && kept > 0) {
      // A game shorter than the outro's overlap plays from its start.
      inGame(true, kind === "intro" ? gameAt : Math.max(0, kept - span.game + gameAt), s.music.game_sound === "duck");
      back.pause();
    } else {
      inGame(false);
      if (!drawing) stage.at(sceneAt);
      const moving = play.on && !drawing && back.style.display !== "none";
      if (moving && back.paused) back.play().catch(() => {});
      else if (!moving && !back.paused) back.pause();
    }
    song(kind, t);
    barFill.style.width = (100 * t / span.all).toFixed(2) + "%";
    barTime.textContent = `${clock(Math.floor(t))} / ${clock(Math.round(span.all))}`;
    if (play.on) play.raf = requestAnimationFrame(tick);
  }

  // The kept game: how long it is, and where a moment of it is on the game's own clock.
  function keptLength() {
    if (ed.problems.length) return 0;
    return ed.segments.reduce((sum, [a, b]) => sum + (b - a), 0);
  }
  function keptAt(k) {
    for (const [a, b] of ed.segments) {
      if (k < b - a) return a + k;
      k -= b - a;
    }
    const last = ed.segments[ed.segments.length - 1];
    return last ? last[1] : 0;
  }

  // Show the game (at `k` seconds into what is kept) in place of the scene, or go back to the scene.
  function inGame(on, k, duck) {
    if (!on) { leaveGame(true); return; }
    if (!play.game) {
      play.game = true;
      play.home = edClock();
      play.of = ed.id;
      frame.classList.add("sc-ingame");
    }
    if (play.on) dip(duck); else undip();      // paused, nothing is heard: your volume stays as it is
    if (video.playbackRate !== 1) video.playbackRate = 1;     // the preview plays the game at its own speed, whatever yours
    const want = keptAt(k);
    if (play.seeking) return;
    const off = Math.abs(edClock() - want) > (play.on ? 0.5 : 0.05);
    if (off) {
      play.seeking = true;
      edSeek(want, () => {
        play.seeking = false;
        if (play.on && play.game) video.play().catch(() => {});
      });
    } else if (play.on && video.paused) {
      video.play().catch(() => {});
    } else if (!play.on && !video.paused) {
      video.pause();
    }
  }

  // The game's sound dips under the music. The volume you set is kept aside while it does, and
  // isn't remembered as yours (app.js's keepSound looks for it), so it is exactly what comes back.
  function dip(duck) {
    if (!("dip" in video.dataset)) video.dataset.dip = String(video.volume);
    video.volume = Number(video.dataset.dip) * (duck ? DUCK : 1);
  }
  function undip() {
    if (!("dip" in video.dataset)) return;
    const yours = Number(video.dataset.dip);
    delete video.dataset.dip;
    video.volume = yours;
  }
  // The preview's game part is over, however it ended: your volume and speed come back, and
  // (unless another game was opened meanwhile) the playhead goes back to where it was.
  function leaveGame(seekBack) {
    undip();
    play.seeking = false;
    if (!play.game) return;
    play.game = false;
    frame.classList.remove("sc-ingame");
    video.pause();
    video.playbackRate = video.defaultPlaybackRate;
    if (seekBack && ed.id === play.of) edSeek(play.home);
  }

  // While the music plays it keeps the time, and the preview follows it. WebKit takes a moment
  // to start a song and stalls on every move, so a song moved whenever it fell a little behind
  // the preview's own clock never caught up: it stuttered from one move to the next. Nor is the
  // picture snapped to the song: while a song starts or moves the picture waits for it, and a
  // small drift is taken up a little each frame, so the picture never jumps back.
  const MUSIC_OFF = 1.0;      // seconds the music may be off the preview before it is moved
  const MUSIC_SLACK = 0.05;   // the preview's own clock is smoother: it is put right only past this
  const MUSIC_STEP = 0.008;   // the most it is put right in a frame: less than a frame lasts
  const MUSIC_WAIT = 1.5;     // seconds the picture waits for a song that was started or moved
  let heard = -1;             // where the song was at the last frame, to tell that it is playing
  let waitFrom = 0;           // when the song was started or moved, while the picture waits for it
  function heardAt(kind, t) {
    const c = cues[kind].cue, now = performance.now();
    const ours = !!(c && c.url && music.dataset.src === c.url && !music.paused);
    const at = ours && !music.seeking ? music.currentTime : -1;
    const moving = at >= 0 && heard >= 0 && at !== heard;
    heard = at;
    if (waitFrom) {
      if (ours && !moving && now - waitFrom < MUSIC_WAIT * 1000) {
        play.from = now - play.t * 1000;
        return play.t;
      }
      waitFrom = 0;
    }
    if (!moving) return t;
    const off = c.at + at - c.start - t;
    if (Math.abs(off) <= MUSIC_SLACK || Math.abs(off) > MUSIC_OFF) return t;
    const step = Math.max(-MUSIC_STEP, Math.min(MUSIC_STEP, off));
    play.from -= step * 1000;
    return t + step;
  }

  // The scene's music (from scene_music): heard from `at` for `length` seconds, from `start` into
  // the song, as loud as it is levelled to, faded in and out by stepping its volume.
  function song(kind, t) {
    const c = cues[kind].cue;
    const m = c && c.url ? t - c.at : -1;
    if (!play.on || !c || !c.url || m < 0 || m >= c.length) {
      if (!music.paused) music.pause();
      return;
    }
    const want = c.start + m;
    if (music.dataset.src !== c.url) { music.dataset.src = c.url; music.src = c.url; }
    if (music.paused) {
      music.currentTime = want;
      waitFrom = performance.now();
      music.play().catch(() => { waitFrom = 0; });
    } else if (!music.seeking && Math.abs(music.currentTime - want) > MUSIC_OFF) {
      music.currentTime = want;
      waitFrom = performance.now();
    }
    let k = 1;
    if (c.fade_in > 0 && m < c.fade_in) k = m / c.fade_in;
    if (c.fade_out > 0 && c.length - m < c.fade_out) k = Math.min(k, (c.length - m) / c.fade_out);
    music.volume = Math.min(1, Math.pow(10, c.gain_db / 20)) * Math.max(0, Math.min(1, k));
  }

  // Ask for a scene's music again when its settings, as saved, have changed: the app reads them from the saved edit.
  function cueFor(kind, project) {
    if (!project || !ready(project[kind])) return;
    const key = JSON.stringify([ed.id, project[kind].music, project[kind].length]);
    const kept = cues[kind];
    if (kept.key === key) return;
    kept.key = key;
    const asked = ++kept.asked, id = ed.id;
    Promise.resolve().then(() => api().scene_music(id, kind)).then((res) => {
      if (asked !== kept.asked) return;
      kept.cue = res && res.ok && res.url ? res : null;
    }, () => { if (asked === kept.asked) kept.cue = null; });
  }

  // Clicking something in the preview goes to its settings.
  holder.addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest(".sc-player")) return;
    const text = t.closest("[data-text]");
    if (showing === "thumbnail") {
      const crest = t.closest(".td-crest");
      if (text && text.dataset.text === "bubbles") jump("thumbnail", "text", fold.querySelector('.sc-pane[data-tab="text"] [data-only="floodlights"]'));
      else if (text) jump("thumbnail", "text", fold.querySelector(`.sc-text[data-key="${text.dataset.text}"]`));
      else if (crest) jump("thumbnail", "teams", fold.querySelector(`.sc-crest[data-side="${crest.dataset.crest}"]`));
      else if (t.closest(".td-side")) jump("thumbnail", "teams", fold.querySelector('.sc-pane[data-tab="teams"] [data-only="colours"]'));
      else jump("thumbnail", "back", null);
      return;
    }
    const kind = showing, box = folds[kind].el, s = settings(kind);
    if (!kind || !ready(s)) return;
    if (play.game) { jump(kind, "music", null); return; }
    // The outro's fade to black lies over everything: what was clicked is the first thing under it that means something.
    const under = (document.elementsFromPoint ? document.elementsFromPoint(e.clientX, e.clientY) : [t])
      .map((n) => n.closest && n.closest("[data-text], .td-crest, .td-band, .td-versus, .td-half, .td-plate"))
      .filter((n) => n && holder.contains(n))[0];
    if (under && under.dataset.text) {
      const key = under.dataset.text === "bubbles" ? "vs.bubbles" : under.dataset.text;
      jump(kind, "text", box.querySelector(`.sc-text[data-key="${key}"]`));
    } else if (under) {
      jump(kind, "look", null);
    } else {
      jump(kind, kind === "intro" && s.scene === "teams" ? "look" : "background", null);
    }
  });
  function jump(kind, to, row) {
    folds[kind].tab = to;
    controls(kind);
    const target = row || folds[kind].el.querySelector(`.sc-pane[data-tab="${to}"]`);
    if (!target) return;
    target.classList.remove("sc-flash");
    void target.offsetWidth;
    target.classList.add("sc-flash");
  }

  // ---- the folds' controls ---------------------------------------------------

  const options = (select, list) => select.replaceChildren(...list.map(([value, label]) => new Option(label, value)));
  document.querySelectorAll(".sc-fold [data-fonts]").forEach((s) => options(s, FONTS));
  document.querySelectorAll(".sc-fold [data-patterns]").forEach((s) => options(s, PATTERNS));
  document.querySelectorAll(".sc-fold [data-sounds]").forEach((s) => {
    options(s, SOUNDS);
    s.title = "The background video's own sound. It only matters when the background is a video.";
  });

  // A thumbnail picture's controls: choose one (or go back to the stadium), and its zoom.
  fold.querySelectorAll("[data-picture]").forEach((box) => {
    const which = box.dataset.picture;
    const choose = node("button", null, "Choose picture…");
    choose.type = "button";
    choose.onclick = () => pickPicture(which, choose);
    const stadium = node("button", null, "Use the stadium");
    stadium.type = "button";
    stadium.dataset.stadium = which;
    stadium.title = "Use the stadium picture that comes with TraceDown.";
    stadium.onclick = () => change("thumbnail", (s) => { s[which].picture.file = null; });
    const row = node("div", "sc-pics");
    if (which === "panel") row.dataset.when = "panel.right=picture";
    row.append(choose, stadium);
    const zoom = node("label", "ed-look");
    const range = document.createElement("input");
    Object.assign(range, { type: "range", min: "100", max: "200", step: "5" });
    range.dataset.set = which + ".picture.zoom";
    range.dataset.scale = "100";
    range.setAttribute("aria-label", "How far the picture is zoomed in");
    zoom.append(node("span", null, "Zoom"), range, node("output"));
    box.append(row, zoom, node("p", "caption", "Drag the picture in the preview to move it."));
  });

  async function pickPicture(which, button) {
    const id = ed.id;
    button.disabled = true;
    let res;
    try { res = await api().pick_scene_file(id, "picture"); } catch (e) { res = { ok: false, error: String(e) }; }
    button.disabled = false;
    if (ed.id !== id) return;
    if (res && res.ok) change("thumbnail", (s) => { s[which].picture.file = res.name; });
    else if (res && res.error) say("thumbnail", res.error, true);
  }

  // An intro's or outro's own photo, video or clip from the game, and where a video starts.
  ["intro", "outro"].forEach((kind) => {
    const box = folds[kind].el.querySelector("[data-backgrounds]");
    const button = (text, data, title) => {
      const b = node("button", null, text);
      b.type = "button";
      Object.assign(b.dataset, data);
      b.title = title;
      return b;
    };
    const photo = node("div", "sc-pics");
    photo.dataset.when = "background.kind=photo";
    photo.append(button("Choose another photo…", { pick: "photo" }, "Choose the photo behind the scene."));
    const movie = node("div", "sc-pics");
    movie.dataset.when = "background.kind=video";
    movie.append(button("Choose another video…", { pick: "video" }, "Choose the video behind the scene."));
    const moment = node("div", "sc-frame");
    moment.dataset.when = "background.kind=game";
    moment.append(button("Use the moment at the playhead", { moment: "yes" }, "Play the game from the playhead's moment behind the scene, at half speed."),
      node("p", "caption sc-moment-note"));
    const start = node("label", "ed-look");
    start.dataset.when = kind === "intro" ? "background.kind=stadium|video" : "background.kind=video";
    const at = document.createElement("input");
    Object.assign(at, { type: "number", min: "0", step: "0.5" });
    at.className = "sc-number";
    at.dataset.set = "background.start";
    at.setAttribute("aria-label", "Seconds into the video it starts from");
    start.append(node("span", null, "Start the video at"), at, node("span", "caption", "seconds"));
    const usual = kind === "intro" ? "the stadium lights stand in, as they will" : "the team colours glow stands in, as it will";
    box.append(photo, movie, moment, start, node("p", "caption warn sc-gone",
      `That one can't be shown, so ${usual} in the export. Choose it again, or pick something else.`));
  });

  // The Music tab, the same for the intro and the outro but for how it meets the game.
  ["intro", "outro"].forEach((kind) => {
    const pane = folds[kind].el.querySelector("[data-music]");
    const meets = pane.dataset.music;
    pane.innerHTML = `
      <label class="ed-look"><span>Track</span><select data-set="music.track" aria-label="The ${kind}'s music">
        <option value="none">No music</option><option value="intro">Default (intro)</option>
        <option value="outro">Default (outro)</option><option value="file">Your own file…</option></select></label>
      <div class="sc-pics" data-when="music.track=file"><button type="button" data-pick="music" title="Choose an MP3, M4A, AAC or WAV song.">Choose another song…</button></div>
      <div data-when="music.track=intro|outro|file">
        <label class="ed-look"><span>Line up</span><select data-set="music.lineup" aria-label="How the song lines up with the ${kind}">
          <option value="start">Play from the start point</option><option value="end">End on the song's own ending</option></select></label>
        <label class="ed-look" data-when="music.lineup=start"><span>Start from</span><input type="number" min="0" step="0.5" class="sc-number" data-set="music.start" aria-label="Seconds into the song it starts from"><span class="caption">seconds into the song</span></label>
        <p class="caption" data-when="music.lineup=end">The song starts so its last note lands just before the ${kind} ends.</p>
        <label class="ed-look"><span>Volume</span><input type="range" min="0" max="100" step="1" data-set="music.volume" aria-label="How loud the music is"><output></output></label>
        <label class="switch sc-switch"${kind === "outro" ? ' data-when="music.overlap=0"' : ""}><span>Fade in</span><input type="checkbox" data-set="music.fade_in"></label>
        <label class="switch sc-switch" data-when="music.lineup=start${kind === "intro" ? " music.overlap=0" : ""}"><span>Fade out<small>${kind === "intro" ? "As the game starts." : "At the end of the outro."}</small></span><input type="checkbox" data-set="music.fade_out"></label>
        <label class="ed-look"><span>${meets}</span><input type="range" min="0" max="15" step="1" data-set="music.overlap" data-unit=" s" aria-label="${kind === "intro" ? "Seconds the music carries on into the game" : "Seconds the music comes in under the end of the game"}"><output></output></label>
        <p class="caption">${kind === "intro" ? "Above 0, the music carries on over the game's first seconds, fading out." : "Above 0, the music comes in under the game's last seconds, fading in."} The preview plays them too.</p>
        <label class="ed-look" data-when="music.overlap"><span>Game sound</span><select data-set="music.game_sound" aria-label="The game's own sound under the music">
          <option value="duck">Dips under the music</option><option value="keep">Stays as it is</option></select></label>
      </div>`;
  });

  // The lines of text for the chosen design, scene or layout: shown, font and colour, and words where they are the person's own.
  function buildTexts(kind, choice) {
    const f = folds[kind];
    if (f.textsFor === choice) return;
    f.textsFor = choice;
    f.el.querySelector(".sc-texts").replaceChildren(...(TEXTS[kind][choice] || []).map(([key, label, words]) => {
      const row = node("div", "sc-text");
      row.dataset.key = key;
      const on = document.createElement("input");
      on.type = "checkbox";
      on.dataset.set = `texts.${key}.on`;
      on.setAttribute("aria-label", `Show the ${label.toLowerCase()}`);
      const font = document.createElement("select");
      options(font, FONTS);
      font.dataset.set = `texts.${key}.font`;
      font.setAttribute("aria-label", `The ${label.toLowerCase()}'s font`);
      const color = document.createElement("input");
      color.type = "color";
      color.dataset.set = `texts.${key}.color`;
      color.setAttribute("aria-label", `The ${label.toLowerCase()}'s colour`);
      row.append(on, node("span", "sc-label", label), font, color);
      [font, color].forEach((input) => { input.dataset.line = key; });
      if (FROM[words]) {
        row.append(node("span", "caption sc-from", FROM[words]));
        return row;
      }
      const box = document.createElement(words === "lines" ? "textarea" : "input");
      if (words === "lines") { box.rows = 2; box.title = "A new line starts a new line on the thumbnail."; } else box.type = "text";
      box.maxLength = 60;
      box.className = "sc-words";
      box.dataset.set = `texts.${key}.words`;
      box.setAttribute("aria-label", `The ${label.toLowerCase()}'s words`);
      // A short line is off until it is typed: its box stays open, and typing in it ticks it on.
      if (words === "short") { box.dataset.ticks = key; box.placeholder = SHORT_LINE[key] || ""; } else box.dataset.line = key;
      row.append(box);
      return row;
    }));
  }

  // Draw a fold as the settings are now. A box being typed in is left alone.
  function controls(kind) {
    const f = folds[kind], box = f.el, s = settings(kind);
    if (!ready(s)) return;
    const look = lookOf(ed.project, kind), choice = s[CHOICE[kind]];
    buildTexts(kind, choice);
    box.querySelectorAll(".sc-designs button").forEach((b) => b.classList.toggle("on", b.dataset.value === choice));
    box.querySelectorAll("[data-only]").forEach((e) => { e.hidden = e.dataset.only.split(" ").indexOf(choice) < 0; });
    // A tab with nothing for this choice is hidden, and the first tab shows in its place.
    const tabs = Array.prototype.filter.call(box.querySelectorAll(".sc-tabs button"), (b) => !b.hidden);
    if (!tabs.some((b) => b.dataset.tab === f.tab)) f.tab = tabs[0].dataset.tab;
    box.querySelectorAll(".sc-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === f.tab));
    box.querySelectorAll(".sc-pane").forEach((p) => p.classList.toggle("on", p.dataset.tab === f.tab));
    // The intro's own match details are shown as the thumbnail's until one is changed.
    const shown = kind === "intro" ? Object.assign({}, look, { match: s.match ? look.match : null }) : look;
    box.querySelectorAll("[data-when]").forEach((e) => { e.hidden = !holds(shown, e.dataset.when); });
    box.querySelectorAll("[data-set]").forEach((input) => {
      const value = get(look, input.dataset.set);
      if (input.classList.contains("seg-toggle")) {
        input.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.value === String(value)));
        return;
      }
      if (input.dataset.line) input.disabled = !look.texts[input.dataset.line].on;
      if (input.type === "checkbox") { input.checked = !!value; return; }
      if (document.activeElement === input) return;
      if (input.type === "range") {
        input.value = Math.round(value * Number(input.dataset.scale || 1));
        if (input.nextElementSibling) input.nextElementSibling.textContent = input.value + (input.dataset.unit || "%");
      } else {
        input.value = value == null ? "" : value;
      }
    });
    box.querySelectorAll(".sc-text").forEach((row) => row.classList.toggle("off", !look.texts[row.dataset.key].on));
    box.querySelectorAll(".sc-crest, .sc-team").forEach((row) => {
      const team = ed.project[row.dataset.side];
      row.querySelector(".sc-name").textContent = team.name || team.code;
    });
    if (kind === "thumbnail") {
      box.querySelectorAll("[data-stadium]").forEach((b) => { b.disabled = !s[b.dataset.stadium].picture.file; });
      box.querySelectorAll(".sc-crest").forEach((row) => {
        row.querySelector('[data-crest="clear"]').disabled = !s.crests[row.dataset.side];
      });
      frameWords();
      return;
    }
    box.querySelector(".sc-off").hidden = !!s.on;
    gone(kind);
    momentWords(kind);
  }

  // Each team's crest as the thumbnail shows it: its picture, or a shield in its colour.
  function drawCrests(found) {
    const look = lookOf(ed.project, "thumbnail");
    fold.querySelectorAll(".sc-crest").forEach((row) => {
      const side = row.dataset.side, url = found && found.crests && found.crests[side];
      const pic = row.querySelector(".sc-crest-pic");
      pic.style.backgroundImage = url ? `url("${url}")` : "";
      pic.innerHTML = url ? "" : `<svg viewBox="0 0 100 120" width="100%" height="100%"><path d="M50 4 94 18v38c0 30-20 50-44 60C26 106 6 86 6 56V18z" fill="${look.teams[side].color}" stroke="#fff" stroke-width="6"/></svg>`;
    });
  }

  // Typing, sliding and choosing: each control keeps its setting.
  function kept(input) {
    if (input.type === "checkbox") return input.checked;
    if (input.type === "range") return Number(input.value) / Number(input.dataset.scale || 1);
    if (input.type === "number" || input.dataset.num != null) return Number(input.value);
    return input.value;
  }
  // A setting changed in a fold, with what goes with it.
  function set(kind, s, path, value) {
    // The intro's match details become its own the first time one is changed here.
    if (path.indexOf("match.") === 0 && !s.match) s.match = clone(ed.project.thumbnail.match);
    put(s, path, value);
    const ticks = path.match(/^texts\.(.+)\.words$/);
    if (ticks && s.texts[ticks[1]] && TEXTS.intro.teams.some(([key, , words]) => key === ticks[1] && words === "short")) {
      s.texts[ticks[1]].on = !!String(value).trim();
    }
  }
  KINDS.forEach((kind) => {
    const box = folds[kind].el;
    box.addEventListener("input", (e) => {
      const input = e.target;
      if (!input.dataset.set || input.type === "checkbox" || input.tagName === "SELECT") return;
      if (input.type === "range" && input.nextElementSibling) input.nextElementSibling.textContent = input.value + (input.dataset.unit || "%");
      // A number box being cleared to type another keeps the number it had until there is one.
      if (input.type === "number" && !input.value.trim()) return;
      const value = kept(input);
      if (typeof value === "number" && !isFinite(value)) return;
      change(kind, (s) => set(kind, s, input.dataset.set, value));
    });
    box.addEventListener("change", (e) => {
      const input = e.target;
      if (!input.dataset.set || !(input.type === "checkbox" || input.tagName === "SELECT")) return;
      const path = input.dataset.set, value = kept(input);
      if (path === "background.kind") backgroundChosen(kind, value);
      else if (path === "music.track" && value === "file" && !settings(kind).music.file) pickFile(kind, "music", null);
      else change(kind, (s) => set(kind, s, path, value));
    });
    box.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.tab) { folds[kind].tab = b.dataset.tab; controls(kind); return; }
      const s = settings(kind);
      if (!ready(s)) return;
      const group = b.parentNode;
      if (group.classList.contains("sc-designs")) change(kind, (s) => { s[CHOICE[kind]] = b.dataset.value; });
      else if (b.dataset.value && group.dataset.set) {
        const path = group.dataset.set, value = group.dataset.num != null ? Number(b.dataset.value) : b.dataset.value;
        change(kind, (s) => set(kind, s, path, value));
        // A frame from the game: the one at the playhead, unless one was chosen before.
        if (path === "panel.right" && value === "frame" && s.panel.frame_t == null) grabFrame();
      } else if (b.dataset.unset) {
        const side = b.dataset.unset.split(".")[1];
        change(kind, (s) => { s.teams[side].color = null; s.teams[side].color2 = null; });
      } else if (b.dataset.crest) crest(b, b.closest(".sc-crest").dataset.side, b.dataset.crest === "pick");
      else if (b.dataset.pick) pickFile(kind, b.dataset.pick, b);
      else if (b.dataset.moment) useMoment(kind);
      else if (b.dataset.match) change(kind, (s) => { s.match = null; });
      else if (b.dataset.reset != null) reset(kind, b);
    });
  });

  // A new background for an intro or outro. A photo or video is asked for when there is none to
  // show (nothing changes if that is cancelled); a clip from the game starts at the playhead.
  function backgroundChosen(kind, value) {
    const s = settings(kind), file = s.background.file || "";
    if ((value === "photo" && !PICTURE.test(file)) || (value === "video" && !MOVIE.test(file))) {
      pickFile(kind, value, null);
      return;
    }
    change(kind, (s) => {
      s.background.kind = value;
      if (kind === "outro") s.background.darken = OUTRO_DARKEN[value] || 0;
      if (value === "game" && s.background.game_t == null) s.background.game_t = playhead();
    });
  }

  // Ask for a photo, video or song and keep it; nothing changes if none is chosen.
  async function pickFile(kind, what, button) {
    const id = ed.id;
    if (button) button.disabled = true;
    let res;
    try { res = await api().pick_scene_file(id, what === "photo" ? "picture" : what); } catch (e) { res = { ok: false, error: String(e) }; }
    if (button) button.disabled = false;
    if (ed.id !== id) return;
    if (!(res && res.ok)) {
      if (res && res.error) say(kind, res.error, true);
      controls(kind);                // the menu goes back to what it was
      return;
    }
    assetsRev += 1;
    change(kind, (s) => {
      if (what === "music") { s.music.track = "file"; s.music.file = res.name; return; }
      if (kind === "outro" && s.background.kind !== what) s.background.darken = OUTRO_DARKEN[what];
      s.background.kind = what;
      s.background.file = res.name;
    });
  }

  // A clip from the game behind the scene: from the moment at the playhead.
  const playhead = () => Math.round((play.game ? play.home : edClock()) * 1000) / 1000;
  function useMoment(kind) {
    const t = playhead();
    change(kind, (s) => {
      if (kind === "outro" && s.background.kind !== "game") s.background.darken = OUTRO_DARKEN.game;
      s.background.kind = "game";
      s.background.game_t = t;
    });
  }
  function momentWords(kind) {
    const s = settings(kind), box = folds[kind].el;
    if (!ready(s) || !ed.id) return;
    box.querySelector("[data-moment]").textContent = `Use the moment at the playhead (${clock(playhead())})`;
    box.querySelector(".sc-moment-note").textContent = s.background.game_t == null
      ? "Find the moment on the timeline (this panel folds away while you look), then open it again and use it."
      : `Plays from ${clock(s.background.game_t)} at half speed. Find another moment on the timeline and use it again to change it.`;
  }
  // Whether the usual background is standing in for one that can't be shown.
  function gone(kind) {
    const s = settings(kind);
    folds[kind].el.querySelector(".sc-gone").hidden = !(fallback[kind] && ready(s) && assets[kind] &&
      assets[kind].key === assetsKey(ed.project, kind));
  }

  // The thumbnail's own crest for a team, or back to the score bug's.
  async function crest(button, side, pick) {
    const id = ed.id;
    button.disabled = true;
    let res;
    try { res = await (pick ? api().pick_scene_crest(id, side) : api().clear_scene_crest(id, side)); } catch (e) { res = { ok: false, error: String(e) }; }
    button.disabled = false;
    if (ed.id !== id) return;
    if (!(res && res.ok)) { if (res && res.error) say("thumbnail", res.error, true); controls("thumbnail"); return; }
    assetsRev += 1;
    change("thumbnail", (s) => { s.crests[side] = pick; });
  }

  // The Match panel's right side: the picture at the playhead, from the game.
  const frameButton = el("scFrame");
  function frameWords() {
    const s = settings("thumbnail");
    if (!s || !ed.id) return;
    frameButton.textContent = `Use the frame at the playhead (${clock(edClock())})`;
    el("scFrameNote").textContent = s.panel.frame_t == null
      ? "Find the moment on the timeline (this panel folds away while you look), then open it again and use it."
      : `Showing the moment at ${clock(s.panel.frame_t)}. Find another moment on the timeline and use it again to change it.`;
  }
  edOnTime.push(() => {
    if (showing === "thumbnail") frameWords();
    else if (showing && !play.game) momentWords(showing);
  });
  async function grabFrame() {
    const id = ed.id, t = Math.round(edClock() * 1000) / 1000;
    frameButton.disabled = true;
    let res;
    try { res = await api().edit_frame(id, t); } catch (e) { res = { ok: false, error: String(e) }; }
    frameButton.disabled = false;
    if (ed.id !== id) return;
    if (!(res && res.ok)) { say("thumbnail", (res && res.error) || "That frame couldn't be taken from the game.", true); return; }
    assetsRev += 1;
    change("thumbnail", (s) => { s.panel.right = "frame"; s.panel.frame_t = t; });
  }
  frameButton.onclick = grabFrame;

  // ---- notes, saving the thumbnail, and Reset -----------------------------------

  function say(kind, text, warn, then) {
    const note = folds[kind].el.querySelector(".sc-note");
    note.hidden = !text;
    note.classList.toggle("warn", !!warn);
    note.replaceChildren(text || "");
    if (then) note.append(node("br"), then);
  }

  const saveButton = el("scSave");
  saveButton.onclick = async () => {
    if (!ed.id) return;
    const id = ed.id;
    saveButton.disabled = true;
    say("thumbnail", "Saving the thumbnail…");
    if (!(await send())) {         // the thumbnail is drawn from the edit as last saved: stop if that didn't save
      saveButton.disabled = false;
      say("thumbnail", "");        // the edit's own error is showing
      return;
    }
    let res;
    try { res = await api().save_thumbnail(id); } catch (e) { res = { ok: false, error: String(e) }; }
    if (!(res && res.ok)) {
      saveButton.disabled = false;
      say("thumbnail", (res && res.error) || "The thumbnail couldn't be saved.", true);
    }
  };
  function thumbnailDone(p) {
    saveButton.disabled = false;
    if (p.id !== ed.id) return;
    if (!p.ok) { say("thumbnail", p.error || "The thumbnail couldn't be saved.", true); return; }
    const name = String(p.path || "").split(/[\\/]/).pop();
    const open = labelButton("folder", "Open folder", "Open this game's folder; the thumbnail is in Edited.",
      () => api().open_game_folder(p.id));
    say("thumbnail", `Saved as ${name}.`, false, open);
  }

  // Reset puts every setting of a fold back to how it starts. The thumbnail keeps the match's
  // details, the intro and outro whether they are added. It asks first (press it twice): the
  // look is also what the next game starts with.
  const KEEP = { thumbnail: "match", intro: "on", outro: "on" };
  const resetWait = {};
  function reset(kind, button) {
    clearTimeout(resetWait[kind]);
    if (button.dataset.sure !== "yes") {
      button.dataset.sure = "yes";
      button.textContent = `Reset the ${kind}?`;
      resetWait[kind] = setTimeout(() => { button.dataset.sure = ""; button.textContent = "Reset"; }, 4000);
      return;
    }
    button.dataset.sure = "";
    button.textContent = "Reset";
    const s = settings(kind);
    if (!s) return;
    // The app fills in everything left out with how it starts.
    ed.project[kind] = { [KEEP[kind]]: s[KEEP[kind]] };
    rev += 1;
    local = null;
    assetsRev += 1;
    send();
  }
  el("scReset").onclick = () => reset("thumbnail", el("scReset"));

  // Add intro and Add outro: in the Export fold, and at the top of the Intro and Outro panels.
  const onBoxes = (kind) => [el(kind === "intro" ? "scIntroOn" : "scOutroOn"),
                             ...document.querySelectorAll(`[data-on="${kind}"]`)];
  function showOn(kind) {
    const on = !!(settings(kind) || {}).on;
    onBoxes(kind).forEach((b) => { b.checked = on; });
  }
  KINDS.filter((kind) => kind !== "thumbnail").forEach((kind) => onBoxes(kind).forEach((box) => {
    box.onchange = () => {
      if (ready(settings(kind))) change(kind, (s) => { s.on = box.checked; });
      showOn(kind);
    };
  }));

  // ---- what app.js calls -----------------------------------------------------

  // The edit as saved (or a game just opened): redraw the folds and the preview.
  function render(project) {
    if (!project || !project.thumbnail) return;
    if (ed.id !== gameId) {
      gameId = ed.id;
      clearTimeout(wait);
      rev = sent = 0;
      local = null;
      KINDS.forEach((kind) => say(kind, ""));
      saveButton.disabled = false;
      // Another game: its own playhead, music and pictures. The game part ends with your volume back.
      leaveGame(false);
      cues.intro.key = cues.outro.key = "";
      if (showing && showing !== "thumbnail") startPlaying(0);
    }
    // The music as saved: the app reads it from the saved edit.
    if (showing === "intro" || showing === "outro") cueFor(showing, project);
    if (rev !== sent && local) Object.assign(project, JSON.parse(local));     // changed again since that save was sent: keep the newer
    KINDS.forEach(controls);
    showOn("intro");
    showOn("outro");
    opened(null);                    // a game just opened under an open fold: its scene shows
    draw();
  }

  // A fold was opened or closed (or null: look again): the scene of an open scene fold covers the video.
  // Not in the Fullscreen Editor, where the folds are hidden: the game shows there. Nor while the
  // Editor is out of sight (another view, or no game open), so nothing plays unseen.
  function opened(changed) {
    // Only panels that can be seen count: Settings may have hidden the Intro and Outro.
    const open = Array.prototype.filter.call(document.querySelectorAll(".sc-fold"), (f) => f.open && f.offsetParent);
    let kind = null;
    if (edFocus || !el("edBody").offsetParent) kind = null;
    else if (changed && changed.open && changed.offsetParent && changed.dataset.scene) kind = changed.dataset.scene;
    else if (open.some((f) => f.dataset.scene === showing)) kind = showing;
    else if (open.length) kind = open[0].dataset.scene;
    show(kind);
  }

  window.edScenes = { render, opened, project: () => ed.project, thumbnailDone, seek, flush };
  opened(null);
})();
