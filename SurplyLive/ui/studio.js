// SurplyLive: the Edit and Show screens. Reads the app's state twice a second and sends your
// clicks to it. Your session (timeline) is edited here and saved by itself.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clone = (o) => JSON.parse(JSON.stringify(o));
  let S = null;                   // the latest state from the app
  let T = null;                   // the session being edited (a copy of the current timeline)
  let sel = -1;                   // the selected cue
  let dirty = false, saveTimer = null, saving = false, saveError = "";
  let mode = "edit";
  let panel = null;               // open side panel: add, library, assets, notes
  let zoom = 34;                  // pixels per minute on the cue strip
  let busy = false;
  const store = { get(k, d) { try { const v = localStorage.getItem("sl." + k); return v == null ? d : v; } catch (e) { return d; } },
                  set(k, v) { try { localStorage.setItem("sl." + k, v); } catch (e) { /* private mode */ } } };

  // ---------------------------------------------------------------- talking to the app
  function press(url) { return fetch(url).then(soon).catch(() => {}); }
  async function post(path, body) {
    try {
      const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" }, body: JSON.stringify(body || {}) });
      const j = await r.json().catch(() => ({}));
      soon();
      return j;
    } catch (e) { return { ok: false, error: "Could not reach SurplyLive." }; }
  }
  function soon() { setTimeout(refresh, 150); }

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
    } finally { busy = false; }
  }

  // ---------------------------------------------------------------- what kinds of cues there are
  const ICONS = {
    choice: '<path d="M5 20V11M12 20V5M19 20v-6"/>',
    poll: '<path d="M4 7h7M4 12h11M4 17h5"/><circle cx="18" cy="7" r="2"/><circle cx="20" cy="17" r="2"/>',
    quiz: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.3M12 17v.01"/>',
    rating: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
    map: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
    words: '<path d="M7 18a4 4 0 0 1-.6-8 6 6 0 0 1 11.5 1.6A3.3 3.3 0 0 1 17.5 18z"/>',
    guess: '<path d="M10 4v16M14 4v16M4 10h16M4 14h16"/>',
    wheel: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M12 3v7M12 14v7M3 12h7M14 12h7M5.6 5.6l5 5M13.4 13.4l5 5M18.4 5.6l-5 5M10.6 13.4l-5 5"/>',
    slides: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 9"/>',
    preshow: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 1.5M9 2h6"/>',
    brb: '<path d="M9 6v12M15 6v12"/>',
    countdown: '<path d="M6 2h12M6 22h12M7 2c0 5 10 5 10 10S7 17 7 22M17 2c0 5-10 5-10 10s10 5 10 10"/>',
    logo: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    people: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.8 14.2c2.3.1 4 1.6 4.6 4.3"/>',
    me: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4.5 4-7 8-7s7 2.5 8 7"/>',
  };
  const svg = (name, size) => '<svg aria-hidden="true" width="' + (size || 22) + '" height="' + (size || 22) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || ICONS.me) + "</svg>";
  const TYPES = {
    choice: { label: "Poll", colour: "#3FE0D0", min: 3 },
    poll: { label: "Yes / No", colour: "#4BD38A", min: 3 },
    quiz: { label: "Quiz", colour: "#F5A142", min: 4 },
    rating: { label: "Rating", colour: "#FFC861", min: 3 },
    map: { label: "Map", colour: "#7BE08A", min: 3 },
    words: { label: "Word cloud", colour: "#B79CED", min: 3 },
    guess: { label: "Guess the number", colour: "#FFD27A", min: 4 },
    wheel: { label: "Spin wheel", colour: "#F5A55A", min: 2 },
    slides: { label: "Slides", colour: "#6FA8DC", min: 10 },
    preshow: { label: "Pre-show", colour: "#8FB3D9", min: 5 },
    brb: { label: "Back soon", colour: "#9BB0C6", min: 5 },
    countdown: { label: "Countdown", colour: "#E9C46A", min: 5 },
    logo: { label: "Logo", colour: "#9BB0C6", min: 3 },
    people: { label: "People count", colour: "#9BB0C6", min: 3 },
    me: { label: "Just me", colour: "#9BB0C6", min: 3 },
  };
  const OVERLAYS = ["logo", "people", "countdown"];
  const mainOf = (sc) => { const show = (sc && sc.show) || []; return show.find((n) => !OVERLAYS.includes(n)) || show[0] || "me"; };
  const typeOf = (sc) => TYPES[mainOf(sc)] || TYPES.me;
  const has = (name) => S && S.effects && S.effects.some((e) => e.name === name);

  function subtitle(sc) {
    const m = mainOf(sc);
    if (m === "choice") return (sc.choice && sc.choice.question) || "Your question";
    if (m === "poll") return (sc.poll && sc.poll.question) || "Next question from Settings";
    if (m === "words") return (sc.words && sc.words.question) || "Current question";
    if (m === "wheel") return (sc.wheel && sc.wheel.question) || "Who's next?";
    if (m === "rating") return (sc.rating && sc.rating.question) || "Current question";
    if (m === "map") return ({ europe: "Europe", world: "World", netherlands: "Netherlands" }[(sc.map || {}).area]) || "Where are you?";
    if (m === "slides") return ((sc.slides || {}).deck || "Current deck") + " · slide " + ((sc.slides || {}).slide || 1);
    if (m === "quiz") { const n = (sc.quiz || {}).n; const q = S && S.quiz && S.quiz.questions; return n && q ? q[n - 1] || "" : "Current question"; }
    if (m === "guess") { const n = (sc.guess || {}).n; const q = S && S.guess && S.guess.questions; return n && q ? q[n - 1] || "" : "Current question"; }
    if (m === "preshow") return (sc.preshow && (sc.preshow.event || (sc.preshow.at ? "Starts " + sc.preshow.at : ""))) || "Countdown to the start";
    if (m === "brb") return sc.show.includes("countdown") ? "Break with countdown" : "Back in a moment";
    return sc.show.length ? sc.show.map((n) => (TYPES[n] || {}).label || n).join(" + ") : "Only your camera";
  }

  // ---------------------------------------------------------------- time helpers
  const mmss = (sec) => { sec = Math.max(0, Math.round(sec)); const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0"); };
  const hhmm = (ts) => { const d = new Date(ts * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
  const minutesText = (m) => (Math.round(m * 10) / 10) + " min";
  function startClock() {
    if (!T || !T.start) return null;
    const [h, m] = T.start.split(":").map(Number);
    const d = new Date(); d.setHours(h, m, 0, 0); return d.getTime() / 1000;
  }
  const atText = (offsetMin) => { const sc = startClock(); return sc ? hhmm(sc + offsetMin * 60) : mmss(offsetMin * 60); };

  // ---------------------------------------------------------------- the session (timeline) being edited
  function syncTimeline() {
    if (!S || !S.timeline) return;
    const remote = { name: S.timeline.name, length: S.timeline.length || 0, start: S.timeline.start || "", scenes: S.timeline.scenes || [] };
    if (dirty || saving) return;
    if (!T || JSON.stringify(stripLocal(T)) !== JSON.stringify(remote)) {
      const sameSession = T && T.name === remote.name;
      T = clone(remote);
      T._old = T.name;
      if (!sameSession) sel = T.scenes.length ? 0 : -1;
      if (sel >= T.scenes.length) sel = T.scenes.length - 1;
      inspectorKey = "";
    }
  }
  const stripLocal = (t) => ({ name: t.name, length: t.length || 0, start: t.start || "", scenes: t.scenes });

  function changed(rerenderInspector) {
    dirty = true;
    $("saved").classList.add("busy");
    $("savedText").textContent = "Saving…";
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 600);
    renderCues(true);
    if (rerenderInspector) { inspectorKey = ""; renderInspector(); }
  }
  async function save() {
    if (!T) return;
    saving = true;
    const old = T._old || T.name;
    const j = await post("/api/timeline/save", { timeline: stripLocal(T), oldName: old });
    saving = false;
    if (j.ok) { dirty = false; saveError = ""; T._old = T.name; $("saved").classList.remove("busy"); $("savedText").textContent = "Saved"; }
    else { saveError = j.error || "Not saved"; $("savedText").textContent = saveError; }
  }

  function newScene(kind) {
    const min = (TYPES[kind] || TYPES.me).min;
    const base = { name: (TYPES[kind] || TYPES.me).label, show: kind === "me" ? [] : [kind], fire: [], minutes: min, auto: false, notes: "" };
    if (kind === "choice") base.choice = { question: "", options: ["Option 1", "Option 2", "Option 3"], multi: false };
    if (kind === "poll") base.poll = { question: "", style: "" };
    if (kind === "map") base.map = { area: (S && S.map && S.map.area) || "" };
    if (kind === "slides") base.slides = { deck: (S && S.slides && S.slides.deck) || "", slide: 1 };
    if (kind === "break") { base.name = "Break"; base.show = ["brb", "countdown"]; base.countdown = { minutes: 5 }; base.minutes = 5; }
    if (kind === "preshow") base.preshow = { minutes: 5, at: T && T.start ? T.start : "" };
    return base;
  }
  function addCue(kind) {
    if (!T) return;
    const at = sel >= 0 ? sel + 1 : T.scenes.length;
    T.scenes.splice(at, 0, newScene(kind));
    sel = at;
    changed(true);
    showInspector(true);
  }

  // ---------------------------------------------------------------- render
  function render() {
    if (!S) return;
    syncTimeline();
    renderTop();
    if (mode === "edit") { renderEdit(); } else { renderShow(); }
    renderDrawer();
    renderHealth();
  }

  function renderTop() {
    $("sessionName").textContent = (T && T.name) || "Session";
    const live = !!S.live;
    $("airBtn").classList.toggle("on", live);
    $("airText").textContent = live ? "LIVE" : "OFF AIR";
    const run = S.run || {};
    $("elapsed").textContent = run.running ? mmss(run.elapsed || 0) + " elapsed" : "Not started";
    const p = S.participants || {};
    $("audText").textContent = "Audience: " + (p.now == null ? "–" : p.now);
    const problems = S.problems || [];
    const camOk = !!S.cameraSize;
    $("camChip").querySelector(".dot").className = "dot " + (camOk ? "ok" : "bad");
    $("camText").textContent = "Camera: " + (camOk ? "Healthy" : "No picture");
    $("outChip").querySelector(".dot").className = "dot " + (live ? "ok" : "");
    $("outText").textContent = "Output: " + (live ? "Live" : "Off air");
    const feed = (S.chatFeed || []).filter((m) => !m.history);
    $("chatBtnText").textContent = "Chat · " + feed.length;
    const reading = (S.chat || "").startsWith("reading");
    $("chatBtnDot").className = "dot " + (reading ? "ok" : "warn");
    $("chatBtn").title = reading ? S.chat : "Chat not connected: " + (S.chat || "the chat reader is off");
    $("healthText").textContent = "System · " + (problems.length ? problems.length + " to check" : "Healthy");
    $("healthDot").className = "dot " + (problems.length ? "warn" : "ok");
    const pb = $("problemBanner");
    pb.hidden = !problems.length || mode !== "show";
    pb.textContent = problems.length ? problems[0] : "";
  }

  // ---------------------------------------------------------------- EDIT: cue strip
  let cuesKey = "";
  function renderEdit() {
    renderCues(false);
    renderInspector();
    renderSide(false);
    renderBottom();
    const live = !!S.live;
    $("stageTag").textContent = live ? "LIVE · what your audience sees" : "Preview";
    $("stageTag").classList.toggle("live", live);
  }

  function renderCues(force) {
    if (!T) return;
    const key = JSON.stringify([T.scenes, T.length, T.start, sel, zoom, S && S.timeline && S.timeline.index, !!(S && S.live)]);
    if (!force && key === cuesKey) return;
    cuesKey = key;
    const track = $("track"), ruler = $("ruler");
    track.textContent = ""; ruler.textContent = "";
    const total = T.scenes.reduce((a, s) => a + (+s.minutes || 0), 0);
    const length = +T.length || 0;
    const span = Math.max(total, length, 5);
    let t = 0;
    T.scenes.forEach((sc, i) => {
      const ty = typeOf(sc);
      const b = document.createElement("button");
      b.className = "cue" + (i === sel ? " sel" : "") + (S && S.timeline && S.timeline.index === i && S.live ? " now" : "");
      b.style.setProperty("--c", ty.colour);
      b.style.width = Math.max(190, (+sc.minutes || 1) * zoom + 14) + "px";
      b.draggable = true;
      b.dataset.i = i;
      b.innerHTML = '<span class="ic">' + svg(mainOf(sc), 24) + '</span><span class="tx"><span class="n">' + (i + 1) + " · " + esc(atText(t)) +
        '</span><span class="t">' + esc(sc.name || ty.label) + '</span><span class="s">' + esc(subtitle(sc)) + '</span><span class="d">' + mmss((+sc.minutes || 0) * 60) +
        "</span></span>" + (sc.auto ? '<span class="auto" title="Moves on by itself">AUTO</span>' : "");
      b.addEventListener("click", () => { sel = i; inspectorKey = ""; showInspector(true); renderCues(true); renderInspector(); previewSelected(); });
      b.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", String(i)); b.classList.add("dragging"); });
      b.addEventListener("dragend", () => b.classList.remove("dragging"));
      b.addEventListener("dragover", (e) => { e.preventDefault(); b.classList.add("drop-before"); });
      b.addEventListener("dragleave", () => b.classList.remove("drop-before"));
      b.addEventListener("drop", (e) => {
        e.preventDefault(); b.classList.remove("drop-before");
        const from = +e.dataTransfer.getData("text/plain");
        if (Number.isNaN(from) || from === i) return;
        const [moved] = T.scenes.splice(from, 1);
        const to = from < i ? i - 1 : i;
        T.scenes.splice(to, 0, moved);
        sel = to; changed(true);
      });
      track.appendChild(b);
      t += +sc.minutes || 0;
    });
    if (length && length > total) {
      const sp = document.createElement("div");
      sp.className = "spare";
      sp.style.width = Math.max(110, (length - total) * zoom) + "px";
      sp.textContent = minutesText(length - total) + " to spare";
      track.appendChild(sp);
    }
    const add = document.createElement("button");
    add.className = "addcue"; add.textContent = "+"; add.title = "Add interaction";
    add.addEventListener("click", () => openPanel("add"));
    track.appendChild(add);
    // the ruler follows the cue widths
    let x = 0;
    const marks = [];
    T.scenes.forEach((sc) => { marks.push(x); x += Math.max(190, (+sc.minutes || 1) * zoom + 14) - 14; });
    let acc = 0;
    T.scenes.forEach((sc, i) => { const s = document.createElement("span"); s.style.left = (marks[i] + 18) + "px"; s.textContent = atText(acc); ruler.appendChild(s); acc += +sc.minutes || 0; });
    const endMark = document.createElement("span");
    endMark.style.left = (x + 18) + "px"; endMark.textContent = atText(total); ruler.appendChild(endMark);
    if (length && length > total) {
      const tg = document.createElement("span"); tg.className = "target";
      tg.style.left = (x + 38 + Math.max(110, (length - total) * zoom)) + "px"; tg.textContent = atText(length); ruler.appendChild(tg);
    }
    ruler.style.width = track.scrollWidth + "px";
    // budget
    const b = $("budget");
    if (length) {
      const diff = length - total;
      b.innerHTML = "Planned <b>" + esc(minutesText(total)) + "</b> of " + esc(minutesText(length)) +
        (diff >= 0 ? ' <span class="pill ok">' + esc(minutesText(diff)) + " to spare</span>" : ' <span class="pill over">' + esc(minutesText(-diff)) + " over</span>");
    } else {
      b.innerHTML = "Planned <b>" + esc(minutesText(total)) + '</b> <button class="pill gold" id="setLen">Set session length</button>';
      const sl = $("setLen"); if (sl) sl.addEventListener("click", () => openSessionDialog("length"));
    }
    $("cueTotal").textContent = "0:00 / " + mmss(Math.max(total, length) * 60);
    $("totalText").textContent = mmss(span * 60) + " total";
  }

  function previewSelected() {
    if (!T || sel < 0 || !S) return;
    if (S.live) return;                                  // live: selecting a cue does not change the picture
    post("/api/timeline/try", { scene: T.scenes[sel] });
  }

  // ---------------------------------------------------------------- EDIT: the inspector
  let inspectorKey = "";
  function showInspector(on) { $("inspector").hidden = !on || sel < 0; }
  function renderInspector() {
    if (!T || sel < 0 || sel >= T.scenes.length) { $("inspector").hidden = true; return; }
    const sc = T.scenes[sel];
    const key = sel + "|" + T.name;
    if (key === inspectorKey) return;
    inspectorKey = key;
    const m = mainOf(sc), ty = typeOf(sc);
    $("inIcon").innerHTML = svg(m, 24);
    $("inTitle").textContent = ty.label;
    const body = $("inBody");
    let h = "";
    h += field("Name", '<input id="fName" type="text" maxlength="60" value="' + esc(sc.name) + '">');
    let start = 0; for (let i = 0; i < sel; i++) start += +T.scenes[i].minutes || 0;
    h += '<div class="fld"><span>Time for this cue</span><div class="stepper"><button id="fMinus" aria-label="Less time">−</button><b id="fMin">' +
      mmss(sc.minutes * 60) + '</b><button id="fPlus" aria-label="More time">+</button></div><p class="hint">Starts at ' + esc(atText(start)) +
      ". The cues after it move along.</p></div>";
    h += field("Trigger timing", '<select id="fAuto"><option value="">On cue (manual)</option><option value="auto"' + (sc.auto ? " selected" : "") +
      ">Automatically when its time is up</option></select>");
    h += typeFields(sc, m);
    h += '<span class="fld-label">Also on screen</span><div class="overlays">' + OVERLAYS.filter(has).map((o) =>
      '<button class="toggle" data-ov="' + o + '" aria-pressed="' + (sc.show.includes(o) ? "true" : "false") + '">' + esc(TYPES[o].label) + "</button>").join("") + "</div>";
    if (has("highlight")) {
      h += field("Chat question on screen", '<select id="fQuestion"><option value="">Leave as it is</option><option value="latest"' + (sc.question === "latest" ? " selected" : "") +
        '>Show the latest question</option><option value="next"' + (sc.question === "next" ? " selected" : "") + '>Show the next selected message</option><option value="hide"' +
        (sc.question === "hide" ? " selected" : "") + ">Hide it</option></select>");
    }
    h += field("Notes for you", '<textarea id="fNotes" maxlength="1200" placeholder="Only you see these, in Show">' + esc(sc.notes || "") + "</textarea>");
    h += '<p class="info">' + (sc.auto ? "This cue moves on by itself after " + esc(mmss(sc.minutes * 60)) + "." : "This cue stays until you press Next.") + "</p>";
    h += '<div class="row-btns"><button id="fDup" class="btn2 small">Duplicate</button><button id="fDel" class="btn2 small">Delete cue</button>' +
      (sel > 0 ? '<button id="fLeft" class="btn2 small" aria-label="Move earlier">◀ Earlier</button>' : "") +
      (sel < T.scenes.length - 1 ? '<button id="fRight" class="btn2 small" aria-label="Move later">Later ▶</button>' : "") + "</div>";
    body.innerHTML = h;
    bindInspector(sc, m);
    $("inTest").hidden = !["choice", "poll", "quiz", "rating", "map", "words", "guess", "wheel"].includes(m);
  }
  const field = (label, control) => '<label class="fld"><span>' + esc(label) + "</span>" + control + "</label>";

  function typeFields(sc, m) {
    let h = "";
    if (m === "choice") {
      const c = sc.choice || (sc.choice = { question: "", options: [], multi: false });
      h += field("Question", '<textarea id="fQ" maxlength="200" placeholder="e.g. Hoe vond je de presentatie?">' + esc(c.question) + '</textarea><span class="count" id="fQc">' + c.question.length + " / 200</span>");
      h += '<span class="fld-label">Answer options</span><div id="optList">' + c.options.map((o, i) =>
        '<div class="opt-row"><span class="grip"><button data-up="' + i + '" aria-label="Up">▲</button><button data-down="' + i + '" aria-label="Down">▼</button></span>' +
        '<input type="text" maxlength="60" data-opt="' + i + '" value="' + esc(o) + '" aria-label="Option ' + (i + 1) + '">' +
        '<button class="del" data-del="' + i + '" aria-label="Remove option">' + trashIcon + "</button></div>").join("") + "</div>";
      if (c.options.length < 8) h += '<button id="addOpt" class="addopt">+ Add option</button>';
      h += '<span class="fld-label">Audience input</span><div class="seg wide teal" style="margin-bottom:16px"><button data-multi="0" aria-pressed="' + (!c.multi) +
        '">Single choice</button><button data-multi="1" aria-pressed="' + (!!c.multi) + '">Multiple choice</button></div>';
      h += '<p class="hint" style="margin-top:-8px;margin-bottom:14px">People type the number (1, 2…), the letter (A, B…) or the option itself.</p>';
    } else if (m === "poll") {
      const p = sc.poll || (sc.poll = { question: "", style: "" });
      const styles = (S.poll && S.poll.styles) || [];
      h += field("Question", '<input id="fQ" type="text" maxlength="200" placeholder="Empty: the next question from Settings" value="' + esc(p.question) + '">');
      h += field("Look", '<select id="fStyle"><option value="">As in Settings</option>' + styles.map((s) => '<option value="' + s.name + '"' + (p.style === s.name ? " selected" : "") + ">" + esc(s.title) + "</option>").join("") + "</select>");
    } else if (m === "quiz" || m === "guess") {
      const list = (S[m] && S[m].questions) || [];
      const n = (sc[m] || (sc[m] = { n: 0 })).n || 0;
      h += field("Question", '<select id="fN"><option value="0">Keep the current question</option>' + list.map((q, i) => '<option value="' + (i + 1) + '"' + (n === i + 1 ? " selected" : "") + ">" + (i + 1) + ". " + esc(q) + "</option>").join("") + "</select>");
      h += '<p class="hint" style="margin-top:-8px;margin-bottom:14px">The questions themselves are in Settings.</p>';
    } else if (m === "rating") {
      const r = sc.rating || (sc.rating = { question: "", again: false });
      h += field("Question", '<input id="fQ" type="text" maxlength="120" placeholder="Empty: keep the current question" value="' + esc(r.question) + '">');
      h += field("Compare", '<select id="fAgain"><option value="">First time</option><option value="again"' + (r.again ? " selected" : "") + ">Ask again and compare</option></select>");
    } else if (m === "words" || m === "wheel") {
      const w = sc[m] || (sc[m] = { question: "" });
      h += field("Question", '<input id="fQ" type="text" maxlength="120" placeholder="Empty: keep the current question" value="' + esc(w.question) + '">');
    } else if (m === "map") {
      const a = (sc.map || (sc.map = { area: "" })).area;
      h += field("Map", '<select id="fArea"><option value="">Keep the current map</option>' + [["europe", "Europe"], ["world", "World"], ["netherlands", "Netherlands"]].map(([v, t]) => '<option value="' + v + '"' + (a === v ? " selected" : "") + ">" + t + "</option>").join("") + "</select>");
    } else if (m === "slides") {
      const s = sc.slides || (sc.slides = { deck: "", slide: 1 });
      const decks = (S.slides && S.slides.decks) || [];
      h += field("Deck", '<select id="fDeck"><option value="">Current deck</option>' + decks.map((d) => '<option' + (s.deck === d ? " selected" : "") + ">" + esc(d) + "</option>").join("") + "</select>");
      h += field("Start at slide", '<input id="fSlide" type="number" min="1" max="9999" value="' + (s.slide || 1) + '">');
    } else if (m === "preshow") {
      const p = sc.preshow || (sc.preshow = {});
      h += field("Starts at", '<input id="fAt" type="time" value="' + esc(p.at || "") + '">');
      h += field("Event title", '<input id="fEvent" type="text" maxlength="60" value="' + esc(p.event || "") + '">');
      h += field("Tagline", '<input id="fTag" type="text" maxlength="90" value="' + esc(p.tagline || "") + '">');
    } else if (m === "brb" && sc.show.includes("countdown")) {
      const c = sc.countdown || (sc.countdown = { minutes: 5 });
      h += field("Countdown (minutes)", '<input id="fCd" type="number" min="0.5" max="180" step="0.5" value="' + c.minutes + '">');
    }
    return h;
  }
  const trashIcon = '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';

  function bindInspector(sc, m) {
    const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
    on("fName", "input", (e) => { sc.name = e.target.value; changed(false); });
    const step = (d) => { sc.minutes = Math.max(0.25, Math.min(240, Math.round((sc.minutes + d) * 4) / 4)); $("fMin").textContent = mmss(sc.minutes * 60); if (m === "brb" && sc.countdown) { /* keep */ } changed(false); };
    on("fMinus", "click", () => step(sc.minutes > 1 ? -0.5 : -0.25));
    on("fPlus", "click", () => step(sc.minutes >= 1 ? 0.5 : 0.25));
    on("fAuto", "change", (e) => { sc.auto = e.target.value === "auto"; changed(true); });
    on("fNotes", "input", (e) => { sc.notes = e.target.value; changed(false); });
    on("fQuestion", "change", (e) => { sc.question = e.target.value; changed(false); });
    on("fQ", "input", (e) => {
      const target = m === "choice" ? sc.choice : sc[m];
      target.question = e.target.value; if ($("fQc")) $("fQc").textContent = e.target.value.length + " / 200"; changed(false);
    });
    on("fStyle", "change", (e) => { sc.poll.style = e.target.value; changed(false); });
    on("fN", "change", (e) => { sc[m].n = +e.target.value; changed(false); });
    on("fAgain", "change", (e) => { sc.rating.again = e.target.value === "again"; changed(false); });
    on("fArea", "change", (e) => { sc.map.area = e.target.value; changed(false); });
    on("fDeck", "change", (e) => { sc.slides.deck = e.target.value; changed(false); });
    on("fSlide", "input", (e) => { sc.slides.slide = Math.max(1, +e.target.value || 1); changed(false); });
    on("fAt", "input", (e) => { sc.preshow.at = e.target.value; changed(false); });
    on("fEvent", "input", (e) => { sc.preshow.event = e.target.value; changed(false); });
    on("fTag", "input", (e) => { sc.preshow.tagline = e.target.value; changed(false); });
    on("fCd", "input", (e) => { sc.countdown.minutes = Math.max(0.5, +e.target.value || 5); changed(false); });
    if (m === "choice") {
      document.querySelectorAll("[data-opt]").forEach((el) => el.addEventListener("input", () => { sc.choice.options[+el.dataset.opt] = el.value; changed(false); }));
      document.querySelectorAll("[data-del]").forEach((el) => el.addEventListener("click", () => {
        if (sc.choice.options.length <= 2) return; sc.choice.options.splice(+el.dataset.del, 1); changed(true); }));
      document.querySelectorAll("[data-up]").forEach((el) => el.addEventListener("click", () => moveOpt(sc, +el.dataset.up, -1)));
      document.querySelectorAll("[data-down]").forEach((el) => el.addEventListener("click", () => moveOpt(sc, +el.dataset.down, 1)));
      on("addOpt", "click", () => { sc.choice.options.push("Option " + (sc.choice.options.length + 1)); changed(true); });
      document.querySelectorAll("[data-multi]").forEach((el) => el.addEventListener("click", () => { sc.choice.multi = el.dataset.multi === "1"; changed(true); }));
    }
    document.querySelectorAll("[data-ov]").forEach((el) => el.addEventListener("click", () => {
      const o = el.dataset.ov;
      sc.show = sc.show.includes(o) ? sc.show.filter((x) => x !== o) : sc.show.concat([o]);
      if (o === "countdown" && !sc.countdown) sc.countdown = { minutes: 5 };
      changed(true);
    }));
    on("fDup", "click", () => { T.scenes.splice(sel + 1, 0, clone(sc)); sel += 1; changed(true); });
    on("fDel", "click", () => askConfirm("Delete this cue?", "“" + (sc.name || "Cue") + "” is removed from your session.", "Delete", () => {
      T.scenes.splice(sel, 1); sel = Math.min(sel, T.scenes.length - 1); changed(true); showInspector(sel >= 0); }));
    on("fLeft", "click", () => { const [x] = T.scenes.splice(sel, 1); sel -= 1; T.scenes.splice(sel, 0, x); changed(true); });
    on("fRight", "click", () => { const [x] = T.scenes.splice(sel, 1); sel += 1; T.scenes.splice(sel, 0, x); changed(true); });
  }
  function moveOpt(sc, i, d) {
    const o = sc.choice.options, j = i + d;
    if (j < 0 || j >= o.length) return;
    [o[i], o[j]] = [o[j], o[i]];
    changed(true);
  }

  $("inPreview").addEventListener("click", () => { if (T && sel >= 0) post("/api/timeline/try", { scene: T.scenes[sel] }); });
  $("inTest").addEventListener("click", async () => {
    if (!T || sel < 0) return;
    const sc = T.scenes[sel], m = mainOf(sc);
    await post("/api/timeline/try", { scene: sc });
    const names = ["Ana Ribeiro", "Pieter de Vries", "Sophie Bakker", "Kees Jansen", "Lena Vogel", "Marta Silva", "Jan Smit", "Eva de Boer", "Hugo Meyer", "Grace Lin"];
    const pick = (a) => a[Math.floor(Math.random() * a.length)];
    setTimeout(() => names.forEach((n, i) => setTimeout(() => {
      const q = encodeURIComponent(n);
      if (m === "choice") press("/effect/choice/vote?name=" + q + "&answer=" + (1 + Math.floor(Math.random() * Math.max(2, (sc.choice.options || []).length))));
      else if (m === "poll") press("/effect/poll/vote?name=" + q + "&answer=" + pick(["yes", "yes", "no"]));
      else if (m === "quiz") press("/effect/quiz/vote?name=" + q + "&answer=" + pick(["A", "B", "C", "D"]));
      else if (m === "rating") press("/effect/rating/vote?name=" + q + "&n=" + (5 + Math.floor(Math.random() * 5)));
      else if (m === "words") press("/effect/words/add?text=" + pick(["trust", "focus", "fun", "teamwork", "AI", "growth"]));
      else if (m === "map") press("/effect/map/add?name=" + q + "&place=" + pick(["Amsterdam", "Utrecht", "Rotterdam", "Brussels", "Berlin", "London"]));
      else if (m === "guess") press("/effect/guess/add?name=" + q + "&value=" + (60 + Math.floor(Math.random() * 60)));
      else if (m === "wheel") press("/effect/wheel/add?names=" + q);
    }, i * 220)), 700);
  });

  // ---------------------------------------------------------------- EDIT: the side panels
  function openPanel(name) {
    panel = panel === name ? null : name;
    document.querySelectorAll(".rail-btn[data-panel]").forEach((b) => b.classList.toggle("on", b.dataset.panel === panel));
    renderSide(true);
  }
  let sideKey = "";
  function renderSide(force) {
    const box = $("sidePanel");
    box.hidden = !panel;
    if (!panel) return;
    const sc = T && sel >= 0 ? T.scenes[sel] : null;
    const key = panel + "|" + (panel === "library" ? JSON.stringify(S.timeline.names) + T.name : "") + (panel === "assets" ? JSON.stringify(S.slides && S.slides.decks) : "") +
      (panel === "notes" ? sel + T.name : "") + (panel === "add" ? JSON.stringify(sc && sc.show) + S.effects.length : "");
    if (!force && key === sideKey) return;
    sideKey = key;
    const body = $("sideBody");
    if (panel === "add") {
      $("sideTitle").textContent = "Add interaction";
      const tile = (k, label) => (k === "break" || k === "me" || has(k)) ? '<button class="tile" data-add="' + k + '">' + svg(k === "break" ? "countdown" : k, 26) + esc(label) + "</button>" : "";
      body.innerHTML = '<input id="addSearch" class="search" type="search" placeholder="Search interactions…" aria-label="Search interactions">' +
        '<div class="grp">MOMENTS</div><div class="tiles">' + tile("choice", "Poll") + tile("poll", "Yes / No") + tile("quiz", "Quiz") + tile("rating", "Rating") +
        tile("map", "Map") + tile("words", "Word Cloud") + tile("guess", "Guess Number") + tile("wheel", "Spin Wheel") + "</div>" +
        '<div class="grp">SCENES</div><div class="tiles">' + tile("slides", "Slides") + tile("preshow", "Pre-show") + tile("me", "Just me") + tile("brb", "Back soon") + tile("break", "Break") + "</div>" +
        '<div class="grp">ON TOP OF THE SELECTED CUE</div><div class="tiles">' + OVERLAYS.filter(has).map((o) =>
          '<button class="tile' + (sc && sc.show.includes(o) ? " on" : "") + '" data-ov2="' + o + '">' + svg(o, 26) + esc(TYPES[o].label) + "</button>").join("") + "</div>" +
        '<p class="hint">A moment or scene is added after the selected cue. Overlays switch on or off on the selected cue.</p>';
      body.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => addCue(b.dataset.add)));
      body.querySelectorAll("[data-ov2]").forEach((b) => b.addEventListener("click", () => {
        if (!sc) return; const o = b.dataset.ov2;
        sc.show = sc.show.includes(o) ? sc.show.filter((x) => x !== o) : sc.show.concat([o]);
        if (o === "countdown" && !sc.countdown) sc.countdown = { minutes: 5 };
        changed(true); renderSide(true);
      }));
      $("addSearch").addEventListener("input", (e) => {
        const q = e.target.value.toLowerCase();
        body.querySelectorAll(".tile").forEach((t) => { t.hidden = q && !t.textContent.toLowerCase().includes(q); });
      });
    } else if (panel === "library") {
      $("sideTitle").textContent = "Your sessions";
      body.innerHTML = (S.timeline.names || []).map((n) => '<button class="list-item' + (n === T.name ? " cur" : "") + '" data-tl="' + esc(n) + '">' + esc(n) +
        (n === T.name ? "<small>open</small>" : "") + "</button>").join("") + '<button id="libNew" class="btn2 primary" style="width:100%;margin-top:6px">+ New session</button>';
      body.querySelectorAll("[data-tl]").forEach((b) => b.addEventListener("click", () => switchSession(b.dataset.tl)));
      $("libNew").addEventListener("click", () => openSessionDialog("new"));
    } else if (panel === "assets") {
      $("sideTitle").textContent = "Assets";
      const decks = (S.slides && S.slides.decks) || [];
      body.innerHTML = '<div class="grp">SLIDE DECKS</div>' + (decks.length ? decks.map((d) => '<div class="list-item">' + svg("slides", 18) + esc(d) +
        (S.slides.deck === d ? "<small>in use</small>" : "") + "</div>").join("") : '<p class="empty">No slides yet.</p>') +
        '<p class="hint">Put a PDF or Keynote export in the slides folder; it shows up here by itself.</p>' +
        '<div class="row-btns mac-only"><button class="btn2 small" data-open="slides">Open slides folder</button><button class="btn2 small" data-open="folder">SurplyLive folder</button></div>' +
        '<div class="grp">LOGO</div><p class="hint">Your logo is set in Settings → Logo.</p>';
      bindOpen(body);
    } else if (panel === "notes") {
      $("sideTitle").textContent = "Notes";
      body.innerHTML = sc ? '<p class="hint" style="margin-top:0">For “' + esc(sc.name) + '”. Only you see these, in Show.</p><textarea id="sideNotes" class="search" style="height:60vh;padding:12px" maxlength="1200">' + esc(sc.notes || "") + "</textarea>"
        : '<p class="empty">Select a cue first.</p>';
      const ta = $("sideNotes");
      if (ta) ta.addEventListener("input", () => { sc.notes = ta.value; changed(false); inspectorKey = ""; });
    }
  }
  document.querySelectorAll(".rail-btn[data-panel]").forEach((b) => b.addEventListener("click", () => openPanel(b.dataset.panel)));
  document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => {
    const what = b.dataset.close;
    if (what === "side") openPanel(panel);
    else if (what === "inspector") { $("inspector").hidden = true; }
    else $(what).hidden = true;
  }));

  // ---------------------------------------------------------------- bottom bar
  let camKey = "";
  function renderBottom() {
    const live = !!S.wantLive;
    $("liveBtn").classList.toggle("on", live);
    $("liveText").textContent = live ? "Stop live" : "Go Live";
    const rec = S.recording || {};
    $("recBtn").classList.toggle("on", !!rec.on);
    $("recText").textContent = rec.on ? "Recording " + mmss(rec.seconds || 0) : "Record";
    const ck = JSON.stringify([S.cameras, S.camera]);
    if (ck !== camKey) {
      camKey = ck;
      $("camSel").innerHTML = (S.cameras || []).map((c) => "<option" + (c === S.camera ? " selected" : "") + ">" + esc(c) + "</option>").join("");
    }
    const level = rec.on ? rec.level || 0 : 0;
    const bars = 16, lit = Math.round(level * bars);
    $("micBars").innerHTML = Array.from({ length: bars }, (_, i) => "<i class=\"" + (i < lit ? "on" + (i > 11 ? " hot" : "") : "") + "\"></i>").join("");
    $("micBars").title = rec.on ? (rec.mic || "Microphone") : "The meter moves while recording";
  }
  $("liveBtn").addEventListener("click", () => post("/api/live", { on: !(S && S.wantLive) }));
  $("airBtn").addEventListener("click", () => post("/api/live", { on: !(S && S.wantLive) }));
  $("recBtn").addEventListener("click", () => post("/api/record", { on: !(S && S.recording && S.recording.on) }));
  $("camSel").addEventListener("change", (e) => post("/api/camera", { name: e.target.value }));
  $("zoom").addEventListener("input", (e) => { zoom = +e.target.value; store.set("zoom", zoom); renderCues(true); });
  $("zoomIn").addEventListener("click", () => { zoom = Math.min(80, zoom + 6); $("zoom").value = zoom; renderCues(true); });
  $("zoomOut").addEventListener("click", () => { zoom = Math.max(10, zoom - 6); $("zoom").value = zoom; renderCues(true); });

  // ---------------------------------------------------------------- SHOW
  function curIndex() { return S.timeline ? S.timeline.index : -1; }
  function renderShow() {
    const scenes = (T && T.scenes) || [];
    const idx = curIndex();
    const run = S.run || {};
    const nxt = scenes[idx + 1];
    $("nextIcon").innerHTML = nxt ? svg(mainOf(nxt), 20) : "";
    $("nextName").textContent = nxt ? typeOf(nxt).label + (nxt.name && nxt.name !== typeOf(nxt).label ? ": " + nxt.name : ": " + subtitle(nxt)) : (idx < 0 ? "Press Next to start: " + (scenes[0] ? scenes[0].name : "") : "Last cue: this is the end");
    const stage = run.stage || 0, planned = run.stagePlanned || 0;
    const st = $("stageTimer");
    st.textContent = run.running && idx >= 0 ? mmss(stage) : "–";
    $("stagePlan").textContent = run.running && idx >= 0 ? "/ " + mmss(planned) : "";
    st.classList.toggle("over", planned > 0 && stage > planned);
    const pc = $("paceChip");
    if (run.running && run.delta != null) {
      const d = Math.round(run.delta / 60);
      pc.className = "pace " + (d >= 1 ? "behind" : d <= -1 ? "ahead" : "ok");
      pc.textContent = (d >= 1 ? d + " min behind" : d <= -1 ? -d + " min ahead" : "On time") + " · ends " + hhmm(run.projectedEnd);
      pc.title = "At this pace you end at " + hhmm(run.projectedEnd) + "; your cues planned " + hhmm(run.planEnd) +
        (run.sessionEnd ? "; the session ends at " + hhmm(run.sessionEnd) : "") + ". Time on hold does not count.";
    } else { pc.className = "pace"; pc.textContent = ""; }
    const live = !!S.live, p = S.participants || {};
    $("liveTo").classList.toggle("on", live);
    $("liveToText").textContent = live ? "LIVE" + (p.now != null ? " TO " + p.now : "") : "OFF AIR";
    $("holdTag").hidden = !run.held;
    $("holdBtn").classList.toggle("on", !!run.held);
    $("holdText").textContent = run.held ? "Continue" : "Hold";
    $("prevBtn").disabled = idx <= 0;
    $("nextBtn").disabled = idx >= scenes.length - 1;
    renderLiveCues(scenes, idx, run);
    renderEngagement(scenes, idx);
    renderChatTab();
  }

  function renderLiveCues(scenes, idx, run) {
    const box = $("liveCues");
    const show = [];
    for (let i = Math.max(0, idx); i < Math.min(scenes.length, Math.max(0, idx) + 3); i++) show.push(i);
    const key = JSON.stringify([show, idx, scenes.map((s) => [s.name, s.minutes, s.show])]);
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      box.innerHTML = show.map((i, k) => {
        const sc = scenes[i], ty = typeOf(sc);
        const tag = i === idx ? "CURRENT" : (idx < 0 && k === 0) || i === idx + 1 ? "NEXT" : "AFTER";
        return '<div class="cue' + (i === idx ? " cur" : "") + '" style="--c:' + ty.colour + '"><span class="ic">' + svg(mainOf(sc), 26) + '</span><span class="tx"><span class="t">' +
          esc(ty.label) + "<small>(" + tag + ')</small></span><span class="s">' + esc(sc.name !== ty.label ? sc.name : subtitle(sc)) + '</span><span class="d">~ ' + mmss(sc.minutes * 60) + "</span></span></div>";
      }).join("") || '<p class="empty">This session has no cues yet: add them in Edit.</p>';
    }
    // the whole session as a thin line, with now
    const line = $("miniLine");
    const planned = scenes.map((s) => (+s.minutes || 0) * 60);
    const length = Math.max(planned.reduce((a, b) => a + b, 0), (T && +T.length || 0) * 60, 60);
    let x = 0, html = "";
    planned.forEach((d, i) => {
      html += '<span class="seg-bar' + (i < idx ? " done" : "") + '" style="left:' + (x / length * 100) + "%;width:calc(" + (d / length * 100) + '% - 3px);background:' + typeOf(scenes[i]).colour + '"></span>';
      x += d;
    });
    if (T && T.length) html += '<span class="endmark" style="left:' + Math.min(100, T.length * 60 / length * 100) + '%"></span>';
    if (run.running) {
      let pos = 0; for (let i = 0; i < idx; i++) pos += planned[i];
      pos += Math.min(run.stage || 0, planned[idx] || 0);
      const real = Math.min(100, (run.elapsed - (run.paused || 0)) / length * 100);
      html += '<span class="now" style="left:' + Math.max(0, real) + '%" title="Now"></span>';
    }
    line.innerHTML = html;
  }

  // -------------------------------------------------- Engagement tab
  function renderEngagement(scenes, idx) {
    const p = S.participants || {};
    const trend = p.trend || [];
    let spark = "";
    if (trend.length > 1) {
      const lo = Math.min(...trend), hi = Math.max(...trend), w = 150, h = 26;
      const pts = trend.map((v, i) => (i / (trend.length - 1) * w).toFixed(1) + "," + (h - (hi === lo ? h / 2 : (v - lo) / (hi - lo) * (h - 4) + 2)).toFixed(1)).join(" ");
      spark = '<svg class="spark" viewBox="0 0 150 28"><polyline points="' + pts + '" fill="none" stroke="#3FE0D0" stroke-width="2"/></svg>';
    }
    const ch = p.change;
    $("partCard").innerHTML = '<div class="card-head"><b>' + svg("people", 20) + ' Call participants <span class="livebadge">LIVE</span></b><span class="muted small">Last 10 min ' + spark + "</span></div>" +
      '<div class="part-grid"><div><small>Participants now</small><b>' + (p.now == null ? "–" : p.now) + "</b>" + (ch ? '<em class="' + (ch > 0 ? "up" : "down") + '">' + (ch > 0 ? "▲ +" : "▼ ") + ch + "</em>" : "") +
      "</div><div><small>Peak attendance</small><b>" + (p.peak == null ? "–" : p.peak) + "</b></div><div><small>Joined</small><b>" + (p.joined == null ? "–" : (p.joinedExact ? "" : "≥ ") + p.joined) +
      "</b></div><div><small>Took part</small><b>" + (p.tookPart || 0) + "</b>" + (p.pct != null ? ' <span class="sub">(' + p.pct + "%)</span>" : "") + "</div></div>";
    renderMoment(scenes, idx);
    renderQuestions();
  }

  function activeMoment(scenes, idx) {
    const order = ["choice", "poll", "quiz", "rating", "guess", "wheel", "words", "map"];
    const cur = scenes[idx];
    if (cur) { const m = mainOf(cur); if (order.includes(m) && S[m] && S[m].on) return m; }
    return order.find((m) => S[m] && S[m].on) || null;
  }
  let momentKey = "";
  function renderMoment(scenes, idx) {
    const box = $("momentCard");
    const m = activeMoment(scenes, idx);
    const cur = scenes[idx];
    const key = JSON.stringify([m, m && S[m], cur && cur.notes]);
    if (key === momentKey) return;
    momentKey = key;
    const notes = cur && cur.notes ? '<div class="secret" style="color:var(--soft)">📝 ' + esc(cur.notes) + "</div>" : "";
    if (!m) { box.innerHTML = '<div class="card-head"><b>' + svg("choice", 20) + " Now on screen</b></div>" + notes + '<p class="empty">No poll, quiz or other moment is on screen. Its live results show here when one is.</p>'; return; }
    const d = S[m];
    const head = (title, right) => '<div class="card-head"><b>' + svg(m, 20) + " " + esc(title) + '</b><span class="muted">' + esc(right || "") + "</span></div>";
    const row = (label, n, pct, lead, right) => '<div class="res-row' + (lead ? " lead" : "") + (right ? " right" : "") + '"><span>' + esc(label) + '</span><span class="bar"><i style="width:' + pct + '%"></i></span><span class="v">' + pct + "% (" + n + ")</span></div>";
    let h = "";
    if (m === "choice") {
      h = head("Poll live results", d.voters + " responses") + '<div class="q">' + esc(d.question) + "</div>" + d.options.map((o) => row(o.text, o.count, o.pct, o.lead)).join("") +
        '<div class="m-actions"><button class="btn2 amber" data-act="/effect/choice/close">' + (d.closed ? "Open poll again" : "Close poll") + '</button><button class="btn2" data-act="/effect/choice/reset">Clear answers</button></div>';
    } else if (m === "poll") {
      const tot = d.yes + d.no, pc = (n) => (tot ? Math.round(n / tot * 100) : 0);
      h = head("Yes / No live results", tot + " votes") + '<div class="q">' + esc(d.question) + "</div>" + row("Yes", d.yes, pc(d.yes), d.yes >= d.no && d.yes > 0) + row("No", d.no, pc(d.no), d.no > d.yes) +
        '<div class="m-actions"><button class="btn2" data-act="/effect/poll/next">Next question</button><button class="btn2" data-act="/effect/poll/reset">Reset votes</button></div>';
    } else if (m === "quiz") {
      const tot = d.votes || 0;
      h = head("Quiz", tot + " answers") + '<div class="q">' + esc(d.question) + "</div>" + d.answers.map((a, i) => row("ABCDEF"[i] + ". " + a, d.counts[i], tot ? Math.round(d.counts[i] / tot * 100) : 0, false, d.revealed && "ABCDEF"[i] === d.correct)).join("") +
        '<div class="m-actions"><button class="btn2 amber" data-act="/effect/quiz/reveal">Reveal the answer</button><button class="btn2" data-act="/effect/quiz/next">Next question</button></div>';
    } else if (m === "rating") {
      h = head("Rating", d.answers + " answers") + '<div class="q">' + esc(d.question) + '</div><div class="big-num">' + (d.average == null ? "–" : d.average.toFixed(1)) + "</div>" +
        (d.before ? '<p class="muted">Before: ' + Number(d.before.avg).toFixed(1) + "</p>" : "") +
        '<div class="m-actions"><button class="btn2" data-act="/effect/rating/again">Ask again (compare)</button><button class="btn2" data-act="/effect/rating/next">Next question</button></div>';
    } else if (m === "guess") {
      h = head("Guess the number", d.count + " guesses") + '<div class="q">' + esc(d.question) + '</div><p class="secret">Only you see this: the answer is ' + esc(d.answer) +
        (d.closest ? " · closest now: " + esc(d.closestName) + ", " + esc(d.closest) : "") + "</p>" +
        '<div class="m-actions"><button class="btn2 amber" data-act="/effect/guess/next?sure=1"' + (d.step === "winner" ? " disabled" : "") + ">" + (d.step === "ask" ? "Reveal the number" : d.step === "reveal" ? "Show the closest" : "Closest is named") +
        '</button><button class="btn2" data-act="/effect/guess/lock"' + (d.step !== "ask" ? " disabled" : "") + ">" + (d.closed && d.step === "ask" ? "Reopen" : "Lock in") +
        '</button><button class="btn2" data-act="/effect/guess/hide">' + (d.hidden ? "Show guesses" : "Hide guesses") + '</button><button class="btn2" data-confirm="New round? The guesses are cleared." data-act="/effect/guess/round?sure=1">New round</button></div>';
    } else if (m === "wheel") {
      h = head("Spin the wheel", d.count + " on the wheel") + '<div class="q">' + esc(d.spinning ? "Spinning…" : d.winner ? "Winner: " + d.winner : d.question) + "</div>" +
        '<div class="m-actions"><button class="btn2 amber" data-act="/effect/wheel/spin"' + (d.spinning || d.count < 2 ? " disabled" : "") + '>Spin</button><button class="btn2" data-act="/effect/wheel/remove"' + (!d.winner ? " disabled" : "") +
        '>Take winner off</button><button class="btn2" data-act="/effect/wheel/names">Get names from Teams</button></div>';
    } else if (m === "words") {
      const top = d.top || [], mx = top.length ? top[0].count : 1;
      h = head("Word cloud", d.people + " people · " + d.words + " words") + '<div class="q">' + esc(d.question) + "</div>" + top.slice(0, 6).map((t) => row(t.word, t.count, Math.round(t.count / mx * 100))).join("") +
        '<div class="m-actions"><button class="btn2" data-act="/effect/words/next">Next question</button><button class="btn2" data-act="/effect/words/reset">Empty the cloud</button></div>';
    } else if (m === "map") {
      const top = d.top || [], mx = top.length ? top[0].count : 1;
      h = head("Live map", d.people + " people · " + d.places + " places") + top.slice(0, 6).map((t) => row(t.name, t.count, Math.round(t.count / mx * 100))).join("") +
        '<div class="m-actions"><button class="btn2" data-act="/effect/map/reset">Clear the map</button></div>';
    }
    box.innerHTML = notes + h;
    box.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => {
      const go = () => press(b.dataset.act);
      if (b.dataset.confirm) askConfirm(b.dataset.confirm, "", "Yes", go); else go();
    }));
  }

  // -------------------------------------------------- chat messages (questions, the Chat tab, the Edit drawer)
  function msgHtml(m, opts) {
    const isQ = m.text.includes("?");
    const onScreen = S.highlighted === m.id;
    const answered = (S.answered || []).includes(m.id);
    const starred = (S.suggested || {})[String(m.id)];
    const cls = "msg" + (isQ && opts.q ? " q" : "") + (onScreen ? " on" : "") + (answered ? " done" : "") + (m.history ? " old" : "");
    const qpos = (S.queue || []).indexOf(m.id);
    const star = opts.star ? '<button class="star' + (starred ? " on" : "") + '" data-star="' + m.id + '" title="Mark for the presenter">☆</button>' : "";
    return '<div class="' + cls + '" data-id="' + m.id + '"><span class="ic">' + (isQ ? svg("quiz", 22) : '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 5h16v11H9l-5 4z"/></svg>') +
      star + '</span><div><div class="who">' + esc(m.name) + "<small>" + (isQ ? "Question · " : "") + esc(m.time || "") + (m.history ? " · before" : "") + (starred ? " · ☆ " + esc(starred) : "") + "</small></div>" +
      '<div class="txt">' + esc(m.text) + '</div></div><div class="acts">' +
      (onScreen ? '<button class="btn2 small" data-hide="1">Hide</button>' : '<button class="btn2 small show-on" data-show="' + m.id + '">Show on screen</button>') +
      '<button class="btn2 small" data-queue="' + m.id + '" title="Line it up: Show next shows the queue one by one">' + (qpos >= 0 ? '<span class="qn">#' + (qpos + 1) + "</span> Queued" : "+ Queue") + "</button>" +
      (isQ ? '<button class="btn2 small" data-ans="' + m.id + '">' + (answered ? "✓ Answered" : "Mark answered") + "</button>" : "") +
      "</div></div>";
  }
  function bindMsgs(box) {
    box.querySelectorAll("[data-show]").forEach((b) => b.addEventListener("click", () => post("/api/chat/highlight", { id: +b.dataset.show })));
    box.querySelectorAll("[data-hide]").forEach((b) => b.addEventListener("click", () => post("/api/chat/hide", {})));
    box.querySelectorAll("[data-queue]").forEach((b) => b.addEventListener("click", () => post("/api/chat/select", { id: +b.dataset.queue })));
    box.querySelectorAll("[data-next]").forEach((b) => b.addEventListener("click", () => post("/api/chat/next", {})));
    box.querySelectorAll("[data-ans]").forEach((b) => b.addEventListener("click", () => post("/api/chat/answered", { id: +b.dataset.ans })));
    box.querySelectorAll("[data-star]").forEach((b) => b.addEventListener("click", () => post("/api/chat/suggest", { id: +b.dataset.star })));
  }
  function fillMsgs(box, list, opts, emptyText) {
    const key = JSON.stringify([list.map((m) => m.id), S.highlighted, S.answered, S.suggested, S.queue]);
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.innerHTML = list.length ? list.map((m) => msgHtml(m, opts)).join("") : '<p class="empty">' + esc(emptyText) + "</p>";
    bindMsgs(box);
  }
  function renderQuestions() {
    const live = (S.chatFeed || []).filter((m) => !m.history);
    const qs = live.filter((m) => m.text.includes("?") && !(S.answered || []).includes(m.id));
    const rest = live.filter((m) => !qs.includes(m)).slice(-6);
    const list = qs.reverse().concat(rest.reverse()).slice(0, 14);
    renderQueue($("qQueue"));
    fillMsgs($("qList"), list, { q: true }, "Questions and messages from the chat appear here. Questions come first.");
  }
  // the queue: what is on screen, what comes next, and Show next (also the Stream Deck's /chat/next)
  function renderQueue(box) {
    const feed = S.chatFeed || [];
    const byId = (id) => feed.find((x) => x.id === id);
    const on = byId(S.highlighted);
    const waiting = (S.queue || []).filter((id) => id !== S.highlighted).map(byId).filter(Boolean);
    const key = JSON.stringify([S.highlighted, S.queue]);
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    let h = "";
    if (on) h += '<div class="qrow"><span class="lab on">ON SCREEN</span><span><b>' + esc(on.name) + ":</b> " + esc(on.text) + '</span><button class="btn2 small" data-hide="1">Hide</button></div>';
    if (waiting.length) {
      h += '<div class="qrow"><span class="lab">QUEUE · ' + waiting.length + '</span><span><b>Next:</b> ' + esc(waiting[0].name) + ": " + esc(waiting[0].text) +
        '</span><button class="btn2 small next-q" data-next="1">Show next ▶</button></div>';
      if (waiting.length > 1) h += "<ol start=\"2\">" + waiting.slice(1, 6).map((m) => "<li>" + esc(m.name) + ": " + esc(m.text) + "</li>").join("") + "</ol>";
    } else if (on) {
      h += '<div class="qrow"><span class="lab">QUEUE</span><span>Nothing lined up. Show next hides this one.</span><button class="btn2 small" data-next="1">Show next ▶</button></div>';
    } else {
      h += '<div class="qrow"><span class="lab">QUEUE</span><span>Press + Queue on messages to line them up; Show next shows them one by one.</span></div>';
    }
    box.innerHTML = h;
    bindMsgs(box);
  }
  function renderChatTab() {
    $("chatState").textContent = S.chat || "Chat reader off";
    const all = (S.chatFeed || []).slice().reverse();
    renderQueue($("chatQueue"));
    fillMsgs($("chatList"), all, { q: true, star: true }, "No chat messages yet.");
    $("chatDot").className = "dot " + ((S.chat || "").startsWith("reading") ? "ok" : "warn");
    $("chatDot").title = S.chat || "Chat reader off";
  }
  function renderDrawer() {
    if ($("chatDrawer").hidden) return;
    $("drawerState").textContent = S.chat || "Chat reader off";
    renderQueue($("drawerQueue"));
    fillMsgs($("drawerList"), (S.chatFeed || []).slice().reverse(), { q: true, star: true }, "No chat messages yet.");
  }
  $("chatBtn").addEventListener("click", () => { $("chatDrawer").hidden = !$("chatDrawer").hidden; $("healthPop").hidden = true; renderDrawer(); });
  document.querySelectorAll(".tabs [data-tab]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs [data-tab]").forEach((x) => x.setAttribute("aria-selected", x === b ? "true" : "false"));
    $("tabEng").hidden = b.dataset.tab !== "eng"; $("tabChat").hidden = b.dataset.tab !== "chat";
    store.set("tab", b.dataset.tab);
  }));

  // -------------------------------------------------- system health
  function renderHealth() {
    if ($("healthPop").hidden) return;
    const items = [];
    const ok = (good, text, bad) => items.push('<li><span class="dot ' + (good ? "ok" : "warn") + '"></span><span>' + esc(good ? text : bad) + "</span></li>");
    ok(!!S.cameraSize, "Camera: " + (S.camera || "") + " (" + (S.cameraSize || "") + ")", "No camera picture yet");
    const det = S.chatDetails || [];
    if (det.length) det.forEach((d) => ok(d.ok, d.app + " chat: " + d.status, d.app + " chat: " + d.status));
    else ok(false, "", "Chat: " + (S.chat || "off"));
    const mic = (S.recording || {}).micStatus || {};
    ok(mic.permission !== "denied" && mic.app_ok !== false, "Microphone for recordings: " + (mic.name || "default"), "Recordings get no sound: check the microphone permission");
    ok(true, "Picture: " + (S.fps || 0) + " fps, " + (S.ms || 0) + " ms per frame");
    (S.problems || []).forEach((p) => items.push('<li><span class="dot bad"></span><span>' + esc(p) + "</span></li>"));
    $("healthList").innerHTML = items.join("");
  }
  $("healthBtn").addEventListener("click", () => { $("healthPop").hidden = !$("healthPop").hidden; $("chatDrawer").hidden = true; renderHealth(); });
  function bindOpen(root) { root.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => post("/api/open", { what: b.dataset.open }))); }
  bindOpen(document);

  // ---------------------------------------------------------------- show controls
  $("nextBtn").addEventListener("click", () => press("/timeline/next"));
  $("prevBtn").addEventListener("click", () => press("/timeline/prev"));
  $("holdBtn").addEventListener("click", () => post("/api/run/hold", {}));
  $("meBtn").addEventListener("click", () => press("/clear"));
  $("endBtn").addEventListener("click", () => $("endDlg").showModal());
  $("endCancel").addEventListener("click", () => $("endDlg").close());
  $("endOk").addEventListener("click", async () => {
    $("endDlg").close();
    const j = await post("/api/session/end", {});
    if (j && j.summary) askConfirm("Session ended", "The summary is saved as “" + j.summary + "”" + (j.recording ? " and the recording as “" + j.recording + "”" : "") + ". Open the summary now?", "Open summary",
      () => post("/api/summary/open", {}));
  });

  // ---------------------------------------------------------------- sessions: switch, new, length, rename, delete
  async function switchSession(name) {
    if (dirty) { clearTimeout(saveTimer); await save(); }
    await post("/api/timeline/select", { name });
    T = null; sel = 0; inspectorKey = ""; sideKey = "";
    $("sessionMenu").hidden = true;
  }
  function renderSessionMenu() {
    const m = $("sessionMenu");
    const names = (S && S.timeline && S.timeline.names) || [];
    m.innerHTML = names.map((n) => '<button data-tl="' + esc(n) + '" class="' + (T && n === T.name ? "cur" : "") + '">' + esc(n) + "</button>").join("") +
      '<div class="sep"></div><button data-act="new">+ New session…</button><button data-act="length">Session length and start…' +
      (T && T.length ? '<span class="meta">' + esc(minutesText(T.length)) + (T.start ? " · " + esc(T.start) : "") + "</span>" : "") + '</button><button data-act="rename">Rename…</button><button data-act="delete">Delete this session…</button>';
    m.querySelectorAll("[data-tl]").forEach((b) => b.addEventListener("click", () => switchSession(b.dataset.tl)));
    m.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => {
      m.hidden = true;
      const a = b.dataset.act;
      if (a === "delete") askConfirm("Delete “" + T.name + "”?", "The session and its cues are removed. This cannot be undone.", "Delete", async () => {
        const j = await post("/api/timeline/delete", { name: T.name }); if (!j.ok) alert(j.error || "Could not delete"); T = null; });
      else openSessionDialog(a);
    }));
  }
  $("sessionBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    const m = $("sessionMenu"); m.hidden = !m.hidden;
    $("sessionBtn").setAttribute("aria-expanded", String(!m.hidden));
    if (!m.hidden) renderSessionMenu();
  });
  document.addEventListener("click", (e) => {
    if (!$("sessionMenu").hidden && !e.target.closest(".session")) $("sessionMenu").hidden = true;
    if (!$("healthPop").hidden && !e.target.closest("#healthPop") && !e.target.closest("#healthBtn")) $("healthPop").hidden = true;
  });

  let dlgMode = "new", dlgLen = 45;
  function openSessionDialog(kind) {
    dlgMode = kind;
    const isNew = kind === "new";
    $("newTitle").textContent = isNew ? "New session" : kind === "rename" ? "Rename session" : "Session length and start";
    $("newName").parentElement.hidden = kind === "length";
    $("newName").value = isNew ? "" : (T ? T.name : "");
    dlgLen = isNew ? 45 : (T && T.length) || 45;
    const lenParts = [$("newLen"), $("newStart").parentElement, ...document.querySelectorAll("#newDlg .fld-label, #newDlg p.small")];
    lenParts.forEach((el) => { el.hidden = kind === "rename"; });
    $("newStart").value = isNew ? "" : (T && T.start) || "";
    $("newLenOther").value = [30, 45, 60, 90].includes(dlgLen) ? "" : dlgLen;
    markLen();
    $("newOk").textContent = isNew ? "Create session" : "Save";
    $("newErr").hidden = true;
    $("newDlg").showModal();
    if (kind !== "length") setTimeout(() => $("newName").focus(), 50);
  }
  function markLen() { document.querySelectorAll("#newLen [data-len]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.len === dlgLen && !$("newLenOther").value))); }
  document.querySelectorAll("#newLen [data-len]").forEach((b) => b.addEventListener("click", () => { dlgLen = +b.dataset.len; $("newLenOther").value = ""; markLen(); }));
  $("newLenOther").addEventListener("input", (e) => { if (+e.target.value) dlgLen = +e.target.value; markLen(); });
  $("newCancel").addEventListener("click", () => $("newDlg").close());
  $("newOk").addEventListener("click", async () => {
    const name = $("newName").value.trim();
    const start = $("newStart").value || "";
    let j;
    if (dlgMode === "new") {
      if (!name) { $("newErr").hidden = false; $("newErr").textContent = "Give the session a name."; return; }
      j = await post("/api/timeline/save", { timeline: { name, length: dlgLen, start, scenes: [] } });
      if (j.ok) { await post("/api/timeline/select", { name }); T = null; sel = -1; openPanel("add"); }
    } else {
      if (dirty) { clearTimeout(saveTimer); await save(); }
      const t = stripLocal(T);
      if (dlgMode === "rename") { if (!name) { $("newErr").hidden = false; $("newErr").textContent = "Give the session a name."; return; } t.name = name; }
      else { t.length = dlgLen; t.start = start; }
      j = await post("/api/timeline/save", { timeline: t, oldName: T.name });
      if (j.ok) { T = null; }
    }
    if (!j.ok) { $("newErr").hidden = false; $("newErr").textContent = j.error || "Could not save."; return; }
    $("newDlg").close();
    soon();
  });

  // -------------------------------------------------- a small yes / no question
  let confirmFn = null;
  function askConfirm(title, text, okText, fn) {
    $("confirmTitle").textContent = title; $("confirmText").textContent = text || "";
    $("confirmOk").textContent = okText || "OK"; confirmFn = fn; $("confirmDlg").showModal();
  }
  $("confirmCancel").addEventListener("click", () => $("confirmDlg").close());
  $("confirmOk").addEventListener("click", () => { $("confirmDlg").close(); if (confirmFn) confirmFn(); });

  // ---------------------------------------------------------------- mode
  function setMode(m) {
    mode = m;
    store.set("mode", m);
    document.body.classList.toggle("mode-edit", m === "edit");
    document.body.classList.toggle("mode-show", m === "show");
    $("editView").hidden = m !== "edit";
    $("showView").hidden = m !== "show";
    document.querySelectorAll(".mode-seg [data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === m)));
    $("chatDrawer").hidden = true; $("healthPop").hidden = true;
    // only one picture stream at a time
    const img = m === "edit" ? $("preview") : $("programImg"), other = m === "edit" ? $("programImg") : $("preview");
    other.removeAttribute("src");
    img.src = "/api/preview.mjpg?t=" + Date.now();
    cuesKey = ""; momentKey = ""; inspectorKey = "";
    render();
  }
  document.querySelectorAll(".mode-seg [data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("toShow").addEventListener("click", () => setMode("show"));
  ["preview", "programImg"].forEach((id) => $(id).addEventListener("error", () => setTimeout(() => {
    const el = $(id); if (el.getAttribute("src")) el.src = "/api/preview.mjpg?t=" + Date.now(); }, 1000)));

  // keyboard: arrows and space in Show; Cmd+S saves in Edit
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea, select") || document.querySelector("dialog[open]")) return;
    if (mode === "show" && (e.key === "ArrowRight" || e.key === "PageDown")) { e.preventDefault(); press("/timeline/next"); }
    if (mode === "show" && (e.key === "ArrowLeft" || e.key === "PageUp")) { e.preventDefault(); press("/timeline/prev"); }
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); clearTimeout(saveTimer); save(); }
  });

  // ---------------------------------------------------------------- start
  zoom = +store.get("zoom", 44) || 44;
  $("zoom").value = zoom;
  const tab = store.get("tab", "eng");
  if (tab === "chat") document.querySelector('.tabs [data-tab="chat"]').click();
  (async () => {
    await refresh();
    const remoteView = S && S.remoteView;
    setMode(store.get("mode", remoteView ? "show" : "edit"));
    if (T && sel >= 0) showInspector(true);
  })();
  setInterval(refresh, 500);
})();
