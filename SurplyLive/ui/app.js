// SurplyLive control window: shows the app's state and sends your clicks to it.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let S = null;            // latest state from the app
  let busy = false;

  // ---- talking to the app ------------------------------------------------
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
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
      document.dispatchEvent(new CustomEvent("surplylive-state", { detail: S }));   // Show mode (show.js)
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
    poll: '<path d="M5 20V11M12 20V5M19 20v-6"/>',
    quiz: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.3M12 17v.01"/>',
    rating: '<path d="M4 16h16"/><circle cx="14" cy="16" r="2.5"/><path d="M6 12v-2M10 12V8M14 11V6M18 12V9"/>',
    words: '<path d="M4 9h7M4 14h11M4 19h6"/><path d="M15 5h5M17 10h3"/>',
    guess: '<rect x="2.5" y="12" width="19" height="6" rx="1"/><path d="M6 12v2.5M9.5 12v1.5M13 12v2.5M16.5 12v1.5M20 12v2.5"/><path d="M12 3v6M10 7l2 2 2-2"/>',
    wheel: '<path d="M3 20a9 9 0 0 1 18 0"/><path d="M12 20V11M12 20l-6.4-6.4M12 20l6.4-6.4M12 20H3M12 20h9"/><path d="M10.5 6.5h3L12 9z"/>',
    people: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.8 14.2c2.3.1 4 1.6 4.6 4.3"/>',
    map: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
    countdown: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M10 2h4"/>',
    logo: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="6" y="7" width="5" height="5" rx="1"/>',
    highlight: '<path d="M4 5h16v11H9l-5 4z"/><path d="M12 8.5v.01M12 11v2"/>',
    preshow: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 1.5M9 2h6"/><path d="M19 4l1.5-1.5"/>',
    glow: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    other: '<path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  };
  const svg = (name) => '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + (ICON[name] || ICON.other) + "</svg>";

  const GROUPS = [
    ["Scenes", ["preshow", "slides", "brb"]],
    ["Moments", ["poll", "quiz", "rating", "map", "words", "guess", "wheel"]],
    ["Overlays", ["countdown", "logo", "people"]],
  ];
  const KIND = { preshow: "Countdown + music", slides: "Scene", brb: "Scene", 
                 poll: "Chat answers", map: "Chat places", words: "Chat words", quiz: "A to D answers", rating: "1 to 10 scale", wheel: "Picks someone", guess: "Number guesses", logo: "Overlay", people: "Live count" };
  const PRESETS = [3, 5, 10, 15];

  // ---- building the parts that depend on the effect list ----------------------
  let builtFor = "";
  function buildEffects() {
    const names = S.effects.filter((e) => e.scene !== false).map((e) => e.name);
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

  // A live number on a tile while the effect is on screen, e.g. "12 answers".
  function liveNote(name) {
    const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
    if (name === "quiz" && S.quiz) return plural(S.quiz.votes, "answer", "answers") + (S.quiz.revealed ? " · revealed" : "");
    if (name === "rating" && S.rating) return S.rating.average === null ? "No answers yet" : "Average " + S.rating.average.toFixed(1);
    if (name === "words" && S.words) return plural(S.words.words, "word", "words");
    if (name === "map" && S.map) return plural(S.map.people, "person", "people");
    if (name === "poll" && S.poll) return S.poll.yes + " yes · " + S.poll.no + " no";
    if (name === "people" && S.people) return S.people.count === null || S.people.count === undefined ? "On · number?" : S.people.count + " in the call";
    if (name === "guess" && S.guess) return S.guess.step === "winner" && S.guess.winner ? "Closest: " + S.guess.winner.name : plural(S.guess.count, "guess", "guesses");
    if (name === "wheel" && S.wheel) return S.wheel.spinning ? "Spinning…" : S.wheel.winner ? S.wheel.winner : plural(S.wheel.count, "name", "names");
    if (name === "slides" && S.slides && S.slides.count) return "Slide " + (S.slides.index + 1) + " of " + S.slides.count;
    return "";
  }

  function renderRecording() {
    const r = S.recording;
    if (!r) return;
    const mmss = (s) => Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
    $("recBtn").classList.toggle("is-rec", r.on);
    $("recLabel").textContent = r.on ? "Stop recording · " + mmss(r.seconds) : "Record";
    if (window.SurplyLiveMeter) window.SurplyLiveMeter($("recMeter"), r.on && !r.notice ? r.level : null);
    $("recBtn").title = r.on && r.mic ? "Recording with " + r.mic : "Record what goes to the meeting, with your voice";
    if (r.on) $("statusText").textContent += "  ·  ● REC " + mmss(r.seconds);
    const text = r.error || (r.on ? r.notice || "" : r.last ? "Saved: " + r.last : "");
    $("recNote").hidden = !text;
    $("recNote").classList.toggle("bad", !!r.error || (r.on && !!r.notice));
    $("recText").textContent = text;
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
    renderRecording();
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
      const live = fx.on ? liveNote(fx.name) : "";
      const sub = fx.on ? (live || "On") : fx.name === "countdown" ? S.timerMinutes + " min" :
        fx.name === "people" && S.people && S.people.count !== null && S.people.count !== undefined ? S.people.count + " in the call" :
        (KIND[fx.name] || (fx.kind === "toggle" ? "On / off" : "Plays once"));
      b.querySelector(".s").textContent = sub;
    }
    renderPresets();
    renderSlides();
    renderPoll();
    renderMap();
    renderWords();
    renderWheel();
    renderGuess();
    renderQuiz();
    renderRating();
    renderChatState();
    renderPeople();
    renderNowShowing();
    renderTimeline();
    renderChat();
    renderTabs();

    // Status bar
    const chat = S.chat;
    const reading = !!chat && chat.startsWith("reading");
    $("chatFoot").className = "foot-item " + (reading ? "ok" : chat ? "warn" : "");
    $("chatFootText").textContent = "Chat: " + (chat || "off");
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
  // Scroll a horizontal strip (scenes, thumbnails) so an item is visible, without moving the page.
  function showInStrip(strip, item) {
    if (!strip || !item) return;
    const left = item.offsetLeft - strip.offsetLeft, right = left + item.offsetWidth;
    if (left < strip.scrollLeft) strip.scrollLeft = left - 8;
    else if (right > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = right - strip.clientWidth + 8;
  }

  function renderSlides() {
    const sl = S.slides;
    $("slidesPanel").hidden = !sl;
    if (!sl) return;
    fillSelect($("deckSel"), sl.decks, sl.deck, "No decks in the slides folder");
    $("slideCount").textContent = sl.count ? (sl.index + 1) + " / " + sl.count : "– / –";
    $("prevBtn").disabled = !sl.count || sl.index <= 0;
    $("nextBtn").disabled = !sl.count || sl.index >= sl.count - 1;
    // no slides at all: a one-line panel instead of empty thumbnails and options
    $("slidesPanel").classList.toggle("is-empty", !sl.count && !(sl.decks && sl.decks.length));
    const msg = sl.count ? "" : sl.message;
    $("slidesMsg").hidden = !msg;
    $("slidesMsgText").textContent = msg === "No slides yet" || /No slides yet/.test(msg)
      ? "No slides yet. Export your deck as PDF and put it in the slides folder." : msg;

    for (const k of ["orientation", "animation"]) {
      const seg = $(k === "orientation" ? "shapeSeg" : "animSeg");
      for (const b of seg.querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.value === sl[k] ? "true" : "false");
    }
    for (const b of document.querySelectorAll(".switch[data-key]")) b.setAttribute("aria-checked", sl[b.dataset.key] ? "true" : "false");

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
      showInStrip(box, cur);
    }
  }

  function renderChatState() {
    const reading = !!S.chat && S.chat.startsWith("reading");
    $("chatState").className = "chat-state " + (reading ? "ok" : "warn");
    $("chatText").textContent = reading ? S.chat.charAt(0).toUpperCase() + S.chat.slice(1) : (S.chat ? (S.chat.startsWith("allow") ? "Chat: macOS permission needed (see the message at the top)" : S.chat) : "Chat reader off");
  }

  function renderNowShowing() {
    const cards = ["pollCard", "quizCard", "ratingCard", "wordsCard", "guessCard", "wheelCard", "peopleCard", "mapCard"];
    $("nowShowing").hidden = cards.every((id) => $(id).hidden);
    document.body.classList.toggle("has-now", !$("nowShowing").hidden);
  }

  function renderGuess() {
    const g = S.guess;
    $("guessCard").hidden = !(g && g.on);
    if (!g || !g.on) return;
    $("guessCount").textContent = g.count;
    $("guessQ").textContent = (g.of > 1 ? g.n + "/" + g.of + ". " : "") + (g.question || "(asked out loud)");
    const closest = g.closest ? " · closest now: " + g.closestName + ", " + g.closest : "";
    $("guessSecret").textContent = "Only you see this: the answer is " + g.answer + closest;
    const next = $("guessNext");
    next.textContent = g.step === "ask" ? "Reveal the number" : g.step === "reveal" ? "Show the closest" : "Closest is named";
    next.disabled = g.step === "winner";
    $("guessLock").textContent = g.closed && g.step === "ask" ? "Reopen" : "Lock in";
    $("guessHide").textContent = g.hidden ? "Show guesses" : "Hide guesses";
    $("guessLock").disabled = $("guessHide").disabled = g.step !== "ask";
    $("guessBack").disabled = g.step === "ask";
    $("guessArmed").textContent = g.armed === "next" ? "Stream Deck: press again within 4 seconds to " + (g.step === "ask" ? "reveal the number." : "show the closest.")
      : g.armed === "round" ? "Stream Deck: press again within 4 seconds for a new round." : "";
    const list = $("guessList");
    const sig = JSON.stringify(g.guesses) + g.step;
    if (list.dataset.sig === sig) return;
    list.dataset.sig = sig;
    list.textContent = "";
    g.guesses.forEach((r) => {
      const li = document.createElement("li");
      li.className = r.out ? "out" : "";
      const who = document.createElement("span");
      who.className = "who";
      who.textContent = r.name;
      const what = document.createElement("span");
      what.className = "what";
      what.textContent = r.guess + " · " + r.off;
      const b = document.createElement("button");
      b.className = "ghost small";
      b.textContent = r.out ? "Let back in" : "Sit out";
      b.addEventListener("click", () => press("/effect/guess/sitout?name=" + encodeURIComponent(r.name)));
      li.append(who, what, b);
      list.appendChild(li);
    });
  }

  function renderWheel() {
    const w = S.wheel;
    $("wheelCard").hidden = !(w && w.on);
    if (!w || !w.on) return;
    $("wheelCount").textContent = w.count;
    $("wheelWinner").textContent = w.spinning ? "Spinning…" : w.winner ? "Winner: " + w.winner : w.question;
    $("wheelSpin").disabled = w.spinning || w.count < 2;
    $("wheelRemove").disabled = !w.winner || w.spinning;
    $("wheelHint").textContent = !w.names.length
      ? "No names yet. Open the Participants panel in Zoom (or People in Teams), or add names below."
      : w.fromCall ? "Tap a name to leave that person out. Gold: already won and taken off."
      : "Only chat names so far. Teams: press Get names from Teams. Zoom: open the Participants panel.";
    if (w.namesNote) $("wheelHint").textContent += " (" + w.namesNote + ")";
    const box = $("wheelNames");
    const sig = w.names.map((n) => n.name + ":" + n.state).join("|");
    if (box.dataset.sig === sig) return;
    box.dataset.sig = sig;
    box.textContent = "";
    w.names.forEach((n) => {
      const b = document.createElement("button");
      b.className = "chip " + n.state;
      b.textContent = n.name;
      b.title = n.state === "left" ? "On the 'never pick' list in Settings"
        : n.state === "won" ? "Already won: tap to put back on the wheel"
        : n.state === "off" ? "Left out: tap to put back on the wheel" : "Tap to leave out";
      b.setAttribute("aria-pressed", n.state === "on" ? "true" : "false");
      b.disabled = n.state === "left";
      b.addEventListener("click", () => press("/effect/wheel/tap?name=" + encodeURIComponent(n.name)));
      box.appendChild(b);
    });
  }

  function renderPoll() {
    const p = S.poll;
    $("pollCard").hidden = !(p && p.on);
    if (!p || !p.on) return;
    $("pollQ").textContent = p.question;
    const box = $("pollStyles");
    const sig = (p.styles || []).map((s) => s.name).join() + "|" + p.style;
    if (box.dataset.sig !== sig) {
      box.dataset.sig = sig;
      box.innerHTML = "";
      (p.styles || []).forEach((s) => {
        const b = document.createElement("button");
        b.textContent = s.title;
        b.className = "chip" + (s.name === p.style ? " on" : "");
        b.setAttribute("aria-pressed", s.name === p.style ? "true" : "false");
        b.addEventListener("click", () => press("/effect/poll/style?style=" + s.name));
        box.appendChild(b);
      });
    }
    const total = p.yes + p.no;
    const pct = (n) => (total ? Math.round((n / total) * 100) : 0);
    $("yesTxt").textContent = p.yes + " · " + pct(p.yes) + "%";
    $("noTxt").textContent = p.no + " · " + pct(p.no) + "%";
    $("yesBar").style.width = pct(p.yes) + "%";
    $("noBar").style.width = pct(p.no) + "%";
  }

  function renderQuiz() {
    const q = S.quiz;
    $("quizCard").hidden = !(q && q.on);
    if (!q || !q.on) return;
    const sel = $("quizSel");
    const opts = q.questions.map((t, i) => (i + 1) + ". " + t).join("\n");
    if (sel.dataset.opts !== opts) {
      sel.dataset.opts = opts;
      sel.innerHTML = q.questions.map((t, i) => '<option value="' + (i + 1) + '">' + (i + 1) + ". " + esc(t) + "</option>").join("");
    }
    if (document.activeElement !== sel) sel.value = String(q.index + 1);
    $("quizVotes").textContent = q.votes;
    const total = Math.max(1, q.counts.reduce((a, b) => a + b, 0));
    const html = q.answers.map((a, i) => '<li class="' + (q.revealed && i === q.correct ? "is-right" : "") + '"><i class="fill" style="width:' +
      Math.round(100 * q.counts[i] / total) + '%"></i><span>' + "ABCDEF"[i] + ". " + esc(a) + (i === q.correct ? " ✓" : "") +
      "</span><b>" + q.counts[i] + "</b></li>").join("");
    if ($("quizRows").innerHTML !== html) $("quizRows").innerHTML = html;
    $("quizReveal").textContent = q.revealed ? "Hide answer" : "Reveal answer";
    $("quizRight").textContent = q.revealed ? (q.rightCount ? "Right (" + q.rightCount + "): " + q.right.join(", ") : "Nobody had it right.") :
      (q.on ? "People type A, B, C or D in the chat. ✓ marks the right answer (only you see it here)." :
       "Quiz is off. Switch it on in Effects, a scene or the Stream Deck.");
  }

  function renderRating() {
    const r = S.rating;
    $("ratingCard").hidden = !(r && r.on);
    if (!r || !r.on) return;
    $("ratingQ").textContent = r.question;
    $("ratingAvg").textContent = r.average === null ? "?" : r.average.toFixed(1);
    $("ratingN").textContent = r.answers;
    $("ratingBefore").textContent = r.before ? "Round " + r.round + ". Before: " + Number(r.before.avg).toFixed(1) +
      " (" + r.before.n + " answers)" + (r.average !== null ? ", change " + (r.average - r.before.avg >= 0 ? "+" : "") +
      (r.average - r.before.avg).toFixed(1) : "") + "." :
      "Ask again later with “Ask again (compare)” to show the change.";
  }

  function renderWords() {
    const w = S.words;
    $("wordsCard").hidden = !(w && w.on);
    if (!w || !w.on) return;
    $("wordsPeople").textContent = w.people;
    $("wordsCount").textContent = w.words;
    $("wordsQ").textContent = w.question;
    $("wordsEmpty").hidden = w.words > 0;
    $("wordsEmpty").textContent = w.on ? "Waiting for words: people type one word in the chat." :
      "Word cloud is off. Switch it on in Effects, a scene or the Stream Deck.";
    const html = w.top.map((t) => "<li><span>" + esc(t.word) + "</span><b>" + t.count + "</b></li>").join("");
    if ($("wordsTop").innerHTML !== html) $("wordsTop").innerHTML = html;
  }

  function renderPeople() {
    const p = S.people;
    // only when it needs you: the count is not found, or you typed your own number
    $("peopleCard").hidden = !(p && p.on && (p.manual || p.auto === null || p.auto === undefined));
    if ($("peopleCard").hidden) return;
    $("peopleCount").textContent = p.count === null || p.count === undefined ? "?" : p.count;
    $("peopleSource").textContent = p.manual ? "Your own number (press Automatic to read it from the meeting again)." :
      (p.auto !== null && p.auto !== undefined ? "Read from " + (p.source || "the meeting") + " every few seconds." :
       "Not found yet: open Zoom or Teams. Teams shows it once the People button has a number, or with the People panel open.");
  }

  function renderMap() {
    const m = S.map;
    $("mapCard").hidden = !(m && m.on);
    if (!m || !m.on) return;
    for (const b of $("mapSeg").querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.value === m.area ? "true" : "false");
    $("mapOutside").hidden = !m.outside;
    $("mapOutside").textContent = m.outside ? m.outside + " outside this map (they show on another map)." : "";
    $("mapPeople").textContent = m.people;
    $("mapPlaces").textContent = m.places;
    $("mapEmpty").hidden = m.people > 0;
    $("mapEmpty").textContent = m.on ? "Waiting for answers: people type their " +
      (m.area === "netherlands" ? "town or village" : "city or country") + " in the chat." :
      "Map is off. Choose a map here, then switch on Map (Effects, a scene or the Stream Deck).";
    const html = m.top.map((t) => "<li><span>" + esc(t.name) + ' <small>' + esc(t.country) + "</small></span><b>" +
      t.count + "</b></li>").join("");
    if ($("mapTop").innerHTML !== html) $("mapTop").innerHTML = html;
  }

  // ---- wiring the controls ---------------------------------------------------
  $("recBtn").addEventListener("click", () => post("/api/record", { on: !(S && S.recording && S.recording.on) }));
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
  $("mapReset").addEventListener("click", () => press("/effect/map/reset"));
  $("wordsNext").addEventListener("click", () => press("/effect/words/next"));
  $("quizReveal").addEventListener("click", () => press("/effect/quiz/reveal"));
  $("quizNext").addEventListener("click", () => press("/effect/quiz/next"));
  $("quizReset").addEventListener("click", () => press("/effect/quiz/reset"));
  $("quizSel").addEventListener("change", (e) => press("/effect/quiz/go?n=" + e.target.value));
  $("ratingAgain").addEventListener("click", () => press("/effect/rating/again"));
  $("ratingNext").addEventListener("click", () => press("/effect/rating/next"));
  $("ratingReset").addEventListener("click", () => press("/effect/rating/reset"));
  $("wordsReset").addEventListener("click", () => press("/effect/words/reset"));
  $("guessNext").addEventListener("click", () => press("/effect/guess/next?sure=1"));
  $("guessLock").addEventListener("click", () => press("/effect/guess/lock"));
  $("guessHide").addEventListener("click", () => press("/effect/guess/hide"));
  $("guessBack").addEventListener("click", () => press("/effect/guess/back"));
  $("guessRound").addEventListener("click", () => { if (confirm("New round? The guesses are cleared.")) press("/effect/guess/round?sure=1"); });
  $("wheelSpin").addEventListener("click", () => press("/effect/wheel/spin"));
  $("wheelRemove").addEventListener("click", () => press("/effect/wheel/remove"));
  $("wheelReset").addEventListener("click", () => press("/effect/wheel/reset"));
  $("wheelNamesBtn").addEventListener("click", () => press("/effect/wheel/names"));
  const addNames = () => {
    const v = $("wheelAdd").value.trim();
    if (!v) return;
    press("/effect/wheel/add?names=" + encodeURIComponent(v));
    $("wheelAdd").value = "";
  };
  $("wheelAddBtn").addEventListener("click", addNames);
  $("wheelAdd").addEventListener("keydown", (e) => { if (e.key === "Enter") addNames(); });
  const addWord = () => {
    const v = $("wordsAdd").value.trim();
    if (!v) return;
    press("/effect/words/add?text=" + encodeURIComponent(v));
    $("wordsAdd").value = "";
  };
  $("wordsAddBtn").addEventListener("click", addWord);
  $("wordsAdd").addEventListener("keydown", (e) => { if (e.key === "Enter") addWord(); });
  const setPeople = () => {
    const v = $("peopleSet").value.trim();
    if (v === "") return;
    press("/effect/people/set?n=" + encodeURIComponent(v));
    $("peopleSet").value = "";
  };
  $("peopleSetBtn").addEventListener("click", setPeople);
  $("peopleSet").addEventListener("keydown", (e) => { if (e.key === "Enter") setPeople(); });
  $("peopleAuto").addEventListener("click", () => press("/effect/people/auto"));
  const addPlace = () => {
    const v = $("mapAddPlace").value.trim();
    if (!v) return;
    press("/effect/map/add?place=" + encodeURIComponent(v));
    $("mapAddPlace").value = "";
  };
  $("mapAdd").addEventListener("click", addPlace);
  $("mapSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) post("/api/map/area", { area: b.dataset.value });
  });
  $("mapAddPlace").addEventListener("keydown", (e) => { if (e.key === "Enter") addPlace(); });
  for (const [segId, key] of [["shapeSeg", "orientation"], ["animSeg", "animation"]]) {
    $(segId).addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (b) post("/api/slides/option", { key: key, value: b.dataset.value });
    });
  }
  for (const b of document.querySelectorAll(".switch[data-key]")) {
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


  // ---- timeline: the scene strip ---------------------------------------------
  const svgSmall = (name) => svg(name).replace('width="18" height="18"', 'width="14" height="14"');
  const titleOf = (name) => { const f = S.effects.find((e) => e.name === name); return f ? f.title : name; };
  window.SurplyLive = { press: (u) => press(u), post: (p, b) => post(p, b), describe: (sc) => describe(sc),
                        titleOf: (n) => titleOf(n) };

  function describe(sc) {
    const parts = sc.show.map(titleOf);
    if (sc.fire.length) parts.push("plays " + sc.fire.map(titleOf).join(", "));
    if (sc.question) parts.push({ latest: "shows the latest chat question", next: "shows the next selected question", hide: "hides the chat question" }[sc.question]);
    return parts.length ? parts.join(", ") : "Just you, no effects";
  }

  let stripKey = "";
  function renderTimeline() {
    const tl = S.timeline;
    if (!tl) return;
    fillSelect($("tlSel"), tl.names, tl.name, "No presentations");
    const scenes = tl.scenes;
    const strip = $("sceneStrip");
    const key = tl.name + "|" + JSON.stringify(scenes);
    if (key !== stripKey) {
      stripKey = key;
      strip.textContent = "";
      strip.dataset.index = "";
      scenes.forEach((sc, i) => {
        const b = document.createElement("button");
        b.className = "scene";
        b.innerHTML = '<span class="badge"></span><span class="num"></span><span class="nm"></span><span class="chips"></span>';
        b.querySelector(".num").textContent = "SCENE " + (i + 1);
        b.querySelector(".nm").textContent = sc.name;
        b.querySelector(".chips").innerHTML = sc.show.concat(sc.fire).concat(sc.question && sc.question !== "hide" ? ["highlight"] : []).map(svgSmall).join("");
        b.title = describe(sc);
        b.addEventListener("click", () => press("/timeline/go?n=" + (i + 1)));
        strip.appendChild(b);
      });
      if (!scenes.length) {
        const p = document.createElement("p");
        p.className = "hint";
        p.textContent = "No scenes yet. Click Edit to add your first scene.";
        strip.appendChild(p);
      }
    }
    const idx = tl.index;
    strip.querySelectorAll(".scene").forEach((b, i) => {
      b.classList.toggle("current", i === idx);
      b.classList.toggle("upnext", i === idx + 1);
      b.querySelector(".badge").textContent = i === idx ? "ON AIR" : i === idx + 1 ? "NEXT" : "";
      if (i === idx) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    });
    if (strip.dataset.index !== String(idx)) {
      strip.dataset.index = String(idx);
      const c = strip.children[Math.max(0, idx + 1 < scenes.length ? idx + 1 : idx)];
      if (c) showInStrip(c.parentElement, c);
    }
    const next = scenes[idx + 1];
    $("tlNextLbl").textContent = idx < 0 ? "Start with" : next ? "Next scene" : "End of timeline";
    $("tlNextName").textContent = next ? next.name : idx < 0 ? "No scenes yet" : (scenes[idx] ? scenes[idx].name : "");
    $("tlNext").disabled = !next;
    $("tlPrev").disabled = idx <= 0;
    $("tlPos").textContent = scenes.length ? Math.max(0, idx + 1) + " / " + scenes.length : "";
  }

  $("tlNext").addEventListener("click", () => press("/timeline/next"));
  $("tlPrev").addEventListener("click", () => press("/timeline/prev"));
  $("tlSel").addEventListener("change", (e) => post("/api/timeline/select", { name: e.target.value }));

  // ---- timeline: the editor ------------------------------------------------------
  const editor = $("editor");
  let ED = null;                   // { timeline, oldName, sel } while the editor is open
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const cur = () => ED && ED.timeline.scenes[ED.sel];
  function blankScene(name) {
    return { name: name, show: [], fire: [], slides: { deck: "", slide: 1 }, map: { area: "" }, words: { question: "" }, wheel: { question: "" }, guess: { n: 0 }, quiz: { n: 0 }, rating: { question: "", again: false }, poll: { question: "", style: "" },
             countdown: { minutes: (S && S.timerMinutes) || 5 }, question: "",
             preshow: { minutes: 5, at: "", style: "", blur: "", event: "", tagline: "", details: "", presenter: "", time_slot: "", agenda: "" } };
  }
  async function captureLook() {
    try { return await (await fetch("/api/timeline/capture", { cache: "no-store" })).json(); }
    catch (e) { return blankScene("Scene"); }
  }
  function uniqueName(base) {
    let name = base, n = 2;
    while (S.timeline.names.includes(name)) name = base + " " + n++;
    return name;
  }
  async function send(path, body) {
    try {
      const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" },
                                    body: JSON.stringify(body) });
      return await r.json();
    } catch (e) { return { ok: false, error: "No answer from SurplyLive." }; }
  }

  function openEditor(timeline, oldName, sel) {
    ED = { timeline: clone(timeline), oldName: oldName, sel: sel || 0 };
    $("edMsg").textContent = "";
    $("edDel").hidden = !oldName;
    $("ed-h").textContent = oldName ? "Edit presentation" : "New presentation";
    resetConfirm();
    renderEditor();
    if (!editor.open) editor.showModal();
  }

  function renderEditor() {
    const tl = ED.timeline;
    setVal("edName", tl.name);
    const list = $("edScenes");
    list.textContent = "";
    tl.scenes.forEach((sc, i) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.innerHTML = '<span class="n"></span><span class="t"></span>';
      b.querySelector(".n").textContent = i + 1;
      b.querySelector(".t").textContent = sc.name || "Scene";
      b.setAttribute("aria-current", i === ED.sel ? "true" : "false");
      b.addEventListener("click", () => { ED.sel = i; renderEditor(); });
      li.appendChild(b);
      list.appendChild(li);
    });
    const sc = cur();
    $("edScene").hidden = !sc;
    if (!sc) return;
    setVal("scName", sc.name);
    setVal("scNotes", sc.notes || "");
    buildOptions($("scShow"), S.effects.filter((e) => e.kind === "toggle" && e.scene !== false), sc.show);
    const triggers = S.effects.filter((e) => e.kind === "trigger");
    buildOptions($("scFire"), triggers, sc.fire);
    $("scFire").hidden = $("scFireTitle").hidden = !triggers.length;   // none at the moment
    $("scSlides").hidden = !sc.show.includes("slides");
    $("scPoll").hidden = !sc.show.includes("poll");
    $("scMap").hidden = !sc.show.includes("map");
    $("scWords").hidden = !sc.show.includes("words");
    $("scWheel").hidden = !sc.show.includes("wheel");
    $("scGuess").hidden = !sc.show.includes("guess");
    sc.guess = Object.assign({ n: 0 }, sc.guess || {});
    const gq = (S.guess && S.guess.questions) || [];
    const gopts = '<option value="0">Keep the current question</option>' +
      gq.map((t, i) => '<option value="' + (i + 1) + '">' + (i + 1) + ". " + esc(t) + "</option>").join("");
    if ($("scGuessN").innerHTML !== gopts) $("scGuessN").innerHTML = gopts;
    setVal("scGuessN", String(sc.guess.n || 0));
    $("scQuiz").hidden = !sc.show.includes("quiz");
    $("scRating").hidden = !sc.show.includes("rating");
    sc.quiz = Object.assign({ n: 0 }, sc.quiz || {});
    sc.rating = Object.assign({ question: "", again: false }, sc.rating || {});
    const qs = (S.quiz && S.quiz.questions) || [];
    const qsel = $("scQuizN");
    const qopts = '<option value="0">Keep the current question</option>' +
      qs.map((t, i) => '<option value="' + (i + 1) + '">' + (i + 1) + ". " + esc(t) + "</option>").join("");
    if (qsel.innerHTML !== qopts) qsel.innerHTML = qopts;
    setVal("scQuizN", String(sc.quiz.n || 0));
    setVal("scRatingQ", sc.rating.question);
    setVal("scRatingAgain", sc.rating.again ? "again" : "");
    sc.words = Object.assign({ question: "" }, sc.words || {});
    setVal("scWordsQ", sc.words.question);
    sc.wheel = Object.assign({ question: "" }, sc.wheel || {});
    setVal("scWheelQ", sc.wheel.question);
    sc.map = Object.assign({ area: "" }, sc.map || {});
    setVal("scMapArea", sc.map.area);
    $("scTimer").hidden = !sc.show.includes("countdown");
    $("scPreshow").hidden = !sc.show.includes("preshow");
    sc.preshow = Object.assign({ minutes: 5, at: "", style: "", blur: "", event: "", tagline: "", details: "", presenter: "",
                                 time_slot: "", agenda: "" }, sc.preshow || {});
    setVal("scPreMinutes", sc.preshow.minutes);
    setVal("scPreAt", sc.preshow.at);
    setVal("scPreStyle", sc.preshow.style);
    setVal("scPreBlur", String(sc.preshow.blur || ""));
    setVal("scPreEvent", sc.preshow.event);
    setVal("scPreTagline", sc.preshow.tagline);
    setVal("scPreDetails", sc.preshow.details);
    setVal("scPrePresenter", sc.preshow.presenter);
    setVal("scPreSlot", sc.preshow.time_slot);
    setVal("scPreAgenda", sc.preshow.agenda);
    const decks = (S.slides && S.slides.decks) || [];
    const deckSel = $("scDeck");
    deckSel.textContent = "";
    deckSel.add(new Option("The deck that is selected at the time", ""));
    for (const d of decks) deckSel.add(new Option(d, d));
    if (sc.slides.deck && !decks.includes(sc.slides.deck)) deckSel.add(new Option(sc.slides.deck + " (not in the slides folder)", sc.slides.deck));
    deckSel.value = sc.slides.deck || "";
    setVal("scSlide", sc.slides.slide);
    setVal("scQuestion", sc.poll.question);
    setVal("scPollStyle", sc.poll.style || "");
    setVal("scMinutes", sc.countdown.minutes);
    setVal("scQuestionMode", sc.question || "");
    $("scUp").disabled = ED.sel === 0;
    $("scDown").disabled = ED.sel === tl.scenes.length - 1;
  }
  function setVal(id, value) { const el = $(id); if (document.activeElement !== el) el.value = value; }
  function buildOptions(box, effects, chosen) {
    box.textContent = "";
    for (const fx of effects) {
      const b = document.createElement("button");
      b.className = "opt";
      b.setAttribute("aria-pressed", chosen.includes(fx.name) ? "true" : "false");
      b.innerHTML = '<span class="ic">' + svg(fx.name) + '</span><span class="t"></span>';
      b.querySelector(".t").textContent = fx.title;
      b.addEventListener("click", () => {
        const i = chosen.indexOf(fx.name);
        if (i >= 0) chosen.splice(i, 1); else chosen.push(fx.name);
        renderEditor();
      });
      box.appendChild(b);
    }
  }

  $("tlEdit").addEventListener("click", () => {
    if (!S || !S.timeline) return;
    openEditor({ name: S.timeline.name, scenes: S.timeline.scenes }, S.timeline.name, Math.max(0, S.timeline.index));
  });
  $("tlNew").addEventListener("click", async () => {
    if (!S || !S.timeline) return;
    const sc = await captureLook();
    sc.name = "Scene 1";
    openEditor({ name: uniqueName("New presentation"), scenes: [sc] }, null, 0);
    $("edName").focus();
    $("edName").select();
  });
  $("edName").addEventListener("input", (e) => { ED.timeline.name = e.target.value; });
  $("scName").addEventListener("input", (e) => { cur().name = e.target.value; renderEditor(); });
  $("scNotes").addEventListener("input", (e) => { cur().notes = e.target.value; });
  $("scDeck").addEventListener("change", (e) => { cur().slides.deck = e.target.value; });
  $("scSlide").addEventListener("input", (e) => { cur().slides.slide = Math.max(1, parseInt(e.target.value, 10) || 1); });
  $("scQuestion").addEventListener("input", (e) => { cur().poll.question = e.target.value; });
  $("scPollStyle").addEventListener("change", (e) => { cur().poll.style = e.target.value; });
  $("scMapArea").addEventListener("change", (e) => { cur().map.area = e.target.value; });
  $("scWordsQ").addEventListener("input", (e) => { cur().words.question = e.target.value; });
  $("scWheelQ").addEventListener("input", (e) => { cur().wheel.question = e.target.value; });
  $("scGuessN").addEventListener("change", (e) => { cur().guess.n = parseInt(e.target.value, 10) || 0; });
  $("scQuizN").addEventListener("change", (e) => { cur().quiz.n = parseInt(e.target.value, 10) || 0; });
  $("scRatingQ").addEventListener("input", (e) => { cur().rating.question = e.target.value; });
  $("scRatingAgain").addEventListener("change", (e) => { cur().rating.again = e.target.value === "again"; });
  $("scMinutes").addEventListener("input", (e) => { cur().countdown.minutes = parseFloat(e.target.value) || 5; });
  $("scQuestionMode").addEventListener("change", (e) => { cur().question = e.target.value; });
  $("scPreMinutes").addEventListener("input", (e) => { cur().preshow.minutes = parseFloat(e.target.value) || 5; });
  $("scPreAt").addEventListener("input", (e) => { cur().preshow.at = e.target.value.trim(); });
  $("scPreStyle").addEventListener("change", (e) => { cur().preshow.style = e.target.value; });
  $("scPreBlur").addEventListener("change", (e) => { cur().preshow.blur = e.target.value; });
  for (const [id, key] of [["scPreEvent", "event"], ["scPreTagline", "tagline"], ["scPreDetails", "details"],
                           ["scPrePresenter", "presenter"], ["scPreSlot", "time_slot"], ["scPreAgenda", "agenda"]]) {
    $(id).addEventListener("input", (e) => { cur().preshow[key] = e.target.value; });
  }

  $("edAdd").addEventListener("click", () => {
    const scenes = ED.timeline.scenes;
    const at = scenes.length ? ED.sel + 1 : 0;
    scenes.splice(at, 0, blankScene("Scene " + (scenes.length + 1)));
    ED.sel = at;
    renderEditor();
    $("scName").focus();
    $("scName").select();
  });
  $("scCapture").addEventListener("click", async () => {
    const look = await captureLook();
    look.name = cur().name;
    look.notes = cur().notes || "";             // keep your notes
    ED.timeline.scenes[ED.sel] = look;
    renderEditor();
    $("edMsg").textContent = "Filled with what is on screen now.";
  });
  $("scTry").addEventListener("click", () => post("/api/timeline/try", { scene: cur() }));
  $("scUp").addEventListener("click", () => moveScene(-1));
  $("scDown").addEventListener("click", () => moveScene(1));
  function moveScene(step) {
    const scenes = ED.timeline.scenes, j = ED.sel + step;
    if (j < 0 || j >= scenes.length) return;
    [scenes[ED.sel], scenes[j]] = [scenes[j], scenes[ED.sel]];
    ED.sel = j;
    renderEditor();
  }
  $("scCopy").addEventListener("click", () => {
    const copy = clone(cur());
    copy.name = (copy.name || "Scene") + " copy";
    ED.timeline.scenes.splice(ED.sel + 1, 0, copy);
    ED.sel += 1;
    renderEditor();
  });
  $("scDelete").addEventListener("click", () => {
    ED.timeline.scenes.splice(ED.sel, 1);
    ED.sel = Math.max(0, Math.min(ED.sel, ED.timeline.scenes.length - 1));
    renderEditor();
  });
  $("edDup").addEventListener("click", () => {
    ED.timeline.name = uniqueName(ED.timeline.name + " copy");
    ED.oldName = null;
    $("edDel").hidden = true;
    $("ed-h").textContent = "New presentation";
    renderEditor();
    $("edMsg").textContent = "This is a copy. Click Save to keep it.";
  });
  $("edCancel").addEventListener("click", () => editor.close());
  $("edSave").addEventListener("click", async () => {
    ED.timeline.name = $("edName").value.trim();
    const isNew = !ED.oldName;
    const answer = await send("/api/timeline/save", { timeline: ED.timeline, oldName: ED.oldName });
    if (!answer.ok) { $("edMsg").textContent = answer.error || "Could not save."; return; }
    if (isNew) await send("/api/timeline/select", { name: ED.timeline.name });
    editor.close();
    soon();
  });
  let confirmTimer = null;
  function resetConfirm() {
    const b = $("edDel");
    b.classList.remove("confirm");
    b.textContent = "Delete presentation";
    clearTimeout(confirmTimer);
  }
  $("edDel").addEventListener("click", async () => {
    const b = $("edDel");
    if (!b.classList.contains("confirm")) {
      b.classList.add("confirm");
      b.textContent = "Click again to delete";
      confirmTimer = setTimeout(resetConfirm, 3000);
      return;
    }
    resetConfirm();
    const answer = await send("/api/timeline/delete", { name: ED.oldName });
    if (!answer.ok) { $("edMsg").textContent = answer.error || "Could not delete."; return; }
    editor.close();
    soon();
  });
  editor.addEventListener("close", () => { ED = null; });

  // ---- chat panel --------------------------------------------------------------
  const AVATAR = ["#6FA8DC", "#E9C46A", "#E07A5F", "#8FD3A8", "#B79CED", "#F4A6C6", "#7FD1D9"];
  function colourFor(name) {
    let h = 0;
    for (const ch of name) h = (h * 31 + ch.codePointAt(0)) >>> 0;
    return AVATAR[h % AVATAR.length];
  }
  function initialsOf(name) {
    return name.split(/[\s,._-]+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
  }
  let chatKey = "";
  // ---- phone: Control and Chat as two tabs -------------------------------------------------
  let tab = "control";
  let seenChat = 0;
  function renderTabs() {
    const feed = S.chatFeed || [];
    const last = feed.length ? feed[feed.length - 1].id : 0;
    if (tab === "chat") seenChat = last;
    const fresh = feed.filter((m) => m.id > seenChat && !m.history).length;
    $("tabChatNew").hidden = !fresh || tab === "chat";
    $("tabChatNew").textContent = fresh > 99 ? "99+" : String(fresh);
  }
  for (const b of document.querySelectorAll("#tabs button")) {
    b.addEventListener("click", () => {
      tab = b.dataset.tab;
      document.body.classList.toggle("tab-chat", tab === "chat");
      for (const o of document.querySelectorAll("#tabs button")) o.setAttribute("aria-pressed", o === b ? "true" : "false");
      if (S) renderTabs();
      window.scrollTo(0, 0);
    });
  }

  function renderChat() {
    const feed = S.chatFeed || [];
    const list = $("chatList");
    $("chatEmpty").hidden = feed.length > 0;
    $("chatHide").hidden = !S.highlighted;
    const key = feed.length ? feed[feed.length - 1].id + ":" + feed.length : "0";
    if (key !== chatKey) {
      const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
      chatKey = key;
      list.textContent = "";
      for (const m of feed) {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.className = "msg" + (m.history ? " old" : "");
        b.dataset.id = m.id;
        b.innerHTML = '<span class="av"></span><span class="body"><span class="top"><span class="who"></span>' +
                      '<span class="when"></span><span class="star" role="button" tabindex="0" title="Suggest this message ' +
                      '(the presenter sees it marked)">☆</span></span><span class="what"></span></span>';
        const star = b.querySelector(".star");
        const suggest = (e) => { e.stopPropagation(); e.preventDefault(); post("/api/chat/suggest", { id: m.id }); };
        star.addEventListener("click", suggest);
        star.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") suggest(e); });
        const av = b.querySelector(".av");
        av.textContent = initialsOf(m.name);
        av.style.background = colourFor(m.name);
        b.querySelector(".who").textContent = m.name + (m.source ? "  ·  " + (m.source === "teams" ? "Teams" : "Zoom") : "");
        b.querySelector(".when").textContent = m.time;
        b.querySelector(".what").textContent = m.text;
        b.title = "Select this message for the screen (click again to deselect)";
        b.addEventListener("click", () => post("/api/chat/select", { id: m.id }));
        li.appendChild(b);
        list.appendChild(li);
      }
      if (nearBottom || !list.dataset.scrolled) { list.scrollTop = list.scrollHeight; list.dataset.scrolled = "1"; }
    }
    const queue = S.queue || [];
    $("chatNext").textContent = S.highlighted && queue.length < 2 && queue.includes(S.highlighted)
      ? "Next question (none left)" : "Next question";
    const sugg = S.suggested || {};
    const nSugg = Object.keys(sugg).length;
    $("chatSuggested").hidden = !nSugg;
    $("chatSuggested").textContent = "★ " + nSugg + " suggested" + (document.body.classList.contains("only-suggested") ? " · show all" : "");
    if (!nSugg) document.body.classList.remove("only-suggested");
    list.querySelectorAll(".msg").forEach((b) => {
      const id = Number(b.dataset.id);
      const by = sugg[String(id)];
      b.classList.toggle("suggested", !!by);
      b.parentElement.classList.toggle("is-suggested", !!by);
      const star = b.querySelector(".star");
      star.textContent = by ? "★" : "☆";
      star.title = by ? (by === "co-host" ? "Suggested by your co-host (click to remove)" : "Suggested by you (click to remove)")
        : "Suggest this message (the presenter sees it marked)";
      let sg = b.querySelector(".sg");
      if (by && !sg) {
        sg = document.createElement("span");
        sg.className = "sg";
        b.querySelector(".body").insertBefore(sg, b.querySelector(".what"));
      }
      if (sg && !by) sg.remove();
      else if (sg) sg.textContent = by === "co-host" ? "★ SUGGESTED BY CO-HOST" : "★ SUGGESTED";
      const on = id === S.highlighted;
      const pos = queue.indexOf(id);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.classList.toggle("queued", pos >= 0 && !on);
      const top = b.querySelector(".top");
      let tag = b.querySelector(".tag, .num");
      const label = on ? "ON SCREEN" : pos >= 0 ? String(pos + 1) : "";
      if (label && !tag) {
        tag = document.createElement("span");
        top.insertBefore(tag, b.querySelector(".when"));
      }
      if (tag && !label) tag.remove();
      else if (tag) {
        tag.className = on ? "tag" : "num";
        tag.textContent = label;
        tag.title = on ? "On screen now" : "Number " + (pos + 1) + " in your queue";
      }
    });
  }
  $("chatHide").addEventListener("click", () => post("/api/chat/hide"));
  $("chatSuggested").addEventListener("click", () => {
    document.body.classList.toggle("only-suggested");
    if (S) renderChat();
  });
  $("chatNext").addEventListener("click", () => post("/api/chat/next"));
  $("chatPop").addEventListener("click", async () => {
    let ok = false;
    try {
      const r = await fetch("/api/window/chat", { method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" }, body: "{}" });
      ok = (await r.json()).ok;
    } catch (e) { ok = false; }
    if (!ok) window.open("/?view=chat", "surplylive-chat", "width=420,height=700");
  });
  if (new URLSearchParams(location.search).get("view") === "chat") {
    document.body.classList.add("chat-only");
    document.title = "SurplyLive Chat";
  }

  refresh();
  setInterval(refresh, 400);
})();
