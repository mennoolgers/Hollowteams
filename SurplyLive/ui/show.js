/* Show mode: the calm control room during a session. Prepare mode is the full window.
   The preview, the "Now" controls and the chat are the same parts in both modes; this file
   moves them into the Show mode layout and back. On an iPad or phone it is always Show mode. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const SL = () => window.SurplyLive;
  let S = null;
  let mode = "show";
  let remote = false;
  try { mode = localStorage.getItem("surplylive-mode") || "show"; } catch (e) { /* private window */ }

  // ---- moving the shared parts between the two layouts -------------------------------------
  const parts = {
    preview: document.querySelector(".app > .body .preview"),
    now: $("nowShowing"),
    chat: $("chatPanel"),
    next: $("chatNext"),
  };
  const homes = {};
  for (const [k, el] of Object.entries(parts)) {
    homes[k] = document.createComment("home of " + k);
    el.parentNode.insertBefore(homes[k], el);
  }
  function place() {
    const show = mode === "show";
    if (show) {
      $("showPreviewSlot").insertBefore(parts.preview, $("showOnScreen"));
      $("showNowSlot").appendChild(parts.now);
      $("showRight").appendChild(parts.chat);
      $("chatFootSlot").appendChild(parts.next);         // a big "Next on screen" under the chat
    } else {
      for (const k of Object.keys(parts)) homes[k].parentNode.insertBefore(parts[k], homes[k].nextSibling);
    }
    document.body.classList.toggle("show-mode", show);
    $("showView").hidden = !show;
    for (const b of document.querySelectorAll("[data-mode]")) {
      if (b.closest(".mode-switch")) b.setAttribute("aria-pressed", b.dataset.mode === mode ? "true" : "false");
    }
    if (S) render();
  }
  const popout = document.body.classList.contains("chat-only");   // the pop-out chat window: never Show mode
  if (popout) mode = "prepare";
  function setMode(m) {
    if (popout) return;
    if (remote) m = "show";                 // the iPad / phone stays in Show mode
    mode = m === "prepare" ? "prepare" : "show";
    try { localStorage.setItem("surplylive-mode", mode); } catch (e) { /* fine */ }
    place();
  }
  for (const b of document.querySelectorAll("[data-mode]")) b.addEventListener("click", () => setMode(b.dataset.mode));
  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "m") { e.preventDefault(); setMode(mode === "show" ? "prepare" : "show"); }
  });

  // ---- buttons ---------------------------------------------------------------------------------
  $("showAir").addEventListener("click", () => S && SL().post("/api/live", { on: !S.wantLive }));
  $("showRec").addEventListener("click", () => S && SL().post("/api/record", { on: !(S.recording && S.recording.on) }));
  $("showMe").addEventListener("click", () => SL().press("/clear"));
  $("showPrev").addEventListener("click", () => SL().press("/timeline/prev"));
  $("showNext").addEventListener("click", () => SL().press("/timeline/next"));
  $("showWarn").addEventListener("click", () => setMode("prepare"));
  $("chatOnScreenHide").addEventListener("click", () => SL().post("/api/chat/hide"));

  // five little bars that show how loud the microphone is while recording
  function meter(el, level) {
    el.hidden = level === null || level === undefined;
    if (el.hidden) return;
    el.querySelectorAll("i").forEach((bar, k) => bar.classList.toggle("on", level > (k + 0.5) / 6));
  }
  window.SurplyLiveMeter = meter;

  const mmss = (s) => {
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(sec).padStart(2, "0");
  };
  const chatReading = () => !!S.chat && S.chat.startsWith("reading");
  const chatSource = () => (/teams/i.test(S.chat || "") ? (/edge/i.test(S.chat) ? "Teams (Edge)" : "Teams") : /zoom/i.test(S.chat || "") ? "Zoom" : "");

  // ---- drawing -----------------------------------------------------------------------------------
  function render() {
    renderChatExtras();
    if (mode === "show") renderShow(); else renderReady();
  }

  function renderShow() {
    // status line
    const live = S.live;
    $("showAir").className = "s-chip " + (live ? "live" : "");
    $("showAirText").textContent = live ? "ON AIR" : S.wantLive ? "Starting..." : "OFF AIR · Go live";
    const rec = S.recording || {};
    const noSound = rec.on && !!rec.notice;
    $("showRec").className = "s-chip " + (rec.on ? "rec" : "") + (noSound ? " no-sound" : "");
    $("showRecText").textContent = rec.on ? "REC " + mmss(rec.seconds) + (noSound ? " · no sound" : "") : "Record";
    $("showRec").title = noSound ? rec.notice : rec.on ? "Recording" + (rec.mic ? " with " + rec.mic : "") + " (click to stop)" : "Start recording";
    meter($("showMeter"), rec.on && !noSound ? rec.level : null);
    const p = S.people;
    const count = p && p.count !== null && p.count !== undefined ? p.count : null;
    $("showPeople").hidden = count === null;
    $("showPeople").innerHTML = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.8 14.2c2.3.1 4 1.6 4.6 4.3"/></svg><b>' +
      esc(count === null ? "" : count) + "</b> in the call";
    $("showChat").className = "s-chip " + (chatReading() ? "ok" : "warn");
    $("showChatText").textContent = chatReading() ? chatSource() + " chat" : "Chat not read";
    $("showChat").title = S.chat || "";
    const probs = S.problems || [];
    $("showWarn").hidden = !probs.length;
    $("showWarn").textContent = "⚠ " + probs.length;
    $("showWarn").title = probs.join("\n") + "\n\n(click for Prepare mode)";
    if (S.liveSeconds !== null && S.liveSeconds !== undefined) {
      $("showClockLabel").textContent = "ON AIR";
      $("showClock").textContent = mmss(S.liveSeconds);
    } else {
      const d = new Date();
      $("showClockLabel").textContent = "TIME";
      $("showClock").textContent = d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
    }
    $("modeSwitch").hidden = remote;

    // what the audience sees now
    const on = S.effects.filter((e) => e.on && e.kind === "toggle" && e.name !== "highlight").map((e) => e.title);
    if (S.highlighted) on.push("Chat message");
    const chips = on.length ? '<span><em>On screen:</em> ' + esc(on[0]) + "</span>" + on.slice(1).map((t) => "<span>" + esc(t) + "</span>").join("")
      : "<span><em>On screen:</em> just you</span>";
    if ($("showOnScreen").innerHTML !== chips) $("showOnScreen").innerHTML = chips;
    $("showPreviewSlot").classList.toggle("on-air", live);

    // timeline: before, now, next
    const tl = S.timeline || { scenes: [], index: -1, name: "" };
    const n = tl.scenes.length, i = tl.index;
    $("showTlLabel").textContent = n ? "TIMELINE · " + tl.name.toUpperCase() + (i >= 0 ? " · SCENE " + (i + 1) + " OF " + n : " · NOT STARTED") :
      "NO TIMELINE YET · MAKE ONE IN PREPARE MODE";
    const track = Array.from({ length: n }, (_, k) => '<i class="' + (k < i ? "done" : k === i ? "cur" : "") + '" title="' +
      esc((k + 1) + ". " + tl.scenes[k].name) + '"></i>').join("");
    if ($("showTrack").innerHTML !== track) $("showTrack").innerHTML = track;
    const card = (k, nameId, infoId, empty) => {
      const sc = k >= 0 && k < n ? tl.scenes[k] : null;
      $(nameId).textContent = sc ? (k + 1) + " · " + sc.name : empty;
      $(infoId).textContent = sc ? SL().describe(sc) : "";
      return !!sc;
    };
    $("showPrev").disabled = !card(i - 1, "showPrevName", "showPrevInfo", "Start");
    card(i, "showNowName", "showNowInfo", n ? "Not started yet" : "No scenes");
    if (i < 0 && n) $("showNowInfo").textContent = "Next (or your Stream Deck) starts scene 1";
    $("showNext").disabled = !card(i + 1, "showNextName", "showNextInfo", n ? "End of the timeline" : "");

    // speaker notes of this scene (and a peek at the next one)
    const nowNotes = i >= 0 && i < n ? (tl.scenes[i].notes || "") : "";
    const nextNotes = i + 1 < n ? (tl.scenes[i + 1].notes || "") : "";
    $("showNotes").hidden = !nowNotes && !nextNotes;
    $("showNotesText").textContent = nowNotes || "No notes for this scene.";
    $("showNotesText").classList.toggle("empty", !nowNotes);
    $("showNotesNext").textContent = nextNotes ? "Next: " + nextNotes.split("\n")[0] : "";
  }

  // the message on screen pinned above the chat, and a clear "next" button
  function renderChatExtras() {
    const feed = S.chatFeed || [];
    const shown = S.highlighted ? feed.find((m) => m.id === S.highlighted) : null;
    $("chatOnScreen").hidden = !shown;
    if (shown) $("chatOnScreenText").textContent = shown.name + ": " + shown.text;
    const queue = (S.queue || []).filter((id) => id !== S.highlighted);
    const next = queue.length ? feed.find((m) => m.id === queue[0]) : null;
    const btn = $("chatNext");
    btn.classList.toggle("primary-next", mode === "show");
    if (mode === "show") {
      btn.textContent = next ? "Next on screen (" + next.name.split(" ")[0] + ")" : "Next on screen (none selected)";
      btn.disabled = !next && !shown;
    } else {
      btn.disabled = false;
    }
  }

  // Prepare mode: the session summary card
  let sumArmed = false;
  async function summaryPost(path) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" }, body: "{}" });
    return r.json();
  }
  $("sumView").addEventListener("click", async () => {
    let res = { opened: false };
    try { res = await summaryPost("/api/summary/open"); } catch (e) { /* open it here instead */ }
    if (!res.opened) window.open("/summary", "_blank");
  });
  $("sumSave").addEventListener("click", async () => {
    const res = await summaryPost("/api/summary/save");
    $("sumMsg").hidden = false;
    $("sumMsg").innerHTML = "Saved: <b>" + esc(res.file) + '</b> in the summaries folder. <button class="link-btn mac-only" data-open2="summaries">Open folder</button>';
    const b = $("sumMsg").querySelector("[data-open2]");
    if (b) b.addEventListener("click", () => SL().post("/api/open", { what: "summaries" }));
  });
  $("sumNew").addEventListener("click", async () => {
    if (!sumArmed) {
      sumArmed = true;
      $("sumNew").textContent = "Sure? Click again";
      setTimeout(() => { sumArmed = false; $("sumNew").textContent = "New session"; }, 4000);
      return;
    }
    sumArmed = false;
    $("sumNew").textContent = "New session";
    await summaryPost("/api/summary/new");
    $("sumMsg").hidden = false;
    $("sumMsg").textContent = "Started a new session: results from now on.";
  });

  // Prepare mode: a short checklist instead of warnings during the session
  function renderReady() {
    const ss = S.session;
    if (ss) $("sumInfo").textContent = "since " + ss.since + " · " + ss.activities + " activities · " + ss.questions + " questions";
    const items = [];
    const okIf = (ok, good, bad) => items.push([ok, ok ? good : bad]);
    okIf(!!S.camera && !!S.cameraSize, "Camera: " + (S.camera || ""), S.camera ? "Camera chosen, no picture yet: " + S.camera : "No camera chosen");
    const obsProblem = (S.problems || []).find((p) => /OBS|virtual camera/i.test(p));
    okIf(!obsProblem, S.live ? "On air through OBS Virtual Camera" : "Output: OBS Virtual Camera (press Go live to test)", obsProblem || "");
    okIf(chatReading(), "Chat is being read: " + chatSource(), "Chat: " + (S.chat ? (S.chat.startsWith("allow") ? "macOS permission needed (Accessibility)" : S.chat) : "off"));
    const tl = S.timeline || { scenes: [] };
    okIf(tl.scenes.length > 0, "Timeline: " + tl.name + " · " + tl.scenes.length + " scenes", "No timeline scenes yet");
    const decks = (S.slides && S.slides.decks) || [];
    const missing = [...new Set(tl.scenes.map((sc) => sc.slides && sc.show.includes("slides") ? sc.slides.deck : "")
      .filter((d) => d && !decks.includes(d)))];
    for (const d of missing) items.push([false, "Slides deck “" + d + "” is not in the slides folder"]);
    const mic = S.recording && S.recording.micStatus;
    if (mic) {
      if (!mic.sound) items.push([true, "Recording without sound (switched off in Settings)"]);
      else if (!mic.app_ok) items.push([false, "Recordings get no sound yet: double-click make_app_mac.command once"]);
      else if (mic.permission === "denied") items.push([false, "Microphone not allowed: System Settings > Privacy & Security > Microphone > SurplyLive on"]);
      else if (mic.permission === "ask") items.push([false, "Microphone: macOS asks the first time you press Record (click OK)"]);
      else items.push([true, "Microphone for recording: " + (mic.name || "default")]);
    }
    if (S.recording && S.recording.error) items.push([false, S.recording.error]);
    for (const p of S.problems || []) {
      if (p !== obsProblem && !items.some((it) => it[1] === p)) items.push([false, p]);
    }
    const html = items.map(([ok, text]) => '<li class="' + (ok ? "ok" : "warn") + '"><span class="mark">' + (ok ? "✓" : "!") + "</span>" + esc(text) + "</li>").join("");
    if ($("readyList").innerHTML !== html) $("readyList").innerHTML = html;
  }

  document.addEventListener("surplylive-state", (e) => {
    S = e.detail;
    if (!!S.remoteView !== remote) {
      remote = !!S.remoteView;
      if (remote) setMode("show");
    }
    render();
  });
  place();
})();
