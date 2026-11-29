/* The Settings page: config.yaml as a form. Saving writes config.yaml (comments kept) and the
   app uses the new settings at once (video size, camera, port and chat after a restart). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let data = null;
  let dirty = false;
  let closeArmed = false;

  function setStatus(text, kind) {
    const el = $("setStatus");
    el.textContent = text || "";
    el.className = "set-status" + (kind ? " " + kind : "");
  }
  function markDirty() {
    dirty = true;
    closeArmed = false;
    $("setClose").textContent = "Close";
    $("setSave").disabled = false;
    setStatus("Unsaved changes", "warn");
  }

  // ---- building the form -----------------------------------------------------------
  function control(f) {
    const id = "f" + Math.random().toString(36).slice(2, 9);
    let html = "";
    if (f.type === "bool") {
      html = '<button type="button" class="switch set-switch" role="switch" aria-checked="' + (f.value ? "true" : "false") +
        '" id="' + id + '"><span class="track"><span class="knob"></span></span><span class="sw-label">' + (f.value ? "On" : "Off") + "</span></button>";
    } else if (f.type === "int" || f.type === "float") {
      html = '<input id="' + id + '" type="number" step="' + (f.type === "int" ? "1" : "any") + '" value="' + esc(f.value) + '">';
    } else if (f.type === "colour") {
      html = '<span class="set-colour"><input type="color" value="' + esc(f.value) + '" aria-label="' + esc(f.label) + ' picker">' +
        '<input id="' + id + '" type="text" maxlength="7" value="' + esc(f.value) + '"></span>';
    } else if (f.type === "choice") {
      html = '<select id="' + id + '">' + f.options.map((o) => '<option value="' + esc(o) + '"' + (o === f.value ? " selected" : "") +
        ">" + esc(o) + "</option>").join("") + "</select>";
    } else if (f.type === "lines") {
      html = '<textarea id="' + id + '" rows="' + Math.max(2, Math.min(8, f.value.length + 1)) + '" placeholder="One per line">' +
        esc(f.value.join("\n")) + "</textarea>";
    } else if (f.type === "items") {
      html = '<div class="set-items" id="' + id + '">' + f.items.map((it) => itemHtml(it)).join("") + "</div>" +
        '<button type="button" class="soft small set-add">+ Add</button>';
    } else if (f.type === "group") {
      html = '<div class="set-group">' + f.fields.map(fieldHtml).join("") + "</div>";
    } else {
      html = '<input id="' + id + '" type="text" value="' + esc(f.value) + '">';
    }
    return { id, html };
  }

  function itemHtml(fields) {
    return '<div class="set-item">' + fields.map(fieldHtml).join("") +
      '<button type="button" class="ghost small set-remove" aria-label="Remove">Remove</button></div>';
  }

  function fieldHtml(f) {
    const c = control(f);
    const wide = ["lines", "items", "group"].includes(f.type) || f.key === "question" ? " wide" : "";
    return '<div class="set-field' + wide + '" data-type="' + f.type + '" data-key="' + esc(f.key) + '"' +
      (f.path && f.path.length ? " data-path='" + esc(JSON.stringify(f.path)) + "'" : "") + ">" +
      '<label for="' + c.id + '">' + esc(f.label) + "</label>" + c.html +
      (f.help ? '<p class="set-help">' + esc(f.help) + "</p>" : "") + "</div>";
  }

  function build() {
    const groups = {};
    for (const s of data.sections) (groups[s.group] = groups[s.group] || []).push(s);
    $("setNav").innerHTML = Object.entries(groups).map(([g, list]) => '<p class="set-nav-group">' + esc(g) + "</p>" +
      list.map((s) => '<button type="button" data-sec="' + esc(s.id) + '">' + esc(s.title) + "</button>").join("")).join("");
    $("setForm").innerHTML = data.sections.map((s) =>
      '<section class="set-section" id="sec-' + esc(s.id.replace(".", "-")) + '"><h2>' + esc(s.title) + "</h2>" +
      (s.help ? '<p class="set-intro">' + esc(s.help) + "</p>" : "") +
      (s.restart ? '<p class="set-note">Changes here take effect after restarting SurplyLive.</p>' : "") +
      '<div class="set-grid">' + s.fields.map(fieldHtml).join("") + "</div></section>").join("") +
      '<p class="set-file">These settings are stored in ' + esc(data.file) + " (also editable with a text editor).</p>";
    for (const tpl of document.querySelectorAll("#setForm .set-field[data-type=items]")) {
      const f = findField(JSON.parse(tpl.dataset.path || "[]"));
      tpl.querySelector(".set-add").addEventListener("click", () => {
        tpl.querySelector(".set-items").insertAdjacentHTML("beforeend", itemHtml(f.template));
        wire(tpl.querySelector(".set-items").lastElementChild);
        markDirty();
      });
    }
    wire($("setForm"));
    for (const b of $("setNav").querySelectorAll("button")) {
      b.addEventListener("click", () => {
        $("sec-" + b.dataset.sec.replace(".", "-")).scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
  }

  function findField(path) {
    for (const s of data.sections) for (const f of s.fields) if (JSON.stringify(f.path) === JSON.stringify(path)) return f;
    return null;
  }

  function wire(root) {
    for (const el of root.querySelectorAll("input, select, textarea")) el.addEventListener("input", markDirty);
    for (const sw of root.querySelectorAll(".set-switch")) {
      sw.addEventListener("click", () => {
        const on = sw.getAttribute("aria-checked") !== "true";
        sw.setAttribute("aria-checked", on ? "true" : "false");
        sw.querySelector(".sw-label").textContent = on ? "On" : "Off";
        markDirty();
      });
    }
    for (const box of root.querySelectorAll(".set-colour")) {
      const [picker, text] = box.querySelectorAll("input");
      picker.addEventListener("input", () => { text.value = picker.value.toUpperCase(); markDirty(); });
      text.addEventListener("input", () => { if (/^#[0-9a-f]{6}$/i.test(text.value)) picker.value = text.value; });
    }
    for (const rm of root.querySelectorAll(".set-remove")) {
      rm.addEventListener("click", () => { rm.closest(".set-item").remove(); markDirty(); });
    }
  }

  // ---- reading the form ---------------------------------------------------------------
  function valueOf(field) {
    const type = field.dataset.type;
    if (type === "bool") return field.querySelector(".set-switch").getAttribute("aria-checked") === "true";
    if (type === "items") {
      return [...field.querySelector(".set-items").children].map((item) => {
        const out = {};
        for (const f of item.querySelectorAll(":scope > .set-field")) out[f.dataset.key] = valueOf(f);
        return out;
      });
    }
    if (type === "lines") return field.querySelector("textarea").value.split("\n").map((t) => t.trim()).filter((t) => t);
    if (type === "colour") return field.querySelector(".set-colour input[type=text]").value.trim();
    const el = field.querySelector(":scope > input, :scope > select, :scope > textarea");
    return el ? el.value : null;
  }

  function collect() {
    const changes = [];
    for (const field of document.querySelectorAll("#setForm .set-field[data-path]")) {
      if (field.dataset.type === "group") continue;          // its own fields have paths
      changes.push({ path: JSON.parse(field.dataset.path), value: valueOf(field) });
    }
    return changes;
  }

  // ---- open, save, close -----------------------------------------------------------------
  async function load() {
    setStatus("Loading...");
    try {
      const r = await fetch("/api/settings");
      data = await r.json();
    } catch (e) {
      data = { ok: false, error: "Could not reach SurplyLive." };
    }
    if (!data.ok) {
      $("setForm").innerHTML = '<p class="set-error">' + esc(data.error) + "</p>";
      $("setNav").innerHTML = "";
      setStatus("");
      return;
    }
    build();
    dirty = false;
    $("setSave").disabled = true;
    setStatus("");
  }

  async function save() {
    $("setSave").disabled = true;
    setStatus("Saving...");
    let res;
    try {
      const r = await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" },
        body: JSON.stringify({ changes: collect() }) });
      res = await r.json();
    } catch (e) {
      res = { ok: false, error: "Could not reach SurplyLive." };
    }
    if (!res.ok) {
      $("setSave").disabled = false;
      setStatus(res.error || "Not saved.", "bad");
      return;
    }
    const titles = (res.restart || []).map((id) => (data.sections.find((s) => s.id === id) || { title: id }).title);
    await load();
    if (!res.changed.length) setStatus("Nothing changed.", "ok");
    else if (titles.length) setStatus("Saved. Restart SurplyLive to use the new " + titles.join(", ") + " settings.", "warn");
    else setStatus("Saved and applied.", "ok");
  }

  function open() {
    const bar = document.querySelector(".titlebar");
    $("settingsView").style.top = (bar ? bar.getBoundingClientRect().bottom : 0) + "px";
    $("settingsView").hidden = false;
    document.body.classList.add("settings-open");
    closeArmed = false;
    $("setClose").textContent = "Close";
    load();
  }
  function close() {
    if (dirty && !closeArmed) {
      closeArmed = true;
      $("setClose").textContent = "Discard changes";
      setStatus("You have unsaved changes. Press Save, or Discard changes.", "warn");
      return;
    }
    dirty = false;
    $("settingsView").hidden = true;
    document.body.classList.remove("settings-open");
  }

  $("openSettings").addEventListener("click", () => {
    const menu = $("menu");
    if (menu) menu.hidden = true;
    open();
  });
  $("setClose").addEventListener("click", close);
  $("setSave").addEventListener("click", save);
  document.addEventListener("keydown", (e) => {
    if ($("settingsView").hidden) return;
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); if (!$("setSave").disabled) save(); }
  });
})();
