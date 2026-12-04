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
    sprint: '<path d="M4 21c3-6 9-5 10-11"/><path d="M14 10V3"/><path d="M14 3h6l-1.5 2.2L20 7.5h-6"/><circle cx="5" cy="20" r="1.4"/>',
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
    sprint: { label: "Sprint road", colour: "#4BD38A", min: 5 },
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
    if (m === "sprint") { const a = S && S.sprint && S.sprint.active; const mo = (sc.sprint || {}).moment;
      return (mo === "gallery" ? "Gallery of sprints" : mo === "stats" ? "Team stats: " : mo === "confidence" ? "Goal confidence: " : mo === "value" ? "Value cards: " : mo === "checkin" ? "Check-in: " : "Road to success: ") + (mo === "gallery" ? "" : (a ? a.name : "active sprint")); }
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
    if (kind === "sprint") { base.name = "Road to success"; base.sprint = { full: false, moment: "" }; }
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
    } else if (m === "sprint") {
      const c = sc.sprint || (sc.sprint = { full: false, moment: "" });
      h += field("Moment", '<select id="fSpMoment"><option value="">Reveal the road</option><option value="checkin"' + (c.moment === "checkin" ? " selected" : "") +
        '>Check-in (closed stories fly in)</option><option value="gallery"' + (c.moment === "gallery" ? " selected" : "") + ">Gallery of closed sprints</option><option value=\"stats\"" + (c.moment === "stats" ? " selected" : "") + ">Team stats</option><option value=\"confidence\"" +
        (c.moment === "confidence" ? " selected" : "") + ">Goal confidence vote</option><option value=\"value\"" + (c.moment === "value" ? " selected" : "") + ">Value cards (sprint review)</option></select>");
      h += field("Size", '<select id="fSpFull"><option value="">Beside you</option><option value="full"' + (c.full ? " selected" : "") + ">Full screen</option></select>");
      h += '<p class="hint" style="margin-top:-8px;margin-bottom:14px">The numbers come from the Sprints panel (left).</p>';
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
    on("fSpMoment", "change", (e) => { sc.sprint.moment = e.target.value; changed(true); });
    on("fSpFull", "change", (e) => { sc.sprint.full = e.target.value === "full"; changed(false); });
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
    box.classList.toggle("wide", panel === "sprints");
    if (!panel) return;
    const typing = panel === "sprints" && document.activeElement && box.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if (typing && !force) return;                 // never redraw under your fingers
    const sc = T && sel >= 0 ? T.scenes[sel] : null;
    const key = panel + "|" + (panel === "library" ? JSON.stringify(S.timeline.names) + T.name : "") + (panel === "assets" ? JSON.stringify(S.slides && S.slides.decks) : "") +
      (panel === "notes" ? sel + T.name : "") + (panel === "add" ? JSON.stringify(sc && sc.show) + S.effects.length : "") + (panel === "sprints" ? sprintKey() : "");
    if (!force && key === sideKey) return;
    sideKey = key;
    const body = $("sideBody");
    if (panel === "add") {
      $("sideTitle").textContent = "Add interaction";
      const tile = (k, label) => (k === "break" || k === "me" || has(k)) ? '<button class="tile" data-add="' + k + '">' + svg(k === "break" ? "countdown" : k, 26) + esc(label) + "</button>" : "";
      body.innerHTML = '<input id="addSearch" class="search" type="search" placeholder="Search interactions…" aria-label="Search interactions">' +
        '<div class="grp">MOMENTS</div><div class="tiles">' + tile("choice", "Poll") + tile("poll", "Yes / No") + tile("quiz", "Quiz") + tile("rating", "Rating") +
        tile("map", "Map") + tile("words", "Word Cloud") + tile("guess", "Guess Number") + tile("wheel", "Spin Wheel") + tile("sprint", "Sprint Road") + "</div>" +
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
    } else if (panel === "sprints") {
      renderSprints(body);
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

  // ---------------------------------------------------------------- EDIT: the Sprints panel (Road to success)
  // Everything stays on this Mac (sprints.json). No Jira connection, no names of people.
  const SP = { sel: null, creating: false, tab: store.get("sprintTab", "paste"), text: "", file: "", result: null,
               mapping: {}, sprintName: "", replace: false, msg: "", err: "", vEdit: null, vText: "", vDetail: "", tEdit: null, tName: "", tItems: ["", "", ""], tNote: "",
               jEdit: false, jBoards: null, jBoardName: "", jCheckin: store.get("jiraCheckin", true), jResult: null, jBusy: false, jUrl: null, jEmail: null, jToken: "", jSteps: null };
  const WEATHER = { sunny: ["Sunny", "on track or ahead"], cloudy: ["Cloudy", "a little behind"], storm: ["Storm", "far behind"] };
  const WICON = {
    sunny: '<circle cx="12" cy="12" r="4.2" fill="#FFC861" stroke="none"/><path d="M12 2.5v2.6M12 18.9v2.6M2.5 12h2.6M18.9 12h2.6M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8" stroke="#FFC861"/>',
    cloudy: '<circle cx="15.5" cy="8" r="3.4" fill="#FFC861" stroke="none"/><path d="M7 19a4 4 0 0 1-.6-8 6 6 0 0 1 11.5 1.6A3.3 3.3 0 0 1 17.5 19z" fill="#EEF2F7" stroke="none"/>',
    storm: '<path d="M7 15a4 4 0 0 1-.6-8 6 6 0 0 1 11.5 1.6A3.3 3.3 0 0 1 17.5 15z" fill="#8E9BAC" stroke="none"/><path d="M12.5 13l-2 4h2.5l-1.5 4 4-5.5h-2.5l1.5-2.5z" fill="#FFC861" stroke="none"/>',
  };
  const wIcon = (w, size) => '<svg aria-hidden="true" width="' + (size || 28) + '" height="' + (size || 28) + '" viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round">' + (WICON[w] || WICON.sunny) + "</svg>";
  const nfmt = (n) => { n = +n || 0; return Math.abs(n - Math.round(n)) < 0.05 ? String(Math.round(n)) : n.toFixed(1); };
  const FIELD_NAMES = { key: "Issue key", points: "Story points", title: "Summary", status: "Status", resolved: "Resolved date" };

  function sprintKey() {
    const d = S.sprint || {};
    return JSON.stringify([d.sprints, d.active && [d.active.now, d.active.weather, d.active.checkins && d.active.checkins.length, d.active.stories,
      d.active.forecast && d.active.forecast.message, d.active.why, d.active.values, d.active.confidence], d.settings, d.on, d.full, d.view, d.moment, d.step, d.valueStep,
      SP.sel, SP.creating, SP.tab, SP.result, SP.msg, SP.err, SP.vEdit, d.active && d.active.team, SP.tEdit, S.standup, (S.effects || []).filter((e) => e.name === "standup").map((e) => e.on),
      d.jira, SP.jEdit, SP.jBoards, SP.jResult, SP.jBusy, SP.jSteps]);
  }

  function chartSvg(a, mode) {
    const ideal = a.ideal || [], actual = a.actual || [];
    if (ideal.length < 2) return "";
    const W = 400, H = 150, P = 10;
    const dates = ideal.map((p) => p[0]);
    const top = Math.max(1, a.committed, ...actual.map((p) => p[3])) * 1.08;
    const X = (d) => { const i = dates.indexOf(d); return P + (W - 2 * P) * (i < 0 ? (d < dates[0] ? 0 : 1) : i / (dates.length - 1)); };
    const Y = (v) => H - P - (H - 2 * P) * Math.max(0, v) / top;
    const val = (p) => (mode === "burnup" ? p[1] : p[2]);
    const ideals = ideal.map((p) => X(p[0]).toFixed(1) + "," + Y(mode === "burnup" ? a.committed - p[1] : p[1]).toFixed(1)).join(" ");
    const acts = actual.map((p) => X(p[0]).toFixed(1) + "," + Y(val(p)).toFixed(1)).join(" ");
    const colour = a.weather === "sunny" ? "#4BD38A" : "#F5A55A";
    let scope = "";
    if (mode === "burnup" && actual.length) scope = '<polyline points="' + actual.map((p) => X(p[0]).toFixed(1) + "," + Y(p[3]).toFixed(1)).join(" ") + " " + (W - P) + "," + Y(actual[actual.length - 1][3]).toFixed(1) +
      '" fill="none" stroke="#C7D0DB" stroke-width="1.5" stroke-dasharray="5 4" opacity=".6"/>';
    const last = actual[actual.length - 1];
    return '<svg class="sp-chart" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Sprint chart"><line x1="' + P + '" y1="' + (H - P) + '" x2="' + (W - P) + '" y2="' + (H - P) +
      '" stroke="rgba(255,255,255,.15)"/><polyline points="' + ideals + '" fill="none" stroke="rgba(255,255,255,.35)" stroke-width="8" stroke-linecap="round"/>' + scope +
      (acts ? '<polyline points="' + acts + '" fill="none" stroke="' + colour + '" stroke-width="3" stroke-linejoin="round"/>' : "") +
      (last ? '<circle cx="' + X(last[0]) + '" cy="' + Y(val(last)) + '" r="6" fill="' + colour + '" stroke="#fff" stroke-width="2"/>' : "") + "</svg>";
  }

  async function spFresh() {                      // the newest state before redrawing the panel
    try { const r = await fetch("/api/state", { cache: "no-store" }); S = await r.json(); } catch (e) { /* the next poll will do */ }
  }
  async function spPost(what, body) {
    SP.err = ""; SP.msg = "";
    const j = await post("/api/sprints/" + what, body);
    if (!j.ok) SP.err = j.error || "That did not work.";
    await spFresh();
    return j;
  }
  async function spAction(action) {
    const j = await post("/api/sprints/action", { action });
    SP.err = !j.ok && j.error ? j.error : "";
    await spFresh();
    sideKey = ""; renderSide(true);
  }

  async function readImport(apply) {
    const text = SP.tab === "csv" ? SP.file : SP.text;
    if (!text.trim()) { SP.err = SP.tab === "csv" ? "Choose a CSV file first." : "Paste the rows from Jira first (with the header line)."; sideKey = ""; renderSide(true); return; }
    const j = await spPost("import", { text, mapping: SP.mapping, sprintName: SP.sprintName, replace: SP.replace, dryRun: !apply });
    if (j.ok) {
      SP.result = j;
      if (apply && j.saved) {
        SP.msg = "Imported: " + j.count + " stories" + (j.newly_closed && j.newly_closed.length ? ", " + j.newly_closed.length + " newly closed. Save the check-in when you are ready." : ".");
        SP.result = null; SP.text = ""; SP.file = "";
      }
    }
    sideKey = ""; renderSide(true);
  }

  function importResultHtml(r) {
    if (!r) return "";
    let h = '<div class="sp-result">';
    if (r.needs_mapping) {
      h += '<p class="sp-q">' + esc(r.message) + "</p>";
      ["key", "points", "title", "status", "resolved"].forEach((f) => {
        const cur = SP.mapping[f] || (r.columns && r.columns[f]) || "";
        h += '<label class="fld small"><span>' + esc(FIELD_NAMES[f]) + (["key", "points"].includes(f) ? "" : " (optional)") + '</span><select data-map="' + f + '"><option value="">Not in this list</option>' +
          (r.headers || []).map((x) => "<option" + (x === cur ? " selected" : "") + ">" + esc(x) + "</option>").join("") + "</select></label>";
      });
      h += '<button id="spMapGo" class="btn2 primary small">Use these columns</button><p class="hint">SurplyLive remembers this for next time.</p></div>';
      return h;
    }
    h += "<p><b>" + esc(r.message) + "</b></p>";
    if ((r.sprints || []).length > 1) {
      h += '<label class="fld small"><span>Several sprints in this list. Keep only</span><select id="spOnly"><option value="">All rows</option>' +
        r.sprints.map((x) => "<option" + (x === SP.sprintName ? " selected" : "") + ">" + esc(x) + "</option>").join("") + "</select></label>";
    }
    h += '<ul class="sp-sum"><li>' + (r.added || []).length + " new</li><li>" + (r.changed || []).length + " changed</li><li>" + (r.newly_closed || []).length + " closed since the last check-in</li>" +
      (r.removed && r.removed.length ? "<li>" + r.removed.length + " removed</li>" : "") + "</ul>";
    if ((r.newly_closed || []).length) h += '<p class="hint">Closed: ' + r.newly_closed.slice(0, 12).map(esc).join(", ") + (r.newly_closed.length > 12 ? "…" : "") + "</p>";
    if ((r.errors || []).length) h += '<div class="sp-errs"><b>Rows that could not be read</b>' + r.errors.slice(0, 20).map((e) => "<div>Line " + e.row + ": " + esc(e.reason) + (e.text ? ' <span class="muted">' + esc(e.text) + "</span>" : "") + "</div>").join("") +
      (r.errors.length > 20 ? "<div>… and " + (r.errors.length - 20) + " more</div>" : "") + "</div>";
    h += '<label class="sp-check"><input id="spReplace" type="checkbox"' + (SP.replace ? " checked" : "") + "> This is the full sprint list (remove stories that are not in it)</label>";
    h += '<div class="row-btns"><button id="spApply" class="btn2 primary">Import ' + (r.imported || 0) + " stories</button><button id=\"spCancel\" class=\"btn2\">Cancel</button></div></div>";
    return h;
  }

  // team statistics for the panel: the whole team only, never per person
  function statsHtml(st) {
    if (!st) return "";
    const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const best = st.best ? days[new Date(st.best.date + "T12:00").getDay()] + " " + Number(st.best.date.slice(8)) + ": " + nfmt(st.best.points) + " pts" : "none yet";
    let trend = "";
    if (st.weekBefore != null) trend = st.week > st.weekBefore ? ' <span class="sp-up">▲ ' + nfmt(st.week - st.weekBefore) + "</span>" :
      st.week < st.weekBefore ? ' <span class="sp-down">▼ ' + nfmt(st.weekBefore - st.week) + "</span>" : "";
    const vals = (st.perDay || []).map((v) => (v == null ? null : v)), mx = Math.max(1, ...vals.filter((v) => v != null));
    const bars = vals.map((v, i) => '<i class="' + (v == null ? "future" : i === st.todayIndex ? "today" : "") + '" style="height:' + (v == null ? 4 : Math.max(2, Math.round(40 * v / mx))) + 'px" title="' + (v == null ? "" : nfmt(v) + " pts") + '"></i>').join("");
    return '<div class="grp">TEAM STATS</div><div class="sp-stats"><div><small>Last 7 days</small><b>' + nfmt(st.week) + trend + "</b></div><div><small>Stories</small><b>" +
      (st.weekStories == null ? "–" : st.weekStories) + "</b></div><div><small>Per day</small><b>" + nfmt(st.avgPerDay) + "</b></div><div><small>Streak</small><b>" + (st.streak || 0) + "</b></div></div>" +
      '<div class="sp-bars">' + bars + "</div>" +
      '<p class="hint">Best day ' + esc(best) + (st.biggest ? " · biggest story " + esc(st.biggest.key) + " (" + nfmt(st.biggest.points) + " pts)" : "") +
      (st.earlierAvg != null ? " · earlier sprints " + nfmt(st.earlierAvg) + " pts on average" : "") + ". Show it with “Team stats” above.</p>";
  }

  // the optional Jira connection (read-only; the token never comes back to the window)
  function jiraHtml(j) {
    let h = "";
    if (!j.url || !j.hasToken || SP.jEdit) {
      h += '<p class="hint" style="margin-top:0">Get your stories straight from Jira. You need a personal API token, no admin rights: in Jira Cloud go to ' +
        "id.atlassian.com, Security, API tokens, Create API token. A read-only token with scopes is best: the scopes are listed in the README. People are never fetched, and nothing is ever sent to Jira.</p>";
      h += field("Jira address", '<input id="spJUrl" type="text" value="' + esc(SP.jUrl != null ? SP.jUrl : j.url || "") + '" placeholder="yourcompany.atlassian.net">');
      h += field("Your email (Jira Cloud)", '<input id="spJEmail" type="text" inputmode="email" autocomplete="email" value="' + esc(SP.jEmail != null ? SP.jEmail : j.email || "") + '" placeholder="Leave empty for Jira Server with a personal access token">');
      h += field("API token", '<input id="spJToken" type="password" autocomplete="off" value="' + esc(SP.jToken) + '" placeholder="' + (j.hasToken ? "Saved. Type a new one to replace it." : "Paste your API token here") + '">');
      h += '<div class="row-btns"><button id="spJSave" class="btn2 small primary"' + (SP.jBusy ? " disabled" : "") + ">" + (SP.jBusy ? "Connecting…" : "Connect") + "</button>" +
        '<button id="spJCheck" class="btn2 small"' + (SP.jBusy ? " disabled" : "") + ">Check the connection</button>" +
        (SP.jEdit ? '<button id="spJEditCancel" class="btn2 small">Cancel</button>' : "") + (j.url || j.hasToken ? '<button id="spJForget" class="btn2 small">Disconnect</button>' : "") + "</div>";
      if (SP.jSteps) h += '<div class="sp-steps">' + SP.jSteps.map((st) => '<div class="' + (st.ok ? "ok" : "no") + '"><span>' + (st.ok ? "✓" : "✕") + "</span><div><b>" + esc(st.step) +
        "</b><br>" + esc(st.detail) + "</div></div>").join("") + '<p class="hint">You can select and copy this list to share it: it never contains your token.</p></div>';
      h += '<p class="hint">The token stays on this Mac (jira.json, readable by you only). It is never shown on screen.</p>';
      return h;
    }
    if (!j.board || SP.jBoards) {
      h += '<p class="sp-ok" style="margin-top:0">Connected to ' + esc(j.url.replace(/^https?:\/\//, "")) + ".</p>";
      h += '<div class="sp-row">' + field("Find your board", '<input id="spJBoardName" type="text" value="' + esc(SP.jBoardName) + '" placeholder="Part of the board name, or leave empty">') + "</div>";
      h += '<div class="row-btns"><button id="spJFind" class="btn2 small primary"' + (SP.jBusy ? " disabled" : "") + ">" + (SP.jBusy ? "Looking…" : "Find boards") + "</button>" +
        (j.board ? '<button id="spJBoardsCancel" class="btn2 small">Cancel</button>' : "") + "</div>";
      if (SP.jBoards) h += SP.jBoards.length ? '<div class="sp-boards">' + SP.jBoards.map((b) => '<button class="btn2 small" data-spjboard="' + b.id + '" data-name="' + esc(b.name) + '">' + esc(b.name) +
        (b.type && b.type !== "scrum" ? ' <span class="muted">(' + esc(b.type) + ")</span>" : "") + "</button>").join("") + "</div>" : SP.jSearched ? '<p class="hint">No boards found with that name.</p>' : "";
      return h;
    }
    h += '<div class="sp-jira"><div><small class="muted">Board</small><b>' + esc(j.board.name) + '</b></div><div class="sp-vbtns"><button id="spJBoards" class="btn2 small">Change board</button>' +
      '<button id="spJEdit" class="btn2 small">Connection</button></div></div>';
    h += '<div class="sp-row">' + field("Only stories with this label (optional)", '<input id="spJLabel" type="text" value="' + esc(j.label || "") + '" placeholder="For example: sprint-1">') + "</div>" +
      '<p class="hint" style="margin-top:-4px">Only used for a board without sprints, to keep the backlog out.</p>';
    h += '<label class="sp-check"><input id="spJCheckin" type="checkbox"' + (SP.jCheckin ? " checked" : "") + "> Also save today's check-in</label>";
    h += '<div class="row-btns"><button id="spJFetch" class="btn2 primary"' + (SP.jBusy ? " disabled" : "") + ">" + (SP.jBusy ? "Getting the stories…" : "Get stories from Jira") + "</button></div>";
    const r = SP.jResult;
    if (r) h += '<ul class="sp-sum"><li>' + (r.imported || 0) + " stories</li><li>" + (r.added || []).length + " new</li><li>" + (r.changed || []).length + " changed</li><li>" +
      (r.newly_closed || []).length + " closed since the last check-in</li>" + ((r.removed || []).length ? "<li>" + r.removed.length + " left the sprint</li>" : "") + "</ul>" +
      (r.new_sprint ? '<p class="hint">“' + esc(r.sprint) + "” is new here: it was made from Jira (name, dates and goal) and is the active sprint now. Its commitment is the total at this first fetch.</p>" : "") +
      (r.board_mode ? '<p class="hint">This board has no sprints, so the stories went into your SurplyLive sprint “' + esc(r.sprint) + "”: everything not done yet, plus what was finished since its start (" + esc(r.since) + "). Name, dates and goal stay as you set them.</p>" : "") +
      (r.checkin ? '<p class="hint">Check-in saved for ' + esc(r.checkin.date) + ".</p>" : "");
    h += '<p class="hint">Gets the active sprint of this board (or, for a board without sprints, its stories for your active SurplyLive sprint): key, summary, status, story points, created and resolved dates. Stream Deck: /sprint/jira (add ?checkin=1 to save the check-in too).</p>';
    return h;
  }

  // goal confidence: the team votes 1 to 5 (counts only)
  const CONF = ["Not at all", "Doubtful", "Maybe", "Likely", "Very sure"];
  function confidenceHtml(a) {
    const rounds = a.confidence || [], t = new Date();
    const today = t.getFullYear() + "-" + String(t.getMonth() + 1).padStart(2, "0") + "-" + String(t.getDate()).padStart(2, "0");
    const r = rounds.length && rounds[rounds.length - 1].date === today ? rounds[rounds.length - 1] : null;
    const before = rounds.filter((x) => x !== r).slice(-4);
    let h = '<div class="grp">GOAL CONFIDENCE</div><p class="hint" style="margin-top:0">“How sure are we to reach the sprint goal?” Show the vote and the team types 1 to 5 in the chat. ' +
      "Or add votes here (for people in the room).</p>";
    h += '<div class="sp-conf">' + [1, 2, 3, 4, 5].map((n) => '<button class="btn2 small" data-spvote="' + n + '" title="' + CONF[n - 1] + '"><b>' + n + "</b><small>" +
      ((r && r.counts[n - 1]) || 0) + "</small></button>").join("") + "</div>";
    h += '<div class="row-btns"><span class="muted small">' + (r ? "Today: " + r.n + " vote" + (r.n === 1 ? "" : "s") + ", average " + Number(r.avg).toFixed(1) + " / 5" : "No votes today yet") +
      (before.length ? " · before: " + before.map((x) => esc(x.date.slice(5)) + " " + Number(x.avg).toFixed(1)).join(", ") : "") + "</span>" +
      (r ? '<button id="spConfClear" class="btn2 small">Clear today</button>' : "") + "</div>";
    return h;
  }

  // value cards: what customers get, in their words
  function valuesHtml(a) {
    const vals = a.values || [];
    let h = '<div class="grp">VALUE CARDS (SPRINT REVIEW)</div><p class="hint" style="margin-top:0">What customers get from this sprint, in their words. Up to six, with an optional picture.</p>';
    h += vals.map((v, i) => '<div class="sp-value"><div><b>' + esc(v.text) + "</b>" + (v.detail ? '<div class="muted small">' + esc(v.detail) + "</div>" : "") +
      (v.image ? '<div class="small sp-pic">Picture added</div>' : "") + '</div><div class="sp-vbtns">' +
      '<button class="btn2 small" data-spv="up" data-id="' + esc(v.id) + '"' + (i === 0 ? " disabled" : "") + ' title="Move up">↑</button>' +
      '<button class="btn2 small" data-spv="down" data-id="' + esc(v.id) + '"' + (i === vals.length - 1 ? " disabled" : "") + ' title="Move down">↓</button>' +
      '<button class="btn2 small" data-spv="edit" data-id="' + esc(v.id) + '">Edit</button>' +
      '<label class="btn2 small">' + (v.image ? "New picture" : "Picture") + '<input type="file" accept="image/*" data-spvimg="' + esc(v.id) + '" hidden></label>' +
      (v.image ? '<button class="btn2 small" data-spv="nopic" data-id="' + esc(v.id) + '">No picture</button>' : "") +
      '<button class="btn2 small" data-spv="del" data-id="' + esc(v.id) + '" title="Remove">✕</button></div></div>').join("");
    if (vals.length < 6 || SP.vEdit) {
      h += field(SP.vEdit ? "Change this card" : "New card", '<input id="spVText" type="text" maxlength="90" value="' + esc(SP.vText) + '" placeholder="e.g. Customers can now pay with iDEAL">');
      h += field("One line more (optional)", '<input id="spVDetail" type="text" maxlength="140" value="' + esc(SP.vDetail) + '" placeholder="e.g. Checkout in one click, on phone and laptop">');
      h += '<div class="row-btns"><button id="spVSave" class="btn2 small primary">' + (SP.vEdit ? "Save card" : "Add card") + "</button>" +
        (SP.vEdit ? '<button id="spVCancel" class="btn2 small">Cancel</button>' : "") + "</div>";
    }
    return h;
  }

  // the stand-up wheel: who is in the sprint, and a card each, written before the session
  function teamHtml(a, d) {
    const team = a.team || [], su = S.standup || {}, on = has("standup") && S.effects.some((e) => e.name === "standup" && e.on);
    let h = '<div class="grp">STAND-UP DECK</div><p class="hint" style="margin-top:0">Who is in this sprint (first names), and what each person works on. The deck shuffles, one card flips to a name, then flips again into their story card. Nothing comes from Jira.</p>';
    h += team.map((p) => '<div class="sp-value"><div><b>' + esc(p.name) + "</b>" +
      ((p.items || []).length ? (p.items || []).map((x, i) => '<div class="muted small">' + (i + 1) + ". " + esc(x) + "</div>").join("") : '<div class="muted small">No card yet</div>') +
      (p.note ? '<div class="small sp-help">Needs help with: ' + esc(p.note) + "</div>" : "") +
      '</div><div class="sp-vbtns"><button class="btn2 small" data-spt="edit" data-id="' + esc(p.id) + '">Edit</button>' +
      '<button class="btn2 small" data-spt="del" data-id="' + esc(p.id) + '" title="Remove">✕</button></div></div>').join("");
    if (!team.length) {
      const earlier = (d.sprints || []).filter((x) => x.id !== a.id && (x.team || 0) > 0);
      if (earlier.length) h += '<div class="row-btns"><button class="btn2 small" id="spTCopy" data-from="' + esc(earlier[0].id) + '">Same people as ' + esc(earlier[0].name) + "</button></div>";
    }
    if (team.length < 16 || SP.tEdit) {
      h += field(SP.tEdit ? "Change this person" : "Add a person", '<input id="spTName" type="text" maxlength="24" value="' + esc(SP.tName) + '" placeholder="First name">');
      for (let i = 0; i < 3; i++) h += field(i === 0 ? "Working on (up to three lines; start with a story key like SL-12 to show it as a tag)" : "",
        '<input id="spTItem' + i + '" data-spti="' + i + '" type="text" maxlength="90" value="' + esc(SP.tItems[i] || "") + '" placeholder="' + ["e.g. SL-12 Login with the company account", "e.g. Reviewing the search change", "optional"][i] + '">');
      h += field("Needs help with (optional)", '<input id="spTNote" type="text" maxlength="90" value="' + esc(SP.tNote) + '" placeholder="e.g. Access to the test environment">');
      h += '<div class="row-btns"><button id="spTSave" class="btn2 small primary">' + (SP.tEdit ? "Save" : "Add") + "</button>" +
        (SP.tEdit ? '<button id="spTCancel" class="btn2 small">Cancel</button>' : "") + "</div>";
    }
    if (has("standup")) {
      h += '<div class="row-btns"><button class="btn2 small' + (on ? " show-on" : "") + '" data-spsu="/effect/standup">' + (on ? "Hide the deck" : "Show the deck") + "</button>" +
        '<button class="btn2 small primary" data-spsu="/effect/standup/spin"' + (su.spinning ? " disabled" : "") + ">Draw a card</button>" +
        '<button class="btn2 small" data-spsu="/effect/standup/reset">Everyone back</button></div>';
      if (on) h += '<p class="hint">' + (su.winner ? "On screen: " + esc(su.winner) + "'s story card. " : "") + (su.count || 0) + " still to go.</p>";
      h += '<p class="hint">Stream Deck: /sprint/standup (show / hide), /sprint/draw (draw a card), /sprint/everyone (everyone back). Icons: sprint-standup.png, sprint-draw.png and sprint-everyone.png in the stream-deck-icons folder.</p>';
    }
    return h;
  }

  // a picture made small in the window before it is sent (at most 1200 px wide)
  function smallPicture(file) {
    return new Promise((resolve, reject) => {
      const img = new Image(), url = URL.createObjectURL(file);
      img.onload = () => {
        const sc = Math.min(1, 1200 / img.width, 900 / img.height), c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(img.width * sc)); c.height = Math.max(1, Math.round(img.height * sc));
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        resolve(c.toDataURL("image/jpeg", 0.86));
      };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("bad picture")); };
      img.src = url;
    });
  }

  function renderSprints(body) {
    const d = S.sprint;
    $("sideTitle").textContent = "Sprints";
    if (!d) { body.innerHTML = '<p class="empty">The Road to success effect is not loaded.</p>'; return; }
    const list = d.sprints || [];
    const a = d.active;
    if (!SP.sel || !list.some((s) => s.id === SP.sel)) SP.sel = a ? a.id : (list[0] && list[0].id) || null;
    const cur = list.find((s) => s.id === SP.sel);
    let h = '<div class="sp-top"><select id="spSel" aria-label="Sprint">' + list.map((s) => '<option value="' + esc(s.id) + '"' + (s.id === SP.sel && !SP.creating ? " selected" : "") + ">" +
      esc(s.name) + (s.status === "active" ? " (active)" : "") + "</option>").join("") + '</select><button id="spNew" class="btn2 small">+ New sprint</button></div>';
    if (SP.err) h += '<p class="err">' + esc(SP.err) + "</p>";
    if (SP.msg) h += '<p class="sp-ok">' + esc(SP.msg) + "</p>";
    // details
    const v = SP.creating ? { name: "", goal: "", why: "", start: "", end: "", committed: "" } : (cur || {});
    h += '<div class="grp">' + (SP.creating ? "NEW SPRINT" : "SPRINT DETAILS") + "</div>";
    h += field("Name", '<input id="spName" type="text" maxlength="60" value="' + esc(v.name) + '" placeholder="e.g. Sprint 14">');
    h += field("Sprint goal", '<input id="spGoal" type="text" maxlength="120" value="' + esc(v.goal) + '" placeholder="On the finish flag">');
    h += field("Why it matters", '<input id="spWhy" type="text" maxlength="140" value="' + esc(v.why || "") + '" placeholder="e.g. So new customers can pay in one click">');
    h += '<div class="sp-row">' + field("Start", '<input id="spStart" type="date" value="' + esc(v.start) + '">') + field("End", '<input id="spEnd" type="date" value="' + esc(v.end) + '">') +
      field("Committed points", '<input id="spCommitted" type="number" min="0" step="0.5" value="' + esc(v.committed === "" ? "" : nfmt(v.committed)) + '">') + "</div>";
    if (SP.creating) {
      h += '<div class="row-btns"><button id="spCreate" class="btn2 primary">Create and make active</button><button id="spNewCancel" class="btn2">Cancel</button></div>';
    } else if (cur) {
      h += '<div class="row-btns"><button id="spSave" class="btn2 small primary">Save details</button>' + (cur.status === "active" ? '<button id="spClose" class="btn2 small">Close sprint</button>'
        : '<button id="spActivate" class="btn2 small">Make active</button><button id="spDelete" class="btn2 small">Delete</button>') + "</div>";
    }
    // the active sprint
    if (a && !SP.creating && cur && cur.id === a.id) {
      const n = a.now || {}, w = WEATHER[a.weather] || WEATHER.sunny;
      h += '<div class="grp">NOW</div><div class="sp-stats"><div><small>Total</small><b>' + nfmt(n.scope) + "</b></div><div><small>Done</small><b>" + nfmt(n.done) +
        "</b></div><div><small>Remaining</small><b>" + nfmt(n.remaining) + "</b></div><div><small>Days left</small><b>" + (n.daysLeft || 0) + "</b></div></div>";
      h += '<div class="sp-weather">' + wIcon(a.weather) + "<div><b>" + esc(w[0]) + '</b> <span class="muted">' + esc(w[1]) + "</span><div>" + esc((a.forecast || {}).message || "") + "</div></div></div>";
      h += chartSvg(a, (d.settings || {}).mode);
      // update data
      h += '<div class="grp">UPDATE DATA</div><div class="seg wide teal sp-tabs">' + [["jira", "Jira"], ["paste", "Paste"], ["csv", "CSV file"], ["manual", "Manual"]].map(([k, t]) =>
        '<button data-sptab="' + k + '" aria-pressed="' + (SP.tab === k) + '">' + t + "</button>").join("") + "</div>";
      if (SP.tab === "jira") {
        h += jiraHtml(d.jira || {});
      } else if (SP.tab === "paste") {
        h += '<textarea id="spText" class="sp-paste" placeholder="Copy the rows from a Jira list or a spreadsheet, with the header line, and paste them here.">' + esc(SP.text) + "</textarea>" +
          (SP.result ? importResultHtml(SP.result) : '<button id="spRead" class="btn2 primary small">Read the rows</button>');
      } else if (SP.tab === "csv") {
        h += '<label class="btn2 small sp-file">Choose a CSV file<input id="spFile" type="file" accept=".csv,.tsv,.txt,text/csv" hidden></label>' +
          (SP.file ? ' <span class="muted small">File loaded</span>' : "") + (SP.result ? importResultHtml(SP.result) : "") +
          '<p class="hint">In Jira: Filters, choose your sprint, then Export, CSV. Any columns are fine; people are never read.</p>';
      } else {
        h += '<div class="sp-row">' + field("Points done", '<input id="spDone" type="number" min="0" step="0.5" placeholder="' + nfmt(n.done) + '">') +
          field("or Remaining", '<input id="spRem" type="number" min="0" step="0.5" placeholder="' + nfmt(n.remaining) + '">') +
          field("Total (if changed)", '<input id="spScope" type="number" min="0" step="0.5" placeholder="' + nfmt(n.scope) + '">') + "</div>" +
          '<button id="spManual" class="btn2 primary small">Save check-in</button><p class="hint">Type the points done or the points remaining for today.</p>';
      }
      const last = (a.checkins || [])[(a.checkins || []).length - 1];
      if (SP.tab !== "manual" && SP.tab !== "jira") h += '<div class="row-btns"><button id="spCheckin" class="btn2 small amber"' + (a.stories ? "" : " disabled") + '>Save check-in</button><span class="muted small sp-last">' +
        (a.stories ? a.stories + " stories" : "No stories yet") + (last ? " · last check-in " + esc(last.date) : "") + "</span></div>";
      // on screen
      const step = d.step;
      h += '<div class="grp">ON SCREEN</div><div class="sp-moments">' +
        '<button class="btn2 small' + (d.on ? " show-on" : "") + '" data-spa="toggle">' + (d.on ? "Hide" : "Show (reveal)") + "</button>" +
        '<button class="btn2 small" data-spa="checkin">Check-in</button>' +
        '<button class="btn2 small" data-spa="next">' + (d.on && d.view === "value" ? (d.valueStep ? "Next card (" + d.valueStep.at + "/" + d.valueStep.of + ")" : "Cards one by one") :
          step ? (step.finished ? "Next: done" : "Next story (" + step.at + "/" + step.of + ")") : "Next story") + "</button>" +
        '<button class="btn2 small" data-spa="celebrate">Celebrate</button>' +
        '<button class="btn2 small' + (d.on && d.view === "gallery" ? " show-on" : "") + '" data-spa="gallery">Gallery</button>' +
        '<button class="btn2 small' + (d.on && d.view === "stats" ? " show-on" : "") + '" data-spa="stats">Team stats</button>' +
        '<button class="btn2 small' + (d.on && d.view === "confidence" ? " show-on" : "") + '" data-spa="confidence">Confidence vote</button>' +
        '<button class="btn2 small' + (d.on && d.view === "value" ? " show-on" : "") + '" data-spa="value">Value cards</button>' +

        '<button class="btn2 small' + (d.full ? " show-on" : "") + '" data-spa="fullscreen">Full screen</button></div>' +
        '<div class="seg wide sp-mode" style="margin-top:10px">' + [["burndown", "Burndown"], ["burnup", "Burnup"]].map(([k, t]) =>
          '<button data-spmode="' + k + '" aria-pressed="' + (((d.settings || {}).mode || "burndown") === k) + '">' + t + "</button>").join("") + "</div>";
      h += statsHtml(a.stats);
      h += confidenceHtml(a);
      h += valuesHtml(a);
      h += teamHtml(a, d);
      // settings
      const st = d.settings || {};
      h += '<details class="sp-settings"><summary>Settings</summary>' +
        field("Statuses that count as done", '<input id="spDoneList" type="text" value="' + esc((st.done_statuses || []).join(", ")) + '">') +
        '<div class="sp-row">' + field("Cloudy when behind by more than (%)", '<input id="spCloudy" type="number" min="0" max="100" value="' + Math.round((st.cloudy_behind || 0) * 100) + '">') +
        field("Storm when behind by more than (%)", '<input id="spStorm" type="number" min="0" max="100" value="' + Math.round((st.storm_behind || 0.15) * 100) + '">') + "</div>" +
        '<button id="spSetSave" class="btn2 small">Save settings</button></details>';
    } else if (!a && !SP.creating) {
      h += '<p class="hint">No active sprint. Make one with “New sprint”, or make a closed sprint active again.</p>';
      if ((d.jira || {}).ready) h += '<button id="spJFetch" class="btn2 small primary">Get the sprint from Jira</button>';
    }
    h += '<p class="hint">Stored on this Mac only (sprints.json). Scores are for the whole team: no names on screen.</p>';
    const keys = [["toggle", "Show / hide"], ["show", "Show (the road draws itself)"], ["hide", "Hide"], ["checkin", "Check-in moment"], ["next", "Next story"],
      ["celebrate", "Celebrate"], ["gallery", "Gallery of sprints"], ["stats", "Team stats"], ["confidence", "Goal confidence vote"], ["value", "Value cards"], ["value?step=1", "Value cards, one per Next story press"], ["vote?n=4", "Add a confidence vote by hand (n = 1 to 5)"], ["jira", "Get the stories from Jira"], ["jira?checkin=1", "Get the stories from Jira and save the check-in"], ["fullscreen", "Full screen / beside you"], ["mode", "Burndown / burnup"], ["save", "Save today's check-in (from the stories)"],
      ["standup", "Stand-up deck: show / hide"], ["draw", "Stand-up deck: draw a card"], ["everyone", "Stand-up deck: everyone back"]];
    const icons = { toggle: "sprint", show: "sprint", checkin: "sprint-checkin", next: "sprint-next", celebrate: "sprint-celebrate", gallery: "sprint-gallery",
      stats: "sprint-stats", confidence: "sprint-confidence", value: "sprint-value", "value?step=1": "sprint-value", jira: "sprint-jira", "jira?checkin=1": "sprint-jira",
      fullscreen: "sprint-fullscreen", mode: "sprint-mode", save: "sprint-save", standup: "sprint-standup", draw: "sprint-draw", everyone: "sprint-everyone" };
    h += '<details class="sp-settings"><summary>Stream Deck keys</summary><p class="hint" style="margin-top:0">Stream Deck: System → Website, “Access in background” on. Icons are in the stream-deck-icons folder (sprint-….png).</p>' +
      keys.map(([k, t]) => '<div class="sp-key"><span>' + esc(t) + (icons[k] ? ' <span class="muted small">· icon ' + icons[k] + ".png</span>" : "") + "</span><code>http://127.0.0.1:" + (S.port || 8765) + "/sprint/" + k + "</code></div>").join("") + "</details>";
    body.innerHTML = h;
    bindSprints(body, cur);
  }

  function bindSprints(body, cur) {
    const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
    const rerender = () => { sideKey = ""; renderSide(true); };
    const details = () => ({ name: $("spName").value, goal: $("spGoal").value, why: $("spWhy").value, start: $("spStart").value, end: $("spEnd").value, committed: $("spCommitted").value });
    on("spSel", "change", (e) => { SP.sel = e.target.value; SP.creating = false; SP.err = ""; SP.msg = ""; rerender(); });
    on("spNew", "click", () => { SP.creating = true; SP.err = ""; SP.msg = ""; rerender(); });
    on("spNewCancel", "click", () => { SP.creating = false; rerender(); });
    on("spCreate", "click", async () => {
      const v = details();
      if (!v.start || !v.end) { SP.err = "Choose a start and an end date."; rerender(); return; }
      const j = await spPost("create", v);
      if (j.ok) { SP.creating = false; SP.sel = j.id; SP.msg = "Sprint created. It is the active sprint now."; }
      rerender();
    });
    on("spSave", "click", async () => { const j = await spPost("update", Object.assign({ id: cur.id }, details())); if (j.ok) SP.msg = "Saved."; rerender(); });
    on("spClose", "click", () => askConfirm("Close this sprint?", "It moves to the gallery of closed sprints. You can make it active again later.", "Close sprint", async () => {
      const j = await spPost("close", { id: cur.id }); if (j.ok) SP.msg = "Sprint closed. It is in the gallery now."; rerender(); }));
    on("spActivate", "click", async () => { const j = await spPost("activate", { id: cur.id }); if (j.ok) SP.msg = "This is the active sprint now."; rerender(); });
    on("spDelete", "click", () => askConfirm("Delete this sprint?", "“" + cur.name + "” and its check-ins are removed for good.", "Delete", async () => {
      await spPost("delete", { id: cur.id }); SP.sel = null; rerender(); }));
    body.querySelectorAll("[data-sptab]").forEach((b) => b.addEventListener("click", () => { SP.tab = b.dataset.sptab; store.set("sprintTab", SP.tab); SP.result = null; SP.err = ""; rerender(); }));
    on("spText", "input", (e) => { SP.text = e.target.value; });
    on("spRead", "click", () => readImport(false));
    on("spFile", "change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const r = new FileReader();
      r.onload = () => { SP.file = String(r.result || ""); SP.result = null; readImport(false); };
      r.onerror = () => { SP.err = "That file could not be read."; rerender(); };
      r.readAsText(f);
    });
    body.querySelectorAll("[data-map]").forEach((s) => s.addEventListener("change", () => { SP.mapping[s.dataset.map] = s.value; }));
    on("spMapGo", "click", () => {
      body.querySelectorAll("[data-map]").forEach((s) => { SP.mapping[s.dataset.map] = s.value; });
      if (!SP.mapping.key || !SP.mapping.points) { SP.err = "Choose the columns for the issue key and the story points."; rerender(); return; }
      readImport(false);
    });
    on("spOnly", "change", (e) => { SP.sprintName = e.target.value; readImport(false); });
    on("spReplace", "change", (e) => { SP.replace = e.target.checked; readImport(false); });
    on("spApply", "click", () => readImport(true));
    on("spCancel", "click", () => { SP.result = null; rerender(); });
    on("spManual", "click", async () => {
      const done = $("spDone").value, rem = $("spRem").value, scope = $("spScope").value;
      if (done === "" && rem === "") { SP.err = "Type the points done, or the points remaining."; rerender(); return; }
      const j = await spPost("checkin", { done, remaining: done === "" ? rem : "", scope });
      if (j.ok) SP.msg = "Check-in saved for " + j.checkin.date + ": " + nfmt(j.checkin.done) + " done, " + nfmt(j.checkin.remaining) + " to go.";
      rerender();
    });
    on("spCheckin", "click", async () => {
      const j = await spPost("checkin", {});
      if (j.ok) SP.msg = "Check-in saved: " + nfmt(j.checkin.done) + " done, " + j.checkin.closed.length + " stories closed since the last one.";
      rerender();
    });
    body.querySelectorAll("[data-spa]").forEach((b) => b.addEventListener("click", () => spAction(b.dataset.spa)));
    const jira = async (payload, busy) => {
      SP.jBusy = true; rerender();
      const j = await spPost("jira", payload);
      SP.jBusy = false;
      return j;
    };
    on("spJSave", "click", async () => {
      const url = $("spJUrl").value.trim(), email = $("spJEmail").value.trim(), token = $("spJToken").value.trim();
      SP.jUrl = url; SP.jEmail = email; SP.jToken = token;
      if (!url) { SP.err = "Fill in your Jira address, like yourcompany.atlassian.net."; rerender(); return; }
      const j = await jira({ op: "save", url, email, token });
      if (j.ok) { SP.jEdit = false; SP.jBoards = null; SP.jUrl = SP.jEmail = null; SP.jToken = ""; SP.msg = "Connected to Jira."; }
      rerender();
    });
    on("spJCheck", "click", async () => {
      const url = $("spJUrl").value.trim(), email = $("spJEmail").value.trim(), token = $("spJToken").value.trim();
      SP.jUrl = url; SP.jEmail = email; SP.jToken = token;
      const j = await jira({ op: "diagnose", url, email, token });
      SP.jSteps = j.ok ? j.steps : null;
      rerender();
    });
    on("spJEdit", "click", () => { SP.jEdit = true; rerender(); });
    on("spJEditCancel", "click", () => { SP.jEdit = false; SP.jUrl = SP.jEmail = null; SP.jToken = ""; rerender(); });
    on("spJForget", "click", () => askConfirm("Disconnect from Jira?", "The address, email and token are removed from this Mac. Your sprints stay.", "Disconnect", async () => {
      const j = await spPost("jira", { op: "forget" }); if (j.ok) { SP.jEdit = false; SP.jBoards = null; SP.jResult = null; SP.msg = "Disconnected from Jira."; } rerender(); }));
    on("spJBoardName", "input", (e) => { SP.jBoardName = e.target.value; });
    on("spJBoardName", "keydown", (e) => { if (e.key === "Enter") $("spJFind").click(); });
    on("spJFind", "click", async () => { const j = await jira({ op: "boards", name: SP.jBoardName }); if (j.ok) { SP.jBoards = j.boards; SP.jSearched = true; } rerender(); });
    on("spJBoards", "click", () => { SP.jBoards = []; SP.jSearched = false; rerender(); });
    on("spJBoardsCancel", "click", () => { SP.jBoards = null; rerender(); });
    body.querySelectorAll("[data-spjboard]").forEach((b) => b.addEventListener("click", async () => {
      const j = await spPost("jira", { op: "board", id: b.dataset.spjboard, name: b.dataset.name });
      if (j.ok) { SP.jBoards = null; SP.jResult = null; SP.msg = "Board chosen. Press “Get stories from Jira”."; }
      rerender();
    }));
    on("spJLabel", "change", async (e) => { const j = await jira({ op: "label", label: e.target.value }); if (j.ok) SP.msg = e.target.value.trim() ? "Only stories with label “" + e.target.value.trim() + "”." : "All stories of the board."; rerender(); });
    on("spJCheckin", "change", (e) => { SP.jCheckin = e.target.checked; store.set("jiraCheckin", SP.jCheckin); });
    on("spJFetch", "click", async () => {
      const j = await jira({ op: "fetch", checkin: SP.jCheckin });
      if (j.ok) { SP.jResult = j; SP.sel = (S.sprint.active || {}).id || SP.sel; SP.creating = false; SP.tab = "jira"; SP.msg = j.message || "Stories fetched from Jira."; }
      rerender();
    });
    body.querySelectorAll("[data-spvote]").forEach((b) => b.addEventListener("click", async () => { await spPost("confidence", { vote: b.dataset.spvote }); rerender(); }));
    on("spConfClear", "click", () => askConfirm("Clear today's votes?", "Today's goal confidence round is removed. Earlier rounds stay.", "Clear", async () => {
      await spPost("confidence", { counts: [0, 0, 0, 0, 0] }); rerender(); }));
    on("spTName", "input", (e) => { SP.tName = e.target.value; });
    on("spTNote", "input", (e) => { SP.tNote = e.target.value; });
    body.querySelectorAll("[data-spti]").forEach((inp) => inp.addEventListener("input", () => { SP.tItems[+inp.dataset.spti] = inp.value; }));
    on("spTSave", "click", async () => {
      if (!SP.tName.trim()) { SP.err = "Type a first name."; rerender(); return; }
      const j = await spPost("team", { op: "save", id: SP.tEdit, name: SP.tName, items: SP.tItems, note: SP.tNote });
      if (j.ok) { SP.msg = SP.tEdit ? "Saved." : SP.tName.trim() + " added."; SP.tEdit = null; SP.tName = ""; SP.tItems = ["", "", ""]; SP.tNote = ""; }
      rerender();
    });
    on("spTCancel", "click", () => { SP.tEdit = null; SP.tName = ""; SP.tItems = ["", "", ""]; SP.tNote = ""; rerender(); });
    on("spTCopy", "click", async (e) => { const j = await spPost("team", { op: "copy", from: e.currentTarget.dataset.from }); if (j.ok) SP.msg = "Names copied. Write their cards."; rerender(); });
    body.querySelectorAll("[data-spt]").forEach((b) => b.addEventListener("click", async () => {
      const id = b.dataset.id, p = ((S.sprint.active || {}).team || []).find((x) => x.id === id) || {};
      if (b.dataset.spt === "edit") { SP.tEdit = id; SP.tName = p.name || ""; SP.tItems = [0, 1, 2].map((i) => (p.items || [])[i] || ""); SP.tNote = p.note || ""; rerender(); return; }
      askConfirm("Remove " + (p.name || "this person") + "?", "Their card is removed from this sprint.", "Remove", async () => { await spPost("team", { op: "delete", id }); rerender(); });
    }));
    body.querySelectorAll("[data-spsu]").forEach((b) => b.addEventListener("click", () => press(b.dataset.spsu)));
    on("spVText", "input", (e) => { SP.vText = e.target.value; });
    on("spVDetail", "input", (e) => { SP.vDetail = e.target.value; });
    on("spVSave", "click", async () => {
      if (!SP.vText.trim()) { SP.err = "Write what customers get, for example: Customers can now pay with iDEAL."; rerender(); return; }
      const j = await spPost("value", { op: "save", id: SP.vEdit, text: SP.vText, detail: SP.vDetail });
      if (j.ok) { SP.msg = SP.vEdit ? "Card saved." : "Card added."; SP.vEdit = null; SP.vText = ""; SP.vDetail = ""; }
      rerender();
    });
    on("spVCancel", "click", () => { SP.vEdit = null; SP.vText = ""; SP.vDetail = ""; rerender(); });
    body.querySelectorAll("[data-spv]").forEach((b) => b.addEventListener("click", async () => {
      const id = b.dataset.id, op = b.dataset.spv, card = ((S.sprint.active || {}).values || []).find((v) => v.id === id) || {};
      if (op === "edit") { SP.vEdit = id; SP.vText = card.text || ""; SP.vDetail = card.detail || ""; rerender(); return; }
      if (op === "del") { askConfirm("Remove this card?", "“" + (card.text || "") + "”", "Remove", async () => { await spPost("value", { op: "delete", id }); rerender(); }); return; }
      if (op === "nopic") await spPost("value", { op: "image", id, image: "" });
      else await spPost("value", { op: "move", id, step: op === "up" ? -1 : 1 });
      rerender();
    }));
    body.querySelectorAll("[data-spvimg]").forEach((inp) => inp.addEventListener("change", async () => {
      const f = inp.files && inp.files[0];
      if (!f) return;
      try {
        const j = await spPost("value", { op: "image", id: inp.dataset.spvimg, image: await smallPicture(f) });
        if (j.ok) SP.msg = "Picture added.";
      } catch (e) { SP.err = "That picture could not be read. Try a JPEG or PNG."; }
      rerender();
    }));
    body.querySelectorAll("[data-spmode]").forEach((b) => b.addEventListener("click", async () => { await spPost("settings", { mode: b.dataset.spmode }); rerender(); }));
    on("spSetSave", "click", async () => {
      const j = await spPost("settings", { doneStatuses: $("spDoneList").value, cloudy: $("spCloudy").value, storm: $("spStorm").value });
      if (j.ok) SP.msg = "Settings saved."; rerender();
    });
  }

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
    const order = ["choice", "poll", "quiz", "rating", "guess", "wheel", "words", "map", "sprint"];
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
    } else if (m === "sprint") {
      const a = d.active || {}, n = a.now || {}, w = WEATHER[a.weather] || WEATHER.sunny;
      h = head("Road to success", a.name || "") + '<div class="sp-stats"><div><small>Done</small><b>' + nfmt(n.done) + "</b></div><div><small>Remaining</small><b>" + nfmt(n.remaining) +
        "</b></div><div><small>Days left</small><b>" + (n.daysLeft || 0) + '</b></div><div><small>Weather</small><b class="sp-w">' + wIcon(a.weather, 26) + "</b></div></div>" +
        '<div class="q">' + esc((a.forecast || {}).message || "") + "</div>" +
        '<div class="m-actions"><button class="btn2 amber" data-act="/sprint/checkin">Check-in</button><button class="btn2" data-act="/sprint/next">' +
        (d.view === "value" ? (d.valueStep ? "Next card (" + d.valueStep.at + "/" + d.valueStep.of + ")" : "Cards one by one") :
          d.step ? (d.step.finished ? "Next: done" : "Next story (" + d.step.at + "/" + d.step.of + ")") : "Next story") +
        '</button><button class="btn2" data-act="/sprint/celebrate">Celebrate</button><button class="btn2" data-act="/sprint/gallery">' + (d.view === "gallery" ? "Back to the road" : "Gallery") +
        '</button><button class="btn2" data-act="/sprint/stats">' + (d.view === "stats" ? "Back to the road" : "Team stats") +
        '</button><button class="btn2" data-act="/sprint/confidence">' + (d.view === "confidence" ? "Back to the road" : "Confidence vote") +
        '</button><button class="btn2" data-act="/sprint/value">' + (d.view === "value" ? "Back to the road" : "Value cards") +
        '</button><button class="btn2" data-act="/sprint/fullscreen">' + (d.full ? "Beside me" : "Full screen") + '</button><button class="btn2" data-act="/sprint/mode">' +
        ((d.settings || {}).mode === "burnup" ? "Burndown" : "Burnup") + "</button></div>";
      void w;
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
