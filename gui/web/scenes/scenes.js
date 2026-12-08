/* The scenes TraceDown draws over a game: for now the thumbnail's three designs
   (the intro and outro join them later). Everything is drawn on a fixed 1920x1080
   stage scaled to fit, so the Editor's preview (WebKit) and the saved picture
   (Chromium) come out the same. Any motion is worked out from the time alone, with
   no CSS animations, so a moment can be drawn exactly, however it was reached.

   TDScenes.mount(el) -> stage
     stage.fit()                                   scale the stage to el's width
     stage.show(kind, look, facts, assets, opts)   draw a scene; resolves once fonts and pictures are in
     stage.at(t)                                   draw the moment t seconds in (the thumbnail has none)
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
  const inks = {};

  // Where a font's letters sit in a line box one font-size tall: how far to move the
  // words down so their capitals (baseline to cap height) are in the middle, and the
  // space either side of the words' own ink. Kept per font, size and words.
  const finite = (n) => (Number.isFinite(n) ? n : 0);     // old WebKit may not measure these
  function ink(key, size, words) {
    const id = key + "/" + size + "/" + words;
    if (!inks[id]) {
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
    lines = lines || 1;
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

  // A pattern laid over a colour, as CSS background layers ("" for plain).
  function pattern(kind, ink, dotInk, dots) {
    const zig = (angle, at) => "linear-gradient(" + angle + "deg," + ink + " 25%,transparent 25%) " + at + "/76.8px 76.8px";
    return ({
      lines: "repeating-linear-gradient(100deg," + ink + " 0 19.2px,transparent 19.2px 57.6px)",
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

  function shield(scene, color, code) {
    const s = svg("svg", {"class": "td-shield", viewBox: "0 0 100 120", preserveAspectRatio: "xMidYMid meet"});
    s.appendChild(svg("path", {d: SHIELD, fill: color, stroke: "#fff", "stroke-width": 5}));
    const text = svg("text", {x: 50, y: 74, "text-anchor": "middle", fill: "#fff"});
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

  // Each kind of scene: how it is built, drawn at a moment, and how long it lasts.
  const KINDS = {
    thumbnail: {
      build: (scene, look, facts, assets) => (THUMBNAILS[look.design] || THUMBNAILS.floodlights)(scene, look, facts, assets),
      at: () => {},
      length: () => 0,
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
      const scene = {kind: what, fits: [], rows: [], shields: [], pictures: [], hits: {}};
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
      if (this.scene) this.scene.root.remove();
      this.scene = scene;
      this.el.classList.toggle("td-transparent", !!(opts && opts.transparent));
      scene.root.style.visibility = "";
    }

    at(t) {
      if (this.scene) this.scene.kind.at(this.scene, t);
    }

    length() {
      return this.scene ? this.scene.kind.length(this.scene) : 0;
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
        if (!moved) return;
        // The click that ends a drag doesn't also count as a click on the preview.
        const swallow = ev => ev.stopPropagation();
        window.addEventListener("click", swallow, true);
        setTimeout(() => window.removeEventListener("click", swallow, true), 0);
        this.dragCb(pic.which, pic.look.x, pic.look.y);
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", drop);
      e.preventDefault();
    }
  }

  window.TDScenes = {
    mount: el => new Stage(el)
  };
})();
