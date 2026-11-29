/* Remote control: on the Mac, switch it on and show the QR code; on an iPad or phone, hide
   what only makes sense on the Mac itself (opening folders, this dialog). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const dlg = $("remoteDlg");

  async function api(method, body) {
    const r = await fetch("/api/remote", method === "POST" ? {
      method: "POST", headers: { "Content-Type": "application/json", "X-SurplyLive": "1" }, body: JSON.stringify(body || {}),
    } : {});
    return r.json();
  }

  function show(info) {
    const on = !!info.on;
    $("remoteSwitch").setAttribute("aria-checked", on ? "true" : "false");
    $("remoteSwitchText").textContent = on ? "On: your iPad or phone can connect" : "Off";
    $("remoteOn").hidden = !on;
    $("remoteUrl").textContent = info.url || "";
    if (on && info.qr) $("remoteQr").src = "/api/remote/qr.svg?t=" + Date.now();
    $("remoteQr").hidden = !(on && info.qr);
    const err = info.error || (on && !info.ip ? "This Mac does not seem to be on a Wi-Fi network." : "");
    $("remoteError").hidden = !err;
    $("remoteError").textContent = err;
  }

  $("openRemote").addEventListener("click", async () => {
    const menu = $("menu");
    if (menu) menu.hidden = true;
    dlg.showModal();
    try { show(await api("GET")); } catch (e) { show({ on: false, error: "Could not reach SurplyLive." }); }
  });
  $("remoteClose").addEventListener("click", () => dlg.close());
  $("remoteSwitch").addEventListener("click", async () => {
    const on = $("remoteSwitch").getAttribute("aria-checked") !== "true";
    show(await api("POST", { on }));
  });
  $("remoteNewKey").addEventListener("click", async () => show(await api("POST", { on: true, newKey: true })));

  // On the iPad / phone: the page says so in its state.
  const mark = setInterval(async () => {
    try {
      const r = await fetch("/api/state");
      const s = await r.json();
      document.body.classList.toggle("remote-view", !!s.remoteView);
      clearInterval(mark);
    } catch (e) { /* try again */ }
  }, 700);
})();
