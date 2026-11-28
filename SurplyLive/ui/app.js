// SurplyLive control window: shows the app's state and sends your clicks to it.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let S = null;            // latest state from the app
  let busy = false;

  // ---- talking to the app ------------------------------------------------
  function press(url) { return fetch(url).then(soon).catch(() => {}); }
  function post(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-SurplyLive": "1" },
      body: JSON.stringify(body || {}),
    }).then(soon).catch(() => {});
  }
  function soon() { setTimeout(refresh, 120); }

  async function refresh() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch("/api/state", { cache: "no-store" });
      S = await r.json();
      $("offline").hidden = true;
      render();
    } catch (e) {
      $("offline").hidden = false;
    } finally {
      busy = false;
    }
  }

  // ---- icons ---------------------------------------------------------------
  const ICON = {
    slides: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/>',
    brb: '<path d="M9 6v12M15 6v12"/>',
    keyword: '<path d="M5 6h14M12 6v13M9 19h6"/>',
    confetti: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M18 6l-2.5 2.5M8.5 15.5L6 18"/>',
    poll: '<path d="M5 20V11M12 20V5M19 20v-6"/>',
    countdown: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M10 2h4"/>',
    logo: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="6" y="7" width="5" height="5" rx="1"/>',
    glow: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    other: '<path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  };
  const svg = (name) => '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + (ICON[name] || ICON.other) + "</svg>";

  const GROUPS = [
    ["Scenes", ["slides", "brb"]],
    ["Moments", ["keyword", "confetti", "poll"]],
    ["Overlays", ["countdown", "logo", "glow"]],
  ];
  const KIND = { slides: "Scene", brb: "Scene", keyword: "Plays once", confetti: "Plays once",
                 poll: "Chat answers", logo: "Overlay", glow: "Overlay" };
  const PRESETS = [3, 5, 10, 15];

  // ---- building the parts that depend on the effect list ----------------------
  let builtFor = "";
  function buildEffects() {
    const names = S.effects.map((e) => e.name);
    const key = names.join(",");
    if (key === builtFor) return;
    builtFor = key;
    const known = new Set(GROUPS.flatMap((g) => g[1]));
    const groups = GROUPS.map(([n, list]) => [n, list.filter((x) => names.includes(x))]);
    const extra = names.filter((x) => !known.has(x));
    if (extra.length) groups.push(["More", extra]);
    const box = $("groups");
    box.textContent = "";
    for (const [title, list] of groups) {
      if (!list.length) continue;
      const g = document.createElement("div");
      const h = document.createElement("div");
      h.className = "group-name";
      h.textContent = title.toUpperCase();
      const grid = document.createElement("div");
      grid.className = "grid";
      for (const name of list) {
        const fx = S.effects.find((e) => e.name === name);
        const b = document.createElement("button");
        b.className = "tile";
        b.id = "fx-" + name;
        b.setAttribute("aria-pressed", "false");
        b.innerHTML = '<span class="ic">' + svg(name) + '</span><span class="txt"><span class="t"></span><span class="s"></span></span>';
        b.querySelector(".t").textContent = fx.title;
        b.addEventListener("click", () => clickEffect(name));
        grid.appendChild(b);
      }
      g.append(h, grid);
      box.appendChild(g);
    }
  }

  function clickEffect(name) {
    const fx = S && S.effects.find((e) => e.name === name);
    if (name === "countdown" && fx && !fx.on) {
      press("/effect/countdown?minutes=" + encodeURIComponent(S.timerMinutes));
    } else {
      press("/effect/" + encodeURIComponent(name));
    }
  }

  // ---- drawing the state -----------------------------------------------------
  let coloursSet = false;
  function render() {
    if (!coloursSet && S.colours) {
      const r = document.documentElement.style;
      if (S.colours.accent) r.setProperty("--accent", S.colours.accent);
      if (S.colours.primary) r.setProperty("--marine", S.colours.primary);
      if (S.colours.deep) r.setProperty("--deep", S.colours.deep);
      coloursSet = true;
    }

    // Title bar and transport
    const live = S.live;
    $("statusPill").className = "pill " + (live ? "live" : "off");
    $("statusText").textContent = live ? "LIVE · OBS Virtual Camera" : "OFF AIR · Preview only";
    $("perf").textContent = S.fps.toFixed(1) + " fps · " + S.ms.toFixed(1) + " ms";
    $("liveBtn").classList.toggle("is-live", live);
    $("liveLabel").textContent = live ? "Stop output" : "Go live";
    $("previewTag").style.opacity = live ? 0 : 1;
    $("previewTag").textContent = "PREVIEW · " + S.output.width + " × " + S.output.height;

    const banner = $("banner");
    banner.hidden = !S.problems.length;
    banner.textContent = S.problems.join("\n");

    fillSelect($("cameraSel"), S.cameras, S.camera, "No camera found");

    // Effects
    buildEffects();
    for (const fx of S.effects) {
      const b = $("fx-" + fx.name);
      if (!b) continue;
      b.setAttribute("aria-pressed", fx.on ? "true" : "false");
      const sub = fx.on ? "On" : fx.name === "countdown" ? S.timerMinutes + " min" : (KIND[fx.name] || (fx.kind === "toggle" ? "On / off" : "Plays once"));
      b.querySelector(".s").textContent = sub;
    }
    renderPresets();
    renderSlides();
    renderPoll();

    // Status bar
    const chat = S.chat;
    const reading = chat === "reading the chat";
    $("chatFoot").className = "foot-item " + (reading ? "ok" : chat ? "warn" : "");
    $("chatFootText").textContent = "Zoom chat: " + (chat || "off");
    const link = $("deckLink");
    link.href = "http://127.0.0.1:" + S.port + "/";
    link.textContent = "127.0.0.1:" + S.port;
    $("camFoot").textContent = S.camera ? "Camera: " + S.camera + (S.cameraSize ? " · " + S.cameraSize : "") : "";
    $("versionFoot").textContent = "SurplyLive " + S.version;
  }

  function fillSelect(sel, items, current, emptyText) {
    if (document.activeElement === sel) return;       // don't change it while you're choosing
    const key = items.join("\n") + "|" + current;
    if (sel.dataset.key === key) return;
    sel.dataset.key = key;
    sel.textContent = "";
    if (!items.length) {
      const o = new Option(emptyText, "");
      o.disabled = true;
      sel.add(o);
    }
    for (const name of items) sel.add(new Option(name, name, false, name === current));
    if (current && items.includes(current)) sel.value = current;
  }

  function renderPresets() {
    const row = $("presets");
    const minutes = Number(S.timerMinutes);
    const list = PRESETS.includes(minutes) ? PRESETS : PRESETS.concat([minutes]).sort((a, b) => a - b);
    const key = list.join(",") + "|" + minutes;
    if (row.dataset.key === key) return;
    row.dataset.key = key;
    row.textContent = "";
    for (const m of list) {
      const b = document.createElement("button");
      b.className = "preset";
      b.textContent = m + " min";
      b.setAttribute("aria-pressed", m === minutes ? "true" : "false");
      b.addEventListener("click", () => post("/api/timer", { minutes: m }));
      row.appendChild(b);
    }
  }

  let thumbsKey = "";
  function renderSlides() {
    const sl = S.slides;
    $("slidesPanel").hidden = !sl;
    if (!sl) return;
    fillSelect($("deckSel"), sl.decks, sl.deck, "No decks in the slides folder");
    $("slideCount").textContent = sl.count ? (sl.index + 1) + " / " + sl.count : "– / –";
    $("prevBtn").disabled = !sl.count || sl.index <= 0;
    $("nextBtn").disabled = !sl.count || sl.index >= sl.count - 1;
    const msg = sl.count ? "" : sl.message;
    $("slidesMsg").hidden = !msg;
    $("slidesMsgText").textContent = msg === "No slides yet" || /No slides yet/.test(msg)
      ? "No slides yet. Export your deck as PDF and put it in the slides folder." : msg;

    for (const k of ["orientation", "animation"]) {
      const seg = $(k === "orientation" ? "shapeSeg" : "animSeg");
      for (const b of seg.querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.value === sl[k] ? "true" : "false");
    }
    for (const b of document.querySelectorAll(".switch")) b.setAttribute("aria-checked", sl[b.dataset.key] ? "true" : "false");

    // Thumbnails: rebuild when the deck changes, fill in pictures as they become ready.
    const box = $("thumbs");
    const key = sl.deck + "|" + sl.count;
    if (key !== thumbsKey) {
      thumbsKey = key;
      box.textContent = "";
      for (let i = 0; i < sl.count; i++) {
        const b = document.createElement("button");
        b.className = "thumb";
        b.setAttribute("aria-label", "Slide " + (i + 1));
        b.innerHTML = '<img alt="" hidden><span class="n"></span>';
        b.querySelector(".n").textContent = i + 1;
        b.querySelector("img").addEventListener("load", (ev) => { ev.target.hidden = false; });
        b.addEventListener("click", () => press("/effect/slides/go?n=" + (i + 1)));
        box.appendChild(b);
      }
    }
    box.querySelectorAll(".thumb").forEach((b, i) => {
      b.classList.toggle("current", i === sl.index);
      const img = b.querySelector("img");
      if (img.hidden && !img.dataset.asked && i < sl.ready + 2) {
        img.dataset.asked = "1";
        img.src = "/api/slides/thumb?i=" + i + "&d=" + encodeURIComponent(sl.deck || "") + "&r=" + sl.ready;
        img.addEventListener("error", () => { setTimeout(() => { delete img.dataset.asked; }, 1500); }, { once: true });
      }
    });
    const cur = box.children[sl.index];
    if (cur && box.dataset.index !== String(sl.index)) {
      box.dataset.index = String(sl.index);
      cur.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }

  function renderPoll() {
    const p = S.poll;
    $("pollCard").hidden = !(p && p.on);
    if (!p || !p.on) return;
    $("pollQ").textContent = p.question;
    const total = p.yes + p.no;
    const pct = (n) => (total ? Math.round((n / total) * 100) : 0);
    $("yesTxt").textContent = p.yes + " · " + pct(p.yes) + "%";
    $("noTxt").textContent = p.no + " · " + pct(p.no) + "%";
    $("yesBar").style.width = pct(p.yes) + "%";
    $("noBar").style.width = pct(p.no) + "%";
    const reading = S.chat === "reading the chat";
    $("chatState").className = "chat-state " + (reading ? "ok" : "warn");
    $("chatText").textContent = reading ? "Reading Zoom chat" : (S.chat ? "Zoom chat: " + S.chat : "Chat reader off");
  }

  // ---- wiring the controls ---------------------------------------------------
  $("liveBtn").addEventListener("click", () => post("/api/live", { on: !(S && S.wantLive) }));
  $("cameraSel").addEventListener("change", (e) => post("/api/camera", { name: e.target.value }));
  $("cameraSel").addEventListener("focus", () => post("/api/cameras/refresh"));
  $("deckSel").addEventListener("change", (e) => post("/api/slides/option", { key: "deck", value: e.target.value }));
  $("deckSel").addEventListener("focus", () => press("/effect/slides/rescan"));
  $("prevBtn").addEventListener("click", () => press("/effect/slides/prev"));
  $("nextBtn").addEventListener("click", () => press("/effect/slides/next"));
  $("clearBtn").addEventListener("click", () => press("/clear"));
  $("pollNext").addEventListener("click", () => press("/effect/poll/next"));
  $("pollReset").addEventListener("click", () => press("/effect/poll/reset"));
  for (const [segId, key] of [["shapeSeg", "orientation"], ["animSeg", "animation"]]) {
    $(segId).addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (b) post("/api/slides/option", { key: key, value: b.dataset.value });
    });
  }
  for (const b of document.querySelectorAll(".switch")) {
    b.addEventListener("click", () => {
      const on = b.getAttribute("aria-checked") !== "true";
      b.setAttribute("aria-checked", on ? "true" : "false");
      post("/api/slides/option", { key: b.dataset.key, value: on ? "true" : "false" });
    });
  }
  for (const b of document.querySelectorAll("[data-open]")) {
    b.addEventListener("click", () => { closeMenu(); post("/api/open", { what: b.dataset.open }); });
  }

  // Settings menu
  const menu = $("menu");
  const menuBtn = $("menuBtn");
  function closeMenu() { menu.hidden = true; menuBtn.setAttribute("aria-expanded", "false"); }
  menuBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    menu.hidden = !menu.hidden;
    menuBtn.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
  });
  document.addEventListener("click", (e) => { if (!menu.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });

  // Live preview: reconnect if the stream drops.
  const preview = $("preview");
  preview.addEventListener("error", () => {
    setTimeout(() => { preview.src = "/api/preview.mjpg?t=" + Date.now(); }, 1000);
  });

  refresh();
  setInterval(refresh, 400);
})();
