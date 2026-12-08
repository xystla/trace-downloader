/* The Editor's scenes: the Thumbnail fold (the intro's and outro's join it later),
   with a live preview drawn over the video while the fold is open. Loaded after
   app.js, and works with its Editor: `ed` (the open game and its edit), api(),
   el(), node(), edSave(), edClock(), clock(), edCrestRev and edOnTime.

   window.edScenes = {render(project), opened(fold|null), project(), thumbnailDone(p)} */
(function () {
  "use strict";

  const FONTS = [["barlow", "Barlow Semi Condensed"], ["bebas", "Bebas Neue"], ["anton", "Anton"],
    ["saira", "Saira Condensed"], ["titillium", "Titillium Web"], ["poppins", "Poppins"]];
  const PATTERNS = [["lines", "Slanted lines"], ["plain", "Plain"], ["hoops", "Hoops"], ["dots", "Dots"],
    ["zigzag", "Zigzag"], ["checks", "Checks"]];
  const SHADE = -0.4;              // a team's second colour, when none is chosen: this much darker (as scenes.shade)
  // Each design's lines of text: [key, what it is, how its own words are typed ("" where they come from elsewhere)].
  const TEXTS = {
    floodlights: [["floodlights.title", "Title", ""], ["floodlights.vs", "VS", "line"]],
    colours: [["colours.title", "Title", ""], ["colours.names", "Team names", ""], ["colours.vs", "VS", "line"],
      ["colours.info", "Date and ground", ""]],
    panel: [["panel.title", "Title line", ""], ["panel.headline", "Headline", "lines"], ["panel.info", "Match line", ""]],
  };
  const FROM_TEAMS = ["colours.names"];     // lines whose words are the team names; the rest of the unnamed ones come from the Match tab
  const SAVE_AFTER = 150;          // ms of quiet before a change is saved, as the score bug's sliders

  const fold = document.querySelector('.sc-fold[data-scene="thumbnail"]');
  const holder = el("edScene"), frame = el("edFrame"), video = el("edVideo");
  let stage = null;                // the preview, made the first time it is shown
  let showing = null;              // the scene over the video ("thumbnail"), or null for the game
  let tab = "match";
  let drawn = 0;                   // goes up with each drawing, so only the newest is shown
  // Changes made here and not yet saved: an answer to an earlier save mustn't undo them.
  let rev = 0, sent = 0, local = null, wait = 0, gameId = null;
  // The scene's pictures as addresses, fetched again only when what they depend on changes.
  let assetsKey = "", assetsAsked = null, assetsRev = 0, fetches = 0;

  const settings = () => (ed.project && ed.project.thumbnail) || null;

  // ---- settings by path -----------------------------------------------------

  // "texts.panel.title.on" -> ["texts", "panel.title", "on"]: a line's key has a dot of its own.
  function steps(path) {
    const parts = path.split(".");
    return parts[0] === "texts" ? ["texts", parts[1] + "." + parts[2]].concat(parts.slice(3)) : parts;
  }
  function get(obj, path) {
    return steps(path).reduce((at, k) => (at == null ? at : at[k]), obj);
  }
  function put(obj, path, value) {
    const keys = steps(path), last = keys.pop();
    keys.reduce((at, k) => at[k], obj)[last] = value;
  }
  // "gradient" is on when true; "panel.right=frame" when that is its value.
  function holds(look, when) {
    const [path, value] = when.split("=");
    return value === undefined ? !!get(look, path) : String(get(look, path)) === value;
  }

  // ---- the look and facts handed to the templates (as scenes.look and scenes.facts) ----

  function shade(color) {
    const n = parseInt(color.slice(1), 16);
    return "#" + [n >> 16, (n >> 8) & 255, n & 255]
      .map((c) => Math.min(255, Math.max(0, Math.round(c * (1 + SHADE)))).toString(16).padStart(2, "0")).join("");
  }
  function lookOf(project) {
    const look = JSON.parse(JSON.stringify(project.thumbnail));
    for (const side of ["home", "away"]) {
      const team = look.teams[side];
      team.color = team.color || project[side].color;
      team.color2 = team.color2 || shade(team.color);
    }
    return look;
  }
  function factsOf(project) {
    const team = (side) => ({ name: project[side].name, code: project[side].code, color: project[side].color });
    return { home: team("home"), away: team("away"), match: Object.assign({}, project.thumbnail.match) };
  }

  // ---- changes and saving -----------------------------------------------------

  // Change the thumbnail's settings: the preview follows at once, the save a moment later.
  function change(fn) {
    const s = settings();
    if (!s || !s.texts) return;        // just reset: nothing to change until the app answers with the settings
    say("");
    fn(s);
    rev += 1;
    local = JSON.stringify(s);
    controls();
    draw();
    clearTimeout(wait);
    wait = setTimeout(send, SAVE_AFTER);
  }
  function send() {
    clearTimeout(wait);
    sent = rev;
    return edSave();
  }

  // ---- the preview over the video -----------------------------------------------

  function assetsFor(project) {
    const s = project.thumbnail;
    const key = JSON.stringify([ed.id, project.crests.home, project.crests.away, s.crests, s.floodlights.picture.file,
      s.colours.picture.file, s.panel.picture.file, s.panel.right, s.panel.frame_t, assetsRev, edCrestRev]);
    if (key !== assetsKey) {
      assetsKey = key;
      const v = ++fetches;
      // A crest or frame is kept under the same name when it changes: ask for each afresh.
      const fresh = (a) => {
        if (typeof a === "string") return a + (a.indexOf("?") < 0 ? "?" : "&") + "v=" + v;
        if (a && typeof a === "object") Object.keys(a).forEach((k) => { a[k] = fresh(a[k]); });
        return a;
      };
      assetsAsked = Promise.resolve()
        .then(() => api().scene_assets(ed.id, project, "thumbnail"))
        .then((res) => (res && res.ok ? fresh(res.assets) : {}), () => ({}));
    }
    return assetsAsked;
  }

  function draw() {
    const project = ed.project, s = settings();
    if (showing !== "thumbnail" || !s || !s.texts || !stage) return;
    const at = ++drawn;
    assetsFor(project).then((assets) => {
      if (at !== drawn) return;
      drawCrests(assets);
      return stage.show("thumbnail", lookOf(project), factsOf(project), assets);
    }).catch(() => {});
  }

  function show(kind) {
    if (kind === showing) return;
    showing = kind;
    holder.hidden = !kind;
    frame.classList.toggle("sc-showing", !!kind);
    if (!kind) return;
    video.pause();
    if (!stage) {
      stage = TDScenes.mount(holder);
      stage.onPictureDrag((which, x, y) => change((s) => { s[which].picture.x = x; s[which].picture.y = y; }));
      if (window.ResizeObserver) new ResizeObserver(() => stage.fit()).observe(holder);
    }
    stage.fit();
    draw();
  }
  // The game stays paused under the scene, whatever key is pressed.
  video.addEventListener("play", () => { if (showing) video.pause(); });

  // Clicking something in the preview goes to its settings.
  holder.addEventListener("click", (e) => {
    const t = e.target;
    const text = t.closest("[data-text]"), crest = t.closest(".td-crest");
    if (text && text.dataset.text === "bubbles") jump("text", fold.querySelector('.sc-pane[data-tab="text"] [data-only="floodlights"]'));
    else if (text) jump("text", fold.querySelector(`.sc-text[data-key="${text.dataset.text}"]`));
    else if (crest) jump("teams", fold.querySelector(`.sc-crest[data-side="${crest.dataset.crest}"]`));
    else if (t.closest(".td-side")) jump("teams", fold.querySelector('.sc-pane[data-tab="teams"] [data-only="colours"]'));
    else jump("back", null);
  });
  function jump(to, row) {
    tab = to;
    controls();
    const target = row || fold.querySelector(`.sc-pane[data-tab="${to}"]`);    target.classList.remove("sc-flash");
    void target.offsetWidth;
    target.classList.add("sc-flash");
  }

  // ---- the fold's controls ---------------------------------------------------

  const options = (select, list) => select.replaceChildren(...list.map(([value, label]) => new Option(label, value)));
  fold.querySelectorAll("[data-fonts]").forEach((s) => options(s, FONTS));
  fold.querySelectorAll("[data-patterns]").forEach((s) => options(s, PATTERNS));

  // A picture's controls: choose one (or go back to the stadium), and its zoom.
  fold.querySelectorAll("[data-picture]").forEach((box) => {
    const which = box.dataset.picture;
    const choose = node("button", null, "Choose picture…");
    choose.type = "button";
    choose.onclick = () => pickPicture(which, choose);
    const stadium = node("button", null, "Use the stadium");
    stadium.type = "button";
    stadium.dataset.stadium = which;
    stadium.title = "Use the stadium picture that comes with TraceDown.";
    stadium.onclick = () => change((s) => { s[which].picture.file = null; });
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
    if (res && res.ok) change((s) => { s[which].picture.file = res.name; });
    else if (res && res.error) say(res.error, true);
  }

  // The lines of text for the chosen design: shown, font and colour, and words where they are the person's own.
  let textsFor = null;
  function buildTexts(design) {
    if (textsFor === design) return;
    textsFor = design;
    fold.querySelector(".sc-texts").replaceChildren(...(TEXTS[design] || []).map(([key, label, words]) => {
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
      if (words) {
        const box = document.createElement(words === "lines" ? "textarea" : "input");
        if (words === "lines") { box.rows = 2; box.title = "A new line starts a new line on the thumbnail."; } else box.type = "text";
        box.maxLength = 60;
        box.className = "sc-words";
        box.dataset.set = `texts.${key}.words`;
        box.setAttribute("aria-label", `The ${label.toLowerCase()}'s words`);
        row.append(box);
      }
      else row.append(node("span", "caption sc-from", FROM_TEAMS.includes(key) ? "From the teams" : "From the Match tab"));
      [font, color].concat(row.querySelector(".sc-words") || []).forEach((input) => { input.dataset.line = key; });
      return row;
    }));
  }

  // Draw the fold as the settings are now. A box being typed in is left alone.
  function controls() {
    const s = settings();
    if (!s || !s.texts) return;
    const look = lookOf(ed.project);
    buildTexts(s.design);
    fold.querySelectorAll(".sc-designs button").forEach((b) => b.classList.toggle("on", b.dataset.value === s.design));
    fold.querySelectorAll(".sc-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
    fold.querySelectorAll(".sc-pane").forEach((p) => p.classList.toggle("on", p.dataset.tab === tab));
    fold.querySelectorAll("[data-only]").forEach((e) => { e.hidden = e.dataset.only.split(" ").indexOf(s.design) < 0; });
    fold.querySelectorAll("[data-when]").forEach((e) => { e.hidden = !holds(look, e.dataset.when); });
    fold.querySelectorAll("[data-set]").forEach((input) => {
      const value = get(look, input.dataset.set);
      if (input.classList.contains("seg-toggle")) {
        input.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.value === value));
        return;
      }
      if (input.dataset.line) input.disabled = !look.texts[input.dataset.line].on;
      if (input.type === "checkbox") { input.checked = !!value; return; }
      if (document.activeElement === input) return;
      if (input.type === "range") {
        input.value = Math.round(value * Number(input.dataset.scale || 1));
        if (input.nextElementSibling) input.nextElementSibling.textContent = input.value + "%";
      } else {
        input.value = value == null ? "" : value;
      }
    });
    fold.querySelectorAll(".sc-text").forEach((row) => row.classList.toggle("off", !look.texts[row.dataset.key].on));
    fold.querySelectorAll("[data-stadium]").forEach((b) => { b.disabled = !s[b.dataset.stadium].picture.file; });
    fold.querySelectorAll(".sc-crest, .sc-team").forEach((row) => {
      const team = ed.project[row.dataset.side];
      row.querySelector(".sc-name").textContent = team.name || team.code;
    });
    fold.querySelectorAll(".sc-crest").forEach((row) => {
      row.querySelector('[data-crest="clear"]').disabled = !s.crests[row.dataset.side];
    });
    frameWords();
  }

  // Each team's crest as the thumbnail shows it: its picture, or a shield in its colour.
  function drawCrests(assets) {
    const look = lookOf(ed.project);
    fold.querySelectorAll(".sc-crest").forEach((row) => {
      const side = row.dataset.side, url = assets && assets.crests && assets.crests[side];
      const pic = row.querySelector(".sc-crest-pic");
      pic.style.backgroundImage = url ? `url("${url}")` : "";
      pic.innerHTML = url ? "" : `<svg viewBox="0 0 100 120" width="100%" height="100%"><path d="M50 4 94 18v38c0 30-20 50-44 60C26 106 6 86 6 56V18z" fill="${look.teams[side].color}" stroke="#fff" stroke-width="6"/></svg>`;
    });
  }

  // Typing, sliding and choosing: each control keeps its setting.
  function kept(input) {
    if (input.type === "checkbox") return input.checked;
    if (input.type === "range") return Number(input.value) / Number(input.dataset.scale || 1);
    return input.value;
  }
  fold.addEventListener("input", (e) => {
    const input = e.target;
    if (!input.dataset.set || input.type === "checkbox" || input.tagName === "SELECT") return;
    if (input.type === "range" && input.nextElementSibling) input.nextElementSibling.textContent = input.value + "%";
    change((s) => put(s, input.dataset.set, kept(input)));
  });
  fold.addEventListener("change", (e) => {
    const input = e.target;
    if (!input.dataset.set || !(input.type === "checkbox" || input.tagName === "SELECT")) return;
    change((s) => put(s, input.dataset.set, kept(input)));
  });
  fold.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.tab) { tab = b.dataset.tab; controls(); return; }
    const s = settings();
    if (!s || !s.texts) return;
    if (b.parentNode.classList.contains("sc-designs")) change((s) => { s.design = b.dataset.value; });
    else if (b.dataset.value && b.parentNode.dataset.set) {
      const path = b.parentNode.dataset.set;
      change((s) => put(s, path, b.dataset.value));
      // A frame from the game: the one at the playhead, unless one was chosen before.
      if (path === "panel.right" && b.dataset.value === "frame" && s.panel.frame_t == null) grabFrame();
    } else if (b.dataset.unset) {
      const side = b.dataset.unset.split(".")[1];
      change((s) => { s.teams[side].color = null; s.teams[side].color2 = null; });
    } else if (b.dataset.crest) crest(b, b.closest(".sc-crest").dataset.side, b.dataset.crest === "pick");
  });

  // The thumbnail's own crest for a team, or back to the score bug's.
  async function crest(button, side, pick) {
    const id = ed.id;
    button.disabled = true;
    let res;
    try { res = await (pick ? api().pick_scene_crest(id, side) : api().clear_scene_crest(id, side)); } catch (e) { res = { ok: false, error: String(e) }; }
    button.disabled = false;
    if (ed.id !== id) return;
    if (!(res && res.ok)) { if (res && res.error) say(res.error, true); controls(); return; }
    assetsRev += 1;
    change((s) => { s.crests[side] = pick; });
  }

  // The Match panel's right side: the picture at the playhead, from the game.
  const frameButton = el("scFrame");
  function frameWords() {
    const s = settings();
    if (!s || !ed.id) return;
    frameButton.textContent = `Use the frame at the playhead (${clock(edClock())})`;
    el("scFrameNote").textContent = s.panel.frame_t == null
      ? "Move the playhead on the timeline to the moment you want."
      : `Showing the moment at ${clock(s.panel.frame_t)}. Move the playhead and use it again for another.`;
  }
  edOnTime.push(() => { if (showing) frameWords(); });
  async function grabFrame() {
    const id = ed.id, t = Math.round(edClock() * 1000) / 1000;
    frameButton.disabled = true;
    let res;
    try { res = await api().edit_frame(id, t); } catch (e) { res = { ok: false, error: String(e) }; }
    frameButton.disabled = false;
    if (ed.id !== id) return;
    if (!(res && res.ok)) { say((res && res.error) || "That frame couldn't be taken from the game.", true); return; }
    assetsRev += 1;
    change((s) => { s.panel.right = "frame"; s.panel.frame_t = t; });
  }
  frameButton.onclick = grabFrame;

  // ---- saving the thumbnail, and Reset --------------------------------------------

  const note = el("scNote");
  function say(text, warn, then) {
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
    say("Saving the thumbnail…");
    if (!(await send())) {         // the thumbnail is drawn from the edit as last saved: stop if that didn't save
      saveButton.disabled = false;
      note.hidden = true;          // the edit's own error is showing
      return;
    }
    let res;
    try { res = await api().save_thumbnail(id); } catch (e) { res = { ok: false, error: String(e) }; }
    if (!(res && res.ok)) {
      saveButton.disabled = false;
      say((res && res.error) || "The thumbnail couldn't be saved.", true);
    }
  };
  function thumbnailDone(p) {
    saveButton.disabled = false;
    if (p.id !== ed.id) return;
    if (!p.ok) { say(p.error || "The thumbnail couldn't be saved.", true); return; }
    const name = String(p.path || "").split(/[\\/]/).pop();
    const open = labelButton("folder", "Open folder", "Open this game's folder; the thumbnail is in Edited.",
      () => api().open_game_folder(p.id));
    say(`Saved as ${name}.`, false, open);
  }

  // Reset puts every thumbnail setting back to how it starts (the match's details stay).
  // It asks first (press it twice): the look is also what the next game starts with.
  const resetButton = el("scReset");
  let resetWait = 0;
  resetButton.onclick = () => {
    clearTimeout(resetWait);
    if (resetButton.dataset.sure !== "yes") {
      resetButton.dataset.sure = "yes";
      resetButton.textContent = "Reset the thumbnail?";
      resetWait = setTimeout(() => { resetButton.dataset.sure = ""; resetButton.textContent = "Reset"; }, 4000);
      return;
    }
    resetButton.dataset.sure = "";
    resetButton.textContent = "Reset";
    const s = settings();
    if (!s) return;
    // The app fills in everything left out with how it starts.
    ed.project.thumbnail = { match: s.match };
    rev += 1;
    local = null;
    assetsRev += 1;
    send();
  };

  // ---- what app.js calls -----------------------------------------------------

  // The edit as saved (or a game just opened): redraw the fold and the preview.
  function render(project) {
    if (!project || !project.thumbnail) return;
    if (ed.id !== gameId) {
      gameId = ed.id;
      clearTimeout(wait);
      rev = sent = 0;
      local = null;
      say("");
      saveButton.disabled = false;
    } else if (rev !== sent && local) {
      project.thumbnail = JSON.parse(local);        // changed again since that save was sent: keep the newer
    }
    controls();
    draw();
  }

  // A fold was opened or closed (or null: look again): the scene of an open scene fold covers the video.
  // Not in the Fullscreen Editor, where the folds are hidden: the game shows there.
  function opened(changed) {
    const open = Array.prototype.filter.call(document.querySelectorAll(".sc-fold"), (f) => f.open);
    let kind = null;
    if (edFocus) kind = null;
    else if (changed && changed.open && changed.dataset.scene) kind = changed.dataset.scene;
    else if (open.some((f) => f.dataset.scene === showing)) kind = showing;
    else if (open.length) kind = open[0].dataset.scene;
    show(kind);
  }

  window.edScenes = { render, opened, project: () => ed.project, thumbnailDone };
  opened(null);
})();
