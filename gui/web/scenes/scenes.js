/* The scenes TraceDown draws over a game: the thumbnail's three designs, the
   intro's two scenes and the outro's three layouts. Everything is drawn on a fixed 1920x1080
   stage scaled to fit, so the Editor's preview (WebKit) and the saved picture
   (Chromium) come out the same. Any motion is worked out from the time alone, with
   no CSS animations, so a moment can be drawn exactly, however it was reached.

   TDScenes.mount(el) -> stage
     stage.fit()                                   scale the stage to el's width
     stage.show(kind, look, facts, assets, opts)   draw a scene; resolves once fonts and pictures are in
     stage.at(t)                                   draw the moment t seconds in (the thumbnail has none)
                                                   and seek a background video handed in as assets.video
     stage.backdrop()                              after show(..., {backdrop: true}), which draws only the
                                                   still behind an intro or outro: where it was drawn and how
                                                   it pushes in (null when nothing is drawn behind)
     stage.length()                                the scene's length in seconds (0 for the thumbnail)
     stage.onPictureDrag(cb)                       cb(which, x, y) when a picture is dragged to a new spot */
(function () {
  "use strict";

  const W = 1920, H = 1080;
  const FONTS = ["barlow", "bebas", "anton", "saira", "titillium", "poppins"];
  // The bundled picture, found next to this script so it works from any page that loads it.
  const HERE = (document.currentScript && document.currentScript.src) || location.href;
  const STADIUM = new URL("../media/stadium.jpg", HERE).href;
  const DROP = "0 7.68px 19.2px rgba(0,0,0,.6)";      // the soft shadow under big words

  // ---- small helpers ------------------------------------------------------

  function h(tag, cls, kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    (kids || []).forEach(k => { if (k) e.appendChild(typeof k === "string" ? document.createTextNode(k) : k); });
    return e;
  }

  function svg(tag, attrs) {
    const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach(k => e.setAttribute(k, attrs[k]));
    return e;
  }

  function font(key) {
    return FONTS.indexOf(key) >= 0 ? key : "bebas";
  }

  function family(key) {
    return '"td-' + font(key) + '", sans-serif';
  }

  function rgba(hex, alpha) {
    const n = parseInt(String(hex).slice(1), 16) || 0;
    return "rgba(" + (n >> 16) + "," + (n >> 8 & 255) + "," + (n & 255) + "," + alpha + ")";
  }

  // ---- measuring letters --------------------------------------------------

  const pen = document.createElement("canvas").getContext("2d");
  let inks = {}, inked = 0;
  const INKS_KEPT = 400;      // measurements kept before the store starts again (typing makes new ones)

  // Where a font's letters sit in a line box one font-size tall: how far to move the
  // words down so their capitals (baseline to cap height) are in the middle, and the
  // space either side of the words' own ink. Kept per font, size and words.
  const finite = (n) => (Number.isFinite(n) ? n : 0);     // old WebKit may not measure these
  function ink(key, size, words) {
    const id = key + "/" + size + "/" + words;
    if (!inks[id]) {
      if (++inked > INKS_KEPT) { inks = {}; inked = 1; }
      pen.font = size + 'px "td-' + font(key) + '"';
      const box = pen.measureText(words), cap = pen.measureText("H").actualBoundingBoxAscent;
      const ascent = box.fontBoundingBoxAscent, descent = box.fontBoundingBoxDescent;
      inks[id] = {
        down: finite((descent - ascent + cap) / 2),                         // the line box's middle minus the capitals' middle
        left: finite(-box.actualBoundingBoxLeft),                          // empty space before the first letter's ink
        right: finite(box.width - box.actualBoundingBoxRight),             // and after the last letter's
      };
    }
    return inks[id];
  }

  // ---- text lines and fitting ---------------------------------------------

  // A line of text the person sees, in its font and colour. It is hidden when it is
  // off and left out when it has no words. `size` is its largest font size and
  // `lines` how many lines it may take; fitting shrinks it from there to its box.
  // A new line in the words starts a new line only where `breaks` is set.
  function textLine(scene, key, line, words, cls, size, opts) {
    opts = opts || {};
    words = String(words || "").trim();
    if (!opts.breaks) words = words.replace(/\s*\n\s*/g, " ");
    const e = h("div", cls + ((opts.lines || 1) === 1 ? " td-line" : ""), [words]);
    e.dataset.text = key;
    e.style.fontFamily = family(line.font);
    e.style.color = line.color;
    if (!words) e.style.display = "none";
    if (!line.on) e.style.visibility = "hidden";
    scene.fits.push({el: e, size: size, lines: opts.lines || 1, height: opts.height || 1});
    return e;
  }

  // Step the font size down from maxPx until the words fit their box's width and
  // take no more than `lines` lines of `height` (the line height, in font sizes).
  // The box's own height counts its lines; scrollHeight would count the font's
  // full ascent and descent, which pass a tight line height.
  function fitText(el, maxPx, lines, height) {
    // Words broken onto more lines than allowed get the room for them, rather than shrinking to nothing.
    lines = Math.max(lines || 1, el.textContent.split("\n").length);
    height = height || 1;
    let size = maxPx;
    el.style.fontSize = size + "px";
    if (el.style.display === "none") return size;
    while (size > 8 && (el.scrollWidth > el.clientWidth || el.offsetHeight > lines * height * size + 1)) {
      size = Math.max(8, size * 0.96);
      el.style.fontSize = size + "px";
    }
    return size;
  }

  // ---- info bubbles -------------------------------------------------------

  const BUBBLE = {height: 84.48, pad: 38.4, size: 44.16, dot: 30.72, gap: 17.28, apart: 28.8};
  const CAP_FIX = {bebas: 1.3, anton: 1.05};       // these fonts' capitals are small for their size

  // The match details as bubbles (date, kickoff, ground), leaving off any that are
  // empty or switched off.
  function bubbles(scene, look, match) {
    const row = h("div", "td-bubbles" + (look.dots ? "" : " td-nodots"));
    row.dataset.text = "bubbles";
    row.dataset.shape = look.shape;
    row.style.setProperty("--td-bubble-bg", look.color);
    row.style.setProperty("--td-bubble-ink", look.ink);
    row.style.fontFamily = family(look.font);
    ["date", "kickoff", "ground"].forEach(k => {
      const words = String(match[k] || "").trim();
      if (look.show[k] && words) row.appendChild(h("span", "td-bubble", [h("i", "td-dot"), h("span", "td-bubble-words", [words])]));
    });
    if (!row.children.length) row.style.display = "none";
    scene.rows.push({row: row, font: font(look.font), dots: look.dots});
    return row;
  }

  // Size a row of bubbles, shrinking it until it fits across its box, with each
  // bubble's words centred on their ink.
  function fitBubbles(entry) {
    let scale = 1;
    for (;;) {
      sizeBubbles(entry, scale);
      if (entry.row.scrollWidth <= entry.row.clientWidth || scale < 0.3) return;
      scale *= 0.95;
    }
  }

  function sizeBubbles(entry, scale) {
    const size = BUBBLE.size * (CAP_FIX[entry.font] || 1) * scale;
    Array.prototype.forEach.call(entry.row.children, (bubble, i) => {
      const dot = bubble.firstChild, words = bubble.lastChild;
      const at = ink(entry.font, size, words.textContent);
      const across = (at.right - (entry.dots ? 0 : at.left)) / 2;
      bubble.style.height = BUBBLE.height * scale + "px";
      bubble.style.fontSize = size + "px";
      bubble.style.marginLeft = i ? BUBBLE.apart * scale + "px" : "0";
      bubble.style.paddingLeft = BUBBLE.pad * scale + across + "px";
      bubble.style.paddingRight = BUBBLE.pad * scale - across + "px";
      dot.style.width = dot.style.height = BUBBLE.dot * scale + "px";
      dot.style.marginRight = BUBBLE.gap * scale + "px";
      words.style.transform = "translateY(" + at.down + "px)";
    });
  }

  // ---- patterns -----------------------------------------------------------

  const TEAM_DOTS = [7.68, 8.64, 49.92];     // a dot's solid radius, its edge, and the space between dots
  const PANEL_DOTS = [6.72, 7.68, 46.08];

  const THUMB_LINES = [19.2, 57.6];          // a slanted line's width, and the stripe it repeats in
  const SCENE_LINES = [23.04, 69.12];

  // A pattern laid over a colour, as CSS background layers ("" for plain).
  function pattern(kind, ink, dotInk, dots, lines) {
    lines = lines || THUMB_LINES;
    const zig = (angle, at) => "linear-gradient(" + angle + "deg," + ink + " 25%,transparent 25%) " + at + "/76.8px 76.8px";
    return ({
      lines: "repeating-linear-gradient(100deg," + ink + " 0 " + lines[0] + "px,transparent " + lines[0] + "px " + lines[1] + "px)",
      plain: "",
      hoops: "repeating-linear-gradient(0deg," + ink + " 0 48px,transparent 48px 96px)",
      dots: "radial-gradient(" + dotInk + " " + dots[0] + "px,transparent " + dots[1] + "px) 0 0/" + dots[2] + "px " + dots[2] + "px",
      zigzag: [zig(135, "-38.4px 0"), zig(225, "-38.4px 0"), zig(315, "0 0"), zig(45, "0 0")].join(","),
      checks: "conic-gradient(" + ink + " 25%,transparent 0 50%," + ink + " 0 75%,transparent 0) 0 0/96px 96px",
    })[kind] || "";
  }

  // A colour, or a gradient into a second colour, with a pattern over it.
  function fill(color, color2, gradient, angle, layers) {
    const base = gradient ? "linear-gradient(" + angle + "deg," + color + "," + color2 + ")" : color;
    return (layers ? layers + "," : "") + base;
  }

  // ---- crests and pictures ------------------------------------------------

  const SHIELD = "M50 4 94 18v38c0 30-20 50-44 60C26 106 6 86 6 56V18z";

  // A team's crest: its picture, or (with none) a shield in its colour with its code.
  function crest(scene, side, url, color, code) {
    const box = h("div", "td-crest td-crest-" + side);
    box.dataset.crest = side;
    if (url) {
      const img = h("img", "td-crest-pic");
      img.alt = "";
      img.src = url;
      img.tdBroken = () => box.replaceChild(shield(scene, color, code), img);
      box.appendChild(img);
    } else {
      box.appendChild(shield(scene, color, code));
    }
    return box;
  }

  // Letters that can be read on a colour: dark on a light one (a white team's shield), else white.
  // The same rule the score bug uses (scorebug._light).
  function inkOn(color) {
    const n = parseInt(String(color || "").slice(1), 16) || 0;
    return ((n >> 16) * 299 + (n >> 8 & 255) * 587 + (n & 255) * 114) / 1000 > 150 ? "#1c1226" : "#fff";
  }

  function shield(scene, color, code) {
    const s = svg("svg", {"class": "td-shield", viewBox: "0 0 100 120", preserveAspectRatio: "xMidYMid meet"});
    s.appendChild(svg("path", {d: SHIELD, fill: color, stroke: "#fff", "stroke-width": 5}));
    const text = svg("text", {x: 50, y: 74, "text-anchor": "middle", fill: inkOn(color)});
    text.style.fontFamily = family("bebas");          // a style, so a page's own `* {font-family}` can't override it
    text.textContent = code;
    s.appendChild(text);
    scene.shields.push(text);
    return s;
  }

  // The code as big as fits across the shield, its capitals in the shield's middle.
  function fitShield(text) {
    pen.font = '100px "td-bebas"';
    const width = pen.measureText(text.textContent).width || 1;
    const size = Math.max(6, Math.min(44, 72 * 100 / width));
    const cap = pen.measureText("H").actualBoundingBoxAscent * size / 100;
    text.setAttribute("font-size", size);
    text.setAttribute("y", 60 + cap / 2);
  }

  // A picture (the person's own, or the stadium) zoomed in on its focal point.
  // `which` is the design it belongs to, as handed back when it is dragged.
  function picture(scene, which, url, look) {
    const img = h("img", "td-pic");
    img.alt = "";
    img.draggable = false;
    img.src = url || STADIUM;
    img.tdBroken = () => { img.src = STADIUM; return img.decode().catch(() => {}); };
    place(img, look);
    scene.pictures.push({img: img, which: which, look: {zoom: look.zoom, x: look.x, y: look.y}});
    return img;
  }

  function place(img, look) {
    const at = look.x + "% " + look.y + "%";
    img.style.objectPosition = at;
    img.style.transformOrigin = at;
    img.style.transform = "scale(" + look.zoom + ")";
  }

  // ---- the thumbnail's designs --------------------------------------------

  function matchLine(parts) {
    return parts.map(p => String(p || "").trim()).filter(Boolean).join(" · ");
  }

  const THUMBNAILS = {
    // Big title on top, both crests with glowing VS letters between them, bubbles along the bottom.
    floodlights(scene, look, facts, assets) {
      const fl = look.floodlights, texts = look.texts;
      const root = h("div", "td-scene td-floodlights");
      if (fl.background === "picture") {
        root.appendChild(h("div", "td-back-pic", [picture(scene, "floodlights", assets.picture, fl.picture)]));
        scene.hits.floodlights = () => true;
      } else {
        root.appendChild(h("div", "td-full td-drawn"));
      }
      root.appendChild(h("div", "td-full td-shade"));
      const title = textLine(scene, "floodlights.title", texts["floodlights.title"], facts.match.title, "td-title", 249.6);
      title.style.textShadow = fl.glow ? "0 0 57.6px " + rgba(fl.glow_color, 0.9) + "," + DROP : DROP;
      const vs = textLine(scene, "floodlights.vs", texts["floodlights.vs"], texts["floodlights.vs"].words, "td-vs", 192);
      vs.style.textShadow = "0 0 48px #fff," + DROP;
      root.appendChild(title);
      root.appendChild(crest(scene, "home", assets.crests.home, look.teams.home.color, facts.home.code));
      root.appendChild(vs);
      root.appendChild(crest(scene, "away", assets.crests.away, look.teams.away.color, facts.away.code));
      root.appendChild(bubbles(scene, look.bubbles, facts.match));
      return root;
    },

    // Each half in its team's colour with its crest, and a dark slanted panel in the middle.
    colours(scene, look, facts, assets) {
      const texts = look.texts, teams = look.teams, m = facts.match;
      const ink = "rgba(255,255,255,.08)", layers = pattern(look.pattern, ink, "rgba(255,255,255,.14)", TEAM_DOTS);
      const root = h("div", "td-scene td-colours");
      const left = h("div", "td-side td-side-l"), right = h("div", "td-side td-side-r");
      left.style.background = fill(teams.home.color, teams.home.color2, look.gradient, 200, layers);
      right.style.background = fill(teams.away.color, teams.away.color2, look.gradient, 160, layers);
      const centre = h("div", "td-centre");
      if (look.colours.centre === "picture") {
        centre.appendChild(h("div", "td-centre-pic", [picture(scene, "colours", assets.centre, look.colours.picture)]));
        centre.appendChild(h("div", "td-full td-dim"));
        // The panel leans: its edges are 10 degrees off upright about the stage's middle.
        scene.hits.colours = (x, y) => Math.abs(x + Math.tan(Math.PI / 18) * (y - H / 2) - W / 2) < W * 0.23;
      }
      const mid = h("div", "td-mid", [
        textLine(scene, "colours.title", texts["colours.title"], m.title, "td-title", 96),
        textLine(scene, "colours.names", texts["colours.names"], facts.home.name, "td-names", 163.2, {lines: 2, height: 0.95}),
        textLine(scene, "colours.vs", texts["colours.vs"], texts["colours.vs"].words, "td-vs", 69.12),
        textLine(scene, "colours.names", texts["colours.names"], facts.away.name, "td-names", 163.2, {lines: 2, height: 0.95}),
        textLine(scene, "colours.info", texts["colours.info"], matchLine([m.date, m.ground]).toUpperCase(), "td-info", 38.4, {height: 1.3}),
      ]);
      root.appendChild(left);
      root.appendChild(right);
      root.appendChild(crest(scene, "home", assets.crests.home, teams.home.color, facts.home.code));
      root.appendChild(centre);
      root.appendChild(mid);
      root.appendChild(crest(scene, "away", assets.crests.away, teams.away.color, facts.away.code));
      return root;
    },

    // A light panel cut at an angle over a picture, with the title, headline and match line.
    panel(scene, look, facts, assets) {
      const texts = look.texts, p = look.panel, m = facts.match, headInk = texts["panel.headline"].color;
      const root = h("div", "td-scene td-panel");
      root.appendChild(h("div", "td-right", [picture(scene, "panel", assets.panel, p.picture)]));
      scene.hits.panel = (x, y) => x > W * 0.58 - W * 0.58 * 0.14 * (y / H);
      const slab = h("div", "td-slab");
      slab.style.background = fill(p.color, p.color2, p.gradient, 160, pattern(p.pattern, rgba(headInk, 0.06), rgba(headInk, 0.12), PANEL_DOTS));
      root.appendChild(slab);
      root.appendChild(crest(scene, "home", assets.crests.home, look.teams.home.color, facts.home.code));
      root.appendChild(crest(scene, "away", assets.crests.away, look.teams.away.color, facts.away.code));
      const title = m.title.trim() ? "— " + m.title.trim() + " —" : "";
      const names = [facts.home.name, facts.away.name].map(n => String(n || "").trim()).filter(Boolean).join(" vs ");
      root.appendChild(h("div", "td-text", [
        textLine(scene, "panel.title", texts["panel.title"], title, "td-title", 49.92),
        textLine(scene, "panel.headline", texts["panel.headline"], texts["panel.headline"].words, "td-headline", 172.8, {lines: 2, height: 0.92, breaks: true}),
        textLine(scene, "panel.info", texts["panel.info"], matchLine([names, m.date]), "td-info", 42.24, {lines: 2, height: 1.4}),
      ]));
      return root;
    },
  };

  // ---- time ---------------------------------------------------------------

  // A CSS timing curve, cubic-bezier(x1, y1, x2, y2), as a function of progress 0 to 1.
  function curve(x1, y1, x2, y2) {
    const along = (a, b, s) => 3 * a * s * (1 - s) * (1 - s) + 3 * b * s * s * (1 - s) + s * s * s;
    return p => {
      if (p <= 0) return 0;
      if (p >= 1) return 1;
      let low = 0, high = 1, s = p;
      for (let i = 0; i < 40; i++) {
        s = (low + high) / 2;
        if (along(x1, x2, s) < p) low = s; else high = s;
      }
      return along(y1, y2, s);
    };
  }

  const EASE = curve(0.25, 0.1, 0.25, 1), EASE_OUT = curve(0, 0, 0.58, 1), EASE_IN_OUT = curve(0.42, 0, 0.58, 1);
  const SLIDE = curve(0.2, 0.8, 0.2, 1), POP = curve(0.2, 0.9, 0.3, 1.3), VS_POP = curve(0.2, 0.9, 0.3, 1.4);

  // How far along a move is at t: it starts `delay` seconds in and takes `secs`, shaped by its curve.
  function step(t, delay, secs, shape) {
    return (shape || EASE)(Math.min(1, Math.max(0, (t - delay) / secs)));
  }

  const mix = (a, b, k) => a + (b - a) * k;
  const upTo1 = k => Math.min(1, Math.max(0, k));
  const cycle = (t, secs) => (t % secs + secs) % secs / secs;      // how far through a repeating move

  // A colour mixed toward white, as CSS color-mix() would (old WebKit has no color-mix).
  function lighter(hex, amount) {
    const n = parseInt(String(hex).slice(1), 16) || 0;
    return "rgb(" + [n >> 16, n >> 8 & 255, n & 255].map(c => Math.round(c + (255 - c) * amount)).join(",") + ")";
  }

  // ---- what goes behind an intro or outro ---------------------------------

  const VIDEOS = ["stadium", "video", "game"];      // backgrounds that are videos, laid under the stage

  // A still behind a scene: the person's photo, the thumbnail's picture or a frame (the stadium with none).
  function still(url) {
    const img = h("img", "td-pic");
    img.alt = "";
    img.draggable = false;
    img.src = url || STADIUM;
    img.tdBroken = () => { img.src = STADIUM; return img.decode().catch(() => {}); };
    return img;
  }

  // Whether a scene draws its own background: not when it is a video, nor over one.
  function drawsBackground(scene, kind) {
    if (VIDEOS.indexOf(kind) >= 0) scene.video = true;
    return !scene.transparent && VIDEOS.indexOf(kind) < 0;
  }

  // The Editor's background <video> (assets.video) kept at the moment shown: from the
  // background's start, or for a clip from the game from where it stood when handed
  // over, at half speed. A playing video runs free and is only moved when it is well
  // off (the preview started again, or was moved along): every move makes WebKit stall
  // for a moment, after which a tight limit would move it again, and again (a few
  // frames a second). Nor is it moved while it is still getting to the last place.
  const OFF_BY = 1.0;        // seconds a playing background video may be off before it is moved
  function seek(scene, t) {
    const video = scene.assets.video;
    if (!video || !scene.video || video.seeking) return;
    const game = scene.look.background.kind === "game";
    // A clip from the game plays at half speed; the end of the game behind the Split outro, as it was.
    const rate = game && !scene.look.background.ending ? 0.5 : 1;
    let want = (game ? scene.videoFrom || 0 : scene.look.background.start) + t * rate;
    if (video.duration) want %= video.duration;
    let off = Math.abs(video.currentTime - want);
    if (video.duration) off = Math.min(off, video.duration - off);       // just past its end is just after its start
    if (off > (video.paused ? 0.001 : OFF_BY)) video.currentTime = want;
  }

  // The thumbnail's picture as the thumbnail frames it (zoom and focal point), or the
  // Floodlights framing when the look doesn't say.
  function thumbFraming(bg) {
    return bg.thumb_picture || {zoom: 1.25, x: 50, y: 20};
  }

  function dim(amount) {
    const e = h("div", "td-full");
    e.style.background = "rgba(0,0,0," + amount + ")";
    return e;
  }

  function soften(e, filter) {
    e.style.webkitFilter = e.style.filter = filter || "none";
  }

  // ---- the intro ------------------------------------------------------------

  const SWEEP = 2784, DRIFT = 460.8;          // how far the light sweeps across a band, and the pattern drifts

  const INTROS = {
    // Two bands, home from the left and away from the right, each in its team's colours
    // with its crest, its name and a short line, over a drifting pattern and a light sweep.
    teams(scene, look, facts, assets) {
      const teams = look.teams, texts = look.texts;
      const layers = pattern(teams.pattern, "rgba(255,255,255,.07)", "rgba(255,255,255,.12)", TEAM_DOTS, SCENE_LINES);
      const root = h("div", "td-scene td-intro td-teams");
      const bands = ["home", "away"].map(side => {
        const team = teams[side], name = texts["teams." + side + "_name"], line = texts["teams." + side + "_line"];
        const band = h("div", "td-band td-band-" + side);
        band.style.background = teams.gradient
          ? "radial-gradient(ellipse 70% 120% at 50% 50%," + team.color + "," + team.color2 + " 75%)" : team.color;
        const drift = h("div", "td-drift"), sweep = h("div", "td-sweep");
        drift.style.background = layers || "none";
        const words = [
          textLine(scene, "teams." + side + "_name", name, facts[side].name, "td-band-name", 61.44),
          textLine(scene, "teams." + side + "_line", line, line.words, "td-band-line", 49.92),
        ];
        const badge = crest(scene, side, assets.crests[side], team.color, facts[side].code);
        [drift, sweep, words[0], badge, words[1]].forEach(k => band.appendChild(k));
        root.appendChild(band);
        return {band: band, drift: drift, sweep: sweep, crest: badge};
      });
      const moving = teams.motion === "moving";
      // The home band slides in first, with its name and line, and the away band a
      // quarter second later; each crest pops once its band is in.
      scene.draw = t => bands.forEach((b, i) => {
        const late = i * 0.25, from = i ? 1 : -1;
        b.band.style.transform = "translateX(" + from * 100 * (1 - step(t, late, 0.7, SLIDE)) + "%)";
        const pop = step(t, 0.6 + late, 0.6, POP);
        b.crest.style.opacity = upTo1(pop);
        b.crest.style.transform = "scale(" + mix(0.6, 1, pop) + ")";
        const drift = moving ? cycle(t, 4) : 0;
        b.drift.style.transform = "translateX(" + (i && moving ? -DRIFT * (1 - drift) : -DRIFT * drift) + "px)";
        const sweep = t - i * 0.6;
        b.sweep.style.display = moving ? "" : "none";
        b.sweep.style.transform = "translateX(" + (sweep < 0 ? 0 : SWEEP * EASE_IN_OUT(cycle(sweep, 4))) + "px)";
      });
      return root;
    },

    // The Floodlights thumbnail brought to life: the title tracks in, the crests slide
    // in, VS pops and the bubbles fade up, over a slowly pushing background.
    vs(scene, look, facts, assets) {
      const texts = look.texts, v = look.vs, bg = look.background, m = look.match;
      const root = h("div", "td-scene td-intro td-vsscene");
      let back = null;
      if (drawsBackground(scene, bg.kind)) {
        const pic = bg.kind === "drawn" ? h("div", "td-full td-drawn") : still(assets.background);
        if (bg.kind === "thumb") place(pic, thumbFraming(bg));
        back = h("div", "td-back", [pic]);
        const bright = (bg.soft ? 0.85 : 0.8) * (1 - bg.darken / 100);
        soften(back, (bg.soft ? "blur(8.64px) " : "") + "brightness(" + bright + ")");
        root.appendChild(back);
      }
      // The background pushes in slowly: from 1.25 at 50% 20% (as the mockup), or for the
      // thumbnail's picture from its own framing, toward its own focal point.
      const length = look.length, framing = thumbFraming(bg), push = bg.kind === "thumb" ? 1 : 1.25;
      const origin = bg.kind === "thumb" ? [framing.x, framing.y] : [50, 20];
      if (back) {
        back.style.transformOrigin = origin[0] + "% " + origin[1] + "%";
        scene.back = {layers: [back], origin: origin, push: [push, push * 1.12], secs: length};
      }
      root.appendChild(h("div", "td-full td-shade"));
      const title = textLine(scene, "vs.title", texts["vs.title"], m.title, "td-title", 249.6);
      title.style.textShadow = v.title_glow ? "0 0 57.6px " + v.glow_color + "," + DROP : DROP;
      const home = crest(scene, "home", assets.crests.home, look.teams.home.color, facts.home.code);
      const away = crest(scene, "away", assets.crests.away, look.teams.away.color, facts.away.code);
      const vs = versus(scene, v, texts["vs.vs"]);
      const row = bubbles(scene, Object.assign({}, look.bubbles, {font: texts["vs.bubbles"].font, ink: texts["vs.bubbles"].color}), m);
      row.dataset.text = "vs.bubbles";
      if (!texts["vs.bubbles"].on) row.style.visibility = "hidden";
      [home, vs, away, title, row].forEach(k => root.appendChild(k));
      scene.draw = t => {
        if (back && !scene.backdrop) back.style.transform = "scale(" + push * mix(1, 1.12, upTo1(t / length)) + ")";
        const track = step(t, 0.2, 1, EASE_OUT);
        title.style.opacity = track;
        title.style.letterSpacing = mix(0.3, 0.04, track) + "em";
        const slide = 1 - step(t, 0.5, 0.8, SLIDE);
        home.style.transform = "translateX(" + -576 * slide + "px)";
        away.style.transform = "translateX(" + 576 * slide + "px)";
        vs.style.transform = "translate(-50%,-50%) scale(" + step(t, 1.2, 0.5, VS_POP) + ")";
        row.style.opacity = step(t, 1.6, 0.5);
      };
      return root;
    },
  };

  // VS in one of its styles: a circle, diamond, shield, badge, a stripe down the
  // middle, V / S, lines above and below, or just the letters, glowing.
  const VS_FIXED = ["circle", "diamond", "shield"];       // styles whose shape the letters must fit inside
  const VS_FONT = {text: 192, slash: 182.4};

  function versus(scene, v, line) {
    const style = v.style, size = v.size, ring = v.ring_on ? v.ring : "transparent";
    const shape = h("div", "td-versus td-versus-" + style);
    shape.style.setProperty("--td-vs-fill", v.fill);
    shape.style.setProperty("--td-vs-light", lighter(v.fill, 0.18));
    shape.style.setProperty("--td-vs-ring", ring);
    shape.style.setProperty("--td-vs-s", size);
    if (style === "text") shape.style.textShadow = "0 0 48px " + ring + "," + DROP;
    const words = textLine(scene, "vs.vs", line, line.words, "td-versus-words", (VS_FONT[style] || 115.2) * size);
    words.style.maxWidth = (VS_FIXED.indexOf(style) >= 0 ? 177.4 : 768) * size + "px";
    shape.appendChild(words);
    // Once fitted, the capitals sit in the middle of the shape, whatever the font.
    scene.after.push(() => {
      const at = ink(line.font, parseFloat(words.style.fontSize), words.textContent);
      words.style.transform = "translateY(" + at.down + "px)";
    });
    return shape;
  }

  // ---- the outro ------------------------------------------------------------

  const DRAWN = "radial-gradient(ellipse 30% 40% at 12% 0%,rgba(190,220,255,.85),transparent 70%),radial-gradient(ellipse 30% 40% at 88% 0%,rgba(190,220,255,.85),transparent 70%),radial-gradient(ellipse 80% 50% at 50% 115%,#1f7a3a,transparent 70%),linear-gradient(#0b1530,#071022 55%,#0d3a1e)";
  const OUTRO_SIZES = {          // the names' and the bottom line's largest sizes in each layout
    classic: {names: 53.76, bottom: 42.24}, bar: {names: 46.08, bottom: 42.24}, split: {names: 80.64, bottom: 34.56},
  };
  const SCORE_SIZES = {classic: 326.4, bar: 211.2, split: 307.2};
  const PLATE_END = 26.88, PLATE_WIDTH = 1651.2;      // the bar's team-colour ends, and the bar's length

  // The outro's background, edge to edge: the team colours (glowing, blended, or split
  // slanted or straight), the thumbnail's picture, drawn floodlights, a plain colour or a photo.
  function outroBack(look, assets) {
    const bg = look.background, teams = look.teams, g = look.gradient;
    const h1 = teams.home.color, a1 = teams.away.color, h2 = g ? teams.home.color2 : h1, a2 = g ? teams.away.color2 : a1;
    const back = h("div", "td-back");
    const paint = {
      glow: g ? "radial-gradient(ellipse 60% 80% at 0% 50%," + h2 + "," + h1 + " 38%,transparent 72%),radial-gradient(ellipse 60% 80% at 100% 50%," + a2 + "," + a1 + " 38%,transparent 72%),#07070b"
              : "radial-gradient(ellipse 60% 80% at 0% 50%," + h1 + ",transparent 70%),radial-gradient(ellipse 60% 80% at 100% 50%," + a1 + ",transparent 70%),#07070b",
      blend: "linear-gradient(90deg," + h2 + "," + h1 + " 22%," + a1 + " 78%," + a2 + ")",
      slant: "linear-gradient(100deg," + h2 + "," + h1 + " 50%," + a1 + " 50%," + a2 + ")",
      halves: "linear-gradient(90deg," + h2 + "," + h1 + " 50%," + a1 + " 50%," + a2 + ")",
      drawn: DRAWN,
      plain: bg.color,
    }[bg.kind];
    if (paint) {
      back.style.background = paint;
    } else {
      const img = still(assets.background);
      if (bg.kind === "thumb") place(img, thumbFraming(bg));
      back.appendChild(img);
    }
    if (bg.soft) soften(back, "blur(8.64px)");
    return back;
  }

  // The order the goals went in, by their minutes (a tie goes to the home team first).
  function goalOrder(goals) {
    const list = [];
    ["home", "away"].forEach(side => (goals[side] || []).forEach(minute => list.push({side: side, minute: parseInt(minute, 10) || 0})));
    return list.sort((a, b) => a.minute - b.minute);
  }

  // Full time: the score, both crests, the names and goal minutes in one of three
  // layouts (score in the middle, a scoreboard bar, or one team per half), then a fade or a cut.
  function outro(scene, look, facts, assets) {
    const lay = OUTRO_SIZES[look.layout] ? look.layout : "classic", texts = look.texts, teams = look.teams, bg = look.background;
    const root = h("div", "td-scene td-outro td-lay-" + lay);
    if (drawsBackground(scene, bg.kind)) {
      const layers = [outroBack(look, assets)];
      if (bg.darken) layers.push(dim(bg.darken / 100));
      layers.forEach(k => root.appendChild(k));
      scene.back = {layers: layers, origin: [50, 50], push: [1, 1], secs: look.length};
    }
    // The halves slide in over the end of the game (scenes.look), then cover everything.
    const halves = lay !== "split" ? [] : ["home", "away"].map(side => {
      const team = teams[side], half = h("div", "td-half td-half-" + side);
      half.style.background = look.gradient ? "linear-gradient(100deg," + team.color + "," + team.color2 + ")" : team.color;
      root.appendChild(half);
      return half;
    });
    const drift = h("div", "td-drift");
    drift.style.background = pattern(bg.pattern, "rgba(255,255,255,.07)", "rgba(255,255,255,.12)", TEAM_DOTS, SCENE_LINES) || "none";
    root.appendChild(drift);
    let plate = null;
    if (lay === "bar") {
      const h1 = teams.home.color, a1 = teams.away.color;
      const h2 = look.gradient ? teams.home.color2 : h1, a2 = look.gradient ? teams.away.color2 : a1;
      plate = h("div", "td-plate");
      plate.style.background = "linear-gradient(90deg," + h2 + "," + h1 + " " + PLATE_END + "px,#0e0e12 " + PLATE_END + "px,#0e0e12 " +
        (PLATE_WIDTH - PLATE_END) + "px," + a1 + " " + (PLATE_WIDTH - PLATE_END) + "px," + a2 + ")";
      root.appendChild(plate);
    }
    const sizes = OUTRO_SIZES[lay];
    const top = h("div", "td-top-box", [textLine(scene, "top", texts.top, texts.top.words, "td-top", 46.08, {height: 1.2})]);
    const crests = ["home", "away"].map(side => crest(scene, side, assets.crests[side], teams[side].color, facts[side].code));
    // The score, as one line ("2–1"), or in the split layout one number in each half.
    const numbers = [], scores = [];
    const number = () => { const n = h("span", "td-score-n"); numbers.push(n); return n; };
    const scoreBox = cls => {
      const e = h("div", "td-score " + cls);
      e.dataset.text = "score";
      e.style.fontFamily = family(texts.score.font);
      e.style.color = texts.score.color;
      e.style.fontSize = SCORE_SIZES[lay] + "px";
      if (!texts.score.on) e.style.visibility = "hidden";
      scores.push(e);
      return e;
    };
    if (lay === "split") {
      scoreBox("td-score-home").appendChild(number());
      scoreBox("td-score-away").appendChild(number());
    } else {
      const box = scoreBox("td-score-line");
      [number(), h("span", "td-score-sep", ["–"]), number()].forEach(k => box.appendChild(k));
    }
    const goals = ["home", "away"].map(side => h("div", "td-goals td-goals-" + side, [
      textLine(scene, "names", texts.names, facts[side].name, "td-goals-name", sizes.names, {height: 1.2}),
      textLine(scene, "goals", texts.goals, (facts.goals[side] || []).join(" · "), "td-goals-min", 36.48, {height: 1.6}),
    ]));
    const bottom = textLine(scene, "bottom", texts.bottom, texts.bottom.words, "td-bottom", sizes.bottom, {height: 1.2});
    const fade = h("div", "td-full td-fade");
    [crests[0], scores[0], crests[1], scores[1], goals[0], goals[1], top, bottom, fade].forEach(k => k && root.appendChild(k));

    const length = look.length, order = goalOrder(facts.goals), final = [facts.score.home, facts.score.away];
    // Counting up: one goal for each equal slice of the outro's first half.
    const tally = t => {
      if (look.arrive !== "count" || t >= length / 2 || !order.length) return final;
      const shown = Math.min(order.length, Math.floor(t / (length / 2 / order.length) + 1e-9));
      const count = [0, 0];
      order.slice(0, shown).forEach(goal => { count[goal.side === "home" ? 0 : 1] += 1; });
      return count;
    };
    scene.draw = t => {
      halves.forEach((half, i) => {
        half.style.transform = "translateX(" + (i ? 100 : -100) * (1 - step(t, i * 0.15, 0.6, SLIDE)) + "%)";
      });
      drift.style.transform = "translateX(" + (bg.motion === "moving" ? -DRIFT * cycle(t, 6) : 0) + "px)";
      if (plate) plate.style.transform = "scaleX(" + step(t, 0.1, 0.6, SLIDE) + ")";
      top.style.opacity = step(t, 0.2, 0.5);
      crests.forEach(c => { c.style.opacity = step(t, 0.3, 0.6); });
      tally(t).forEach((n, i) => { numbers[i].textContent = n; });
      if (lay === "split") {
        scores.forEach(s => { s.style.opacity = step(t, 0.7, 0.5); });
      } else if (look.arrive === "count") {
        scores[0].style.opacity = step(t, 0.4, 0.3);
        scores[0].style.transform = "translate(-50%,-50%)";
      } else if (look.arrive === "slide") {
        const k = step(t, 0.5, 0.7, SLIDE);
        scores[0].style.opacity = upTo1(k);
        scores[0].style.transform = "translate(-50%," + mix(20, -50, k) + "%)";
      } else {
        const k = step(t, 0.5, 0.6, POP);
        scores[0].style.opacity = upTo1(k);
        scores[0].style.transform = "translate(-50%,-50%) scale(" + mix(0.7, 1, k) + ")";
      }
      goals.forEach(g => { g.style.opacity = step(t, 1.1, 0.5); });
      bottom.style.opacity = step(t, 1.8, 0.6);
      fade.style.opacity = look.ending === "fade" ? step(t, length - 0.6, 0.6) : 0;
    };
    return root;
  }

  // Each kind of scene: how it is built, drawn at a moment, and how long it lasts.
  const KINDS = {
    thumbnail: {
      build: (scene, look, facts, assets) => (THUMBNAILS[look.design] || THUMBNAILS.floodlights)(scene, look, facts, assets),
      at: () => {},
      length: () => 0,
    },
    intro: {
      build: (scene, look, facts, assets) => (INTROS[look.scene] || INTROS.vs)(scene, look, facts, assets),
      at: (scene, t) => scene.draw(t),
      length: scene => scene.look.length,
    },
    outro: {
      build: outro,
      at: (scene, t) => scene.draw(t),
      length: scene => scene.look.length,
    },
  };

  // ---- the stage ----------------------------------------------------------

  function waitForFonts() {
    return Promise.all(FONTS.map(k => document.fonts.load('40px "td-' + k + '"').catch(() => [])))
      .then(() => document.fonts.ready);
  }

  // Every picture decoded; one that won't load becomes the stadium (or, for a crest, a shield).
  function waitForPictures(root) {
    return Promise.all(Array.prototype.map.call(root.querySelectorAll("img"), img =>
      img.decode().catch(() => img.tdBroken && img.tdBroken())));
  }

  class Stage {
    constructor(el) {
      this.holder = h("div", "td-holder");
      this.el = h("div", "td-stage");
      this.holder.appendChild(this.el);
      el.appendChild(this.holder);
      this.scale = 1;
      this.scene = null;
      this.shown = 0;
      this.dragCb = null;
      this.fit();
      window.addEventListener("resize", () => this.fit());
      this.el.addEventListener("pointerdown", e => this.grab(e));
    }

    fit() {
      const scale = this.holder.clientWidth / W;
      if (!scale) return;
      this.scale = scale;
      this.el.style.transform = "scale(" + scale + ")";
      this.holder.style.height = H * scale + "px";
    }

    async show(kind, look, facts, assets, opts) {
      const shown = ++this.shown, what = KINDS[kind];
      assets = Object.assign({crests: {}}, assets || {});
      assets.crests = Object.assign({home: null, away: null}, assets.crests || {});
      // A video background is laid under the stage (by ffmpeg, or the Editor's <video>), so nothing is drawn behind.
      const backdrop = !!(opts && opts.backdrop);
      const transparent = !backdrop && (!!(opts && opts.transparent) || !!assets.video);
      const scene = {kind: what, look: look, facts: facts, assets: assets, transparent: transparent, backdrop: backdrop,
                     fits: [], rows: [], shields: [], pictures: [], hits: {}, after: [], back: null, behind: null};
      scene.root = what.build(scene, look, facts, assets);
      scene.root.style.visibility = "hidden";          // drawn out of sight until its words are fitted
      this.el.appendChild(scene.root);
      this.fit();
      await waitForFonts();
      await waitForPictures(scene.root);
      if (shown !== this.shown) { scene.root.remove(); return; }       // a newer scene took its place
      scene.fits.forEach(f => fitText(f.el, f.size, f.lines, f.height));
      scene.rows.forEach(fitBubbles);
      scene.shields.forEach(fitShield);
      scene.after.forEach(f => f());
      if (backdrop) this.behindOnly(scene);
      if (assets.video) scene.videoFrom = assets.video.currentTime || 0;
      if (this.scene) this.scene.root.remove();
      this.scene = scene;
      this.el.classList.toggle("td-transparent", transparent);
      this.at(0);
      scene.root.style.visibility = "";
    }

    at(t) {
      if (!this.scene) return;
      this.scene.kind.at(this.scene, t);
      // Put back in place so the whole stage is painted afresh. Repainting only what
      // changed draws soft shadows a shade differently at its edges, so the same
      // moment would come out a little different depending on the moment before.
      this.el.appendChild(this.scene.root);
      seek(this.scene, t);
    }

    length() {
      return this.scene ? this.scene.kind.length(this.scene) : 0;
    }

    // Only the still behind the scene is drawn, so the export can draw it once and lay
    // the scene, drawn see-through, over it. A still that pushes in reaches past the
    // stage's edges, so it is drawn whole: shrunk to fit, from the stage's top left.
    behindOnly(scene) {
      const back = scene.back, root = scene.root;
      Array.prototype.forEach.call(root.children, k => {
        if (!back || back.layers.indexOf(k) < 0) k.style.display = "none";
      });
      if (!back) return;
      const stage = this.el.getBoundingClientRect(), box = back.layers[0].getBoundingClientRect();
      const left = (box.left - stage.left) / this.scale, top = (box.top - stage.top) / this.scale;
      const width = box.width / this.scale, height = box.height / this.scale;
      const moves = back.push[0] !== back.push[1];
      const shrink = moves ? Math.min(W / width, H / height) : 1;
      const offset = moves ? [-left * shrink, -top * shrink] : [0, 0];
      if (moves) {
        root.style.overflow = "visible";
        root.style.transformOrigin = "0 0";
        root.style.transform = "translate(" + offset[0] + "px," + offset[1] + "px) scale(" + shrink + ")";
      }
      scene.behind = {left: left, top: top, width: width, height: height, shrink: shrink, offset: offset,
                      origin: [left + width * back.origin[0] / 100, top + height * back.origin[1] / 100],
                      push: back.push.slice(), secs: back.secs};
    }

    // Where the still behind the scene was drawn by show(..., {backdrop: true}), in stage px:
    // its box (left, top, width, height) is drawn at `offset` + `shrink` times itself, and it
    // pushes in about `origin` from push[0] to push[1] times its size evenly over `secs`.
    // Null when nothing is drawn behind (a video goes there, or the scene covers it all).
    backdrop() {
      return (this.scene && this.scene.behind) || null;
    }

    // cb(which, x, y) once a picture has been dragged: which design's picture, and
    // its new focal point in percent.
    onPictureDrag(cb) {
      this.dragCb = cb;
    }

    grab(e) {
      if (!this.dragCb || !this.scene || e.button !== 0) return;
      if (e.target.closest && e.target.closest("[data-text],.td-crest")) return;
      const box = this.el.getBoundingClientRect();
      const x = (e.clientX - box.left) / this.scale, y = (e.clientY - box.top) / this.scale;
      const pic = this.scene.pictures.filter(p => this.scene.hits[p.which] && this.scene.hits[p.which](x, y))[0];
      if (!pic) return;
      const img = pic.img, start = {x: e.clientX, y: e.clientY, at: Object.assign({}, pic.look)};
      // How far the picture can travel each way: what is left over once it covers its box, zoomed.
      const cover = Math.max(img.offsetWidth / (img.naturalWidth || 1), img.offsetHeight / (img.naturalHeight || 1));
      const roomX = img.naturalWidth * cover * pic.look.zoom - img.offsetWidth;
      const roomY = img.naturalHeight * cover * pic.look.zoom - img.offsetHeight;
      let moved = false;
      const move = ev => {
        const dx = (ev.clientX - start.x) / this.scale, dy = (ev.clientY - start.y) / this.scale;
        if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
        const clamp = v => Math.round(Math.min(100, Math.max(0, v)) * 10) / 10;
        if (roomX > 1) pic.look.x = clamp(start.at.x - dx / roomX * 100);
        if (roomY > 1) pic.look.y = clamp(start.at.y - dy / roomY * 100);
        place(img, pic.look);
      };
      const drop = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", drop);
        window.removeEventListener("pointercancel", drop);
        if (!moved) return;
        // The click that ends a drag doesn't also count as a click on the preview.
        const swallow = ev => ev.stopPropagation();
        window.addEventListener("click", swallow, true);
        setTimeout(() => window.removeEventListener("click", swallow, true), 0);
        this.dragCb(pic.which, pic.look.x, pic.look.y);
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", drop);
      window.addEventListener("pointercancel", drop);     // the system took the pointer: keep where it got to
      e.preventDefault();
    }
  }

  window.TDScenes = {
    mount: el => new Stage(el)
  };
})();
