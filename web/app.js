"use strict";
const $ = id => document.getElementById(id);
const viewport = $("viewport"), lines = $("lines"), toggle = $("toggle");
let room = null, stream, audio, source, mic, wake, starting = false, epoch = 0;
let frames = [], sending = false, following = true, lastFrame = 0;
const rendered = new Map();
let accuracyAvailable = false;
const reader = location.pathname === "/read";
let readerKey = reader ? location.hash.slice(1) : null;
if (reader && location.hash) history.replaceState(null, "", "/read");
const privateIPv4 = value => {
  if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(value)) return false;
  const [a,b,...rest] = value.split(".").map(Number);
  return [a,b,...rest].every(n => n <= 255) &&
    (a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168));
};
const hotspotReader = reader && location.protocol === "http:" && privateIPv4(location.hostname);
if (reader) {
  document.querySelectorAll("[data-controller]").forEach(el => { el.hidden = true; });
  $("subtitle").textContent = "Read-only captions";
  $("privacy-note").textContent = hotspotReader
    ? "Unencrypted connection. Only continue on a private hotspot you trust. This page does not use your microphone."
    : "Read-only. This page does not use your microphone.";
  $("empty").textContent = "Waiting for live captions.";
  status("Connecting");
  if (!(location.protocol === "https:" || hotspotReader) || !/^[A-Za-z0-9_-]{32,128}$/.test(readerKey || "")) {
    readerKey = null;
    status("Not connected");
    warning("A valid room invite is required. Ask the host for a new link.");
  }
  if (readerKey && hotspotReader && !window.confirm("This hotspot link is not encrypted. Continue only on a private network you trust.")) {
    readerKey = null;
    status("Not connected");
    warning("Unencrypted hotspot connection declined.");
  }
}
let qrObject = null, shownInvite = null, shownInviteSeen = false, inviteModes = "", inviteList = "";
let renameId = null, profileSnapshot = "", enrollmentRecording = false;
const post = (path, body) => api(path, {method:"POST", body:body ? JSON.stringify(body) : undefined});

function colorFor(id) {
  let n = 0;
  for (const c of String(id ?? "")) n = (Math.imul(n, 31) + c.codePointAt(0)) >>> 0;
  return String(n % 6);
}

function clearInvite() {
  if (qrObject) URL.revokeObjectURL(qrObject);
  qrObject = null;
  shownInvite = null;
  shownInviteSeen = false;
  $("invite-qr").removeAttribute("src");
  $("invite-url").removeAttribute("href");
  $("invite-data").hidden = true;
}

function invitePrivacy() {
  const hints = {
    tls:"Same network, using a certificate readers already trust.",
    hotspot:"Unencrypted. Use only on a private hotspot you control, never on public Wi-Fi.",
    tailscale:"Only invite readers with access to your private Tailscale network.",
    guest:"This link grants access to whoever holds it, subject to your provider's access rules. The HTTPS tunnel provider can handle caption text.",
  };
  const mode = $("invite-mode").value, duration = $("invite-minutes");
  for (const option of duration.options) option.disabled = mode === "guest" && Number(option.value) > 30;
  if (duration.selectedOptions[0]?.disabled) duration.value = "30";
  $("invite-privacy").textContent = hints[mode] || "";
}
$("invite-mode").addEventListener("change", invitePrivacy);
function renderInvites(current) {
  const modes = current.reader_modes || [];
  const snapshot = JSON.stringify(modes);
  $("invite-tools").hidden = !modes.length;
  if (!modes.length) clearInvite();
  if (snapshot !== inviteModes) {
    inviteModes = snapshot;
    const select = $("invite-mode"), previous = select.value;
    select.replaceChildren(...modes.map(mode => new Option(mode.label, mode.id)));
    if (modes.some(mode => mode.id === previous)) select.value = previous;
    invitePrivacy();
  }
  const invites = current.invites || [];
  const displayed = invites.map(i => [i.id, i.mode, Math.ceil(i.expires_in / 60)]);
  const listSnapshot = JSON.stringify(displayed);
  if (shownInvite) {
    if (invites.some(i => i.id === shownInvite)) shownInviteSeen = true;
    else if (shownInviteSeen) clearInvite();
  }
  if (inviteList === listSnapshot) return;
  inviteList = listSnapshot;
  const list = $("invite-list");
  list.replaceChildren();
  displayed.forEach(([id, mode, minutes], index) => {
    const row = document.createElement("li"), revoke = document.createElement("button");
    const label = modes.find(item => item.id === mode)?.label || "Reader";
    revoke.type = "button";
    revoke.textContent = "Revoke";
    revoke.setAttribute("aria-label", `Revoke ${label} invite ${index + 1}`);
    revoke.addEventListener("click", async () => {
      const owner = room;
      if (!owner) return;
      try {
        await post("revoke-invite", {id});
        if (room !== owner) return;
        if (shownInvite === id) clearInvite();
        $("tool-status").textContent = "Invite revoked.";
      } catch (err) { if (room === owner) $("tool-status").textContent = err.message; }
    });
    row.append(document.createTextNode(`${label}: ~${Math.max(1, minutes)} min left `), revoke);
    list.append(row);
  });
}

function renderTools(current) {
  $("room-tools").hidden = false;
  renderInvites(current);
  const e = current.enrollment;
  enrollmentRecording = e?.status === "recording";
  const enrollmentText = enrollmentRecording
    ? `Enrolling voice. Captions paused. ${Math.floor(e.seconds)} of ${e.target} seconds. ${e.message || "Speak normally near the microphone."}`
    : (e?.message || "");
  if ($("enrollment").textContent !== enrollmentText) $("enrollment").textContent = enrollmentText;
  $("enroll-form").hidden = enrollmentRecording;
  $("cancel-enrollment").hidden = !enrollmentRecording;
  const profiles = current.profiles || [];
  const snapshot = JSON.stringify(profiles);
  if (snapshot === profileSnapshot) return;
  profileSnapshot = snapshot;
  $("profiles").replaceChildren();
  for (const profile of profiles) {
    const row = document.createElement("li"), remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete profile";
    remove.setAttribute("aria-label", `Delete voice profile for ${profile.name}`);
    remove.addEventListener("click", async () => {
      try { await post("delete-profile", {id:profile.id}); $("tool-status").textContent = "Voice profile deleted."; }
      catch (err) { $("tool-status").textContent = err.message; }
    });
    row.append(document.createTextNode(profile.name + " "), remove);
    $("profiles").append(row);
  }
}

$("enroll-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!room || enrollmentRecording || !$("enroll-consent").checked) return;
  const name = $("enroll-name").value.trim();
  if (!name) return;
  const owner = room;
  $("enroll-consent").checked = false;
  try {
    await post("enroll", {name,consent:true});
    if (room === owner) $("enroll-name").value = "";
  } catch (err) { if (room === owner) $("tool-status").textContent = err.message; }
});
$("cancel-enrollment").addEventListener("click", async () => {
  try { await post("cancel-enrollment"); } catch (err) { $("tool-status").textContent = err.message; }
});
$("invite").addEventListener("click", async () => {
  const owner = room;
  if (!owner) return;
  try {
    const mode = $("invite-mode").value;
    if (!mode) return;
    const data = await post("invite", {mode,minutes:Number($("invite-minutes").value)});
    if (room !== owner) return;
    const url = new URL(data.url);
    if (!(url.protocol === "https:" || (mode === "hotspot" && url.protocol === "http:" && privateIPv4(url.hostname))) ||
        url.pathname !== "/read" || url.username || url.password || url.search || !/^#[A-Za-z0-9_-]{32,128}$/.test(url.hash)) throw new Error("The room returned an invalid reader invite.");
    clearInvite();
    shownInvite = data.id;
    qrObject = URL.createObjectURL(new Blob([data.svg], {type:"image/svg+xml"}));
    $("invite-qr").src = qrObject;
    $("invite-url").href = url.href;
    $("invite-data").hidden = false;
  } catch (err) { if (room === owner) $("tool-status").textContent = err.message; }
});
$("invite-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("invite-url").href);
    $("tool-status").textContent = "Invite link copied.";
  } catch { $("tool-status").textContent = "Copy the link using your browser's link menu."; }
});
$("rename-cancel").addEventListener("click", () => $("rename-dialog").close());
$("rename-dialog").addEventListener("close", () => {
  renameId = null;
  $("rename-name").value = "";
  $("rename-error").textContent = "";
});
$("rename-form").addEventListener("submit", async event => {
  event.preventDefault();
  const name = $("rename-name").value.trim();
  if (!room || renameId == null || !name) return;
  try { await post("rename", {id:renameId,name}); $("rename-dialog").close(); }
  catch (err) { $("rename-error").textContent = err.message; }
});


function updateModeControls() {
  const available = !reader && accuracyAvailable && $("language").value === "de";
  $("mode-control").hidden = !available;
  $("mode-hint").hidden = !available;
  if (!available) $("mode").value = "fast";
}
$("language").addEventListener("change", updateModeControls);


async function api(path, {method = "GET", body, key = room, keepalive = false} = {}) {
  const headers = {"X-RoomCaptions": "1"};
  if (key) headers["X-Room-Session"] = key;
  const response = await fetch("/api/" + path, {method, headers, body, keepalive,
    cache:"no-store", redirect:"error", signal:AbortSignal.timeout(reader ? 2200 : 1400)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || data.warning || "The room is no longer live."), {status:response.status});
  return data;
}

function status(text, live = false) {
  if ($("mic-status").textContent !== text) $("mic-status").textContent = text;
  $("mic-status").dataset.live = live ? "yes" : "no";
}

function warning(text) {
  if ($("alert").textContent !== text) $("alert").textContent = text;
  $("alert").hidden = !text;
}

function render(captions) {
  const ids = new Set(captions.map(line => line.id));
  for (const [id, row] of rendered) {
    if (!ids.has(id)) { row.remove(); rendered.delete(id); }
  }
  for (const line of captions) {
    let row = rendered.get(line.id);
    if (!row) {
      row = document.createElement("li");
      const speaker = document.createElement(reader ? "span" : "button");
      speaker.className = "caption-speaker";
      if (!reader) {
        speaker.type = "button";
        speaker.addEventListener("click", () => {
          if (!room || row.speakerId == null || !$("rename-dialog").showModal) return;
          renameId = row.speakerId;
          $("rename-name").value = speaker.textContent;
          $("rename-dialog").showModal();
          $("rename-name").select();
        });
      }
      row.append(speaker, document.createElement("span"));
      lines.append(row);
      rendered.set(line.id, row);
    }
    const [speaker, content] = row.children;
    row.speakerId = line.speaker_id ?? null;
    speaker.hidden = !line.final;
    if (line.final) {
      const label = line.speaker || "Unknown";
      if (speaker.textContent !== label) speaker.textContent = label;
      if (!reader) {
        speaker.disabled = row.speakerId == null;
        speaker.setAttribute("aria-label", row.speakerId == null ? label : `Rename ${label}`);
      }
      speaker.dataset.color = row.speakerId != null ? colorFor(row.speakerId) : "unknown";
    }
    if (content.textContent !== line.text) content.textContent = line.text;
    row.dataset.draft = line.final ? "no" : "yes";
  }
  $("empty").hidden = captions.length !== 0;
  if (following) viewport.scrollTop = viewport.scrollHeight;
}

async function wakeScreen() {
  if (!(room || readerKey) || document.hidden || !navigator.wakeLock || (wake && !wake.released)) return;
  const owner = room || readerKey;
  try {
    const lock = await navigator.wakeLock.request("screen");
    if ((room || readerKey) === owner) wake = lock;
    else await lock.release();
  } catch { /* browser can decline a wake lock */ }
}
document.addEventListener("visibilitychange", wakeScreen);

function end(message = "") {
  const key = room;
  ++epoch;
  room = null;
  starting = false;
  frames.length = 0;
  sending = false;
  if (mic) { mic.port.onmessage = null; mic.disconnect(); mic = null; }
  if (source) { source.disconnect(); source = null; }
  if (stream) { stream.getTracks().forEach(track => track.stop()); stream = null; }
  if (audio) { void audio.close().catch(() => {}); audio = null; }
  if (wake) { void wake.release().catch(() => {}); wake = null; }
  if (key) void api("stop", {method:"POST", key, keepalive:true}).catch(() => {});
  following = true;
  $("live").hidden = true;
  $("language").disabled = false;
  $("mode").disabled = false;
  toggle.textContent = "Start room";
  status(message ? "Mic off · interrupted" : "Mic off");
  warning(message);
  clearInvite();
  $("room-tools").hidden = true;
  $("tool-status").textContent = "";
  profileSnapshot = "";
  $("profiles").replaceChildren();
  $("enroll-form").reset();
  enrollmentRecording = false;
  if ($("rename-dialog").open) $("rename-dialog").close();
  render([]);
  $("empty").textContent = "When everyone is ready, start the room. Captions will appear here as people speak.";
}

async function sendFrames(owner) {
  if (sending) return;
  sending = true;
  try {
    while (owner === room && frames.length) {
      await api("audio", {method:"POST", body:frames.shift(), key:owner});
    }
  } catch (e) {
    if (owner === room) end(e.message || "Connection lost. Start again to resume.");
  } finally {
    if (owner === room) sending = false;
  }
}

async function start() {
  starting = true;
  const run = ++epoch;
  const lang = $("language").value;
  const mode = lang === "de" && accuracyAvailable ? $("mode").value : "fast";
  warning("");
  $("language").disabled = true;
  $("mode").disabled = true;
  toggle.textContent = "Cancel";
  status("Waiting for microphone");
  try {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      throw new Error("Microphone access requires a supported browser at the local address in the README.");
    }
    const mine = new AudioContext();
    audio = mine;
    const resumed = mine.resume();
    resumed.catch(() => {});
    const captured = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,
      echoCancellation:false, noiseSuppression:false, autoGainControl:false}});
    if (run !== epoch) { captured.getTracks().forEach(track => track.stop()); return; }
    stream = captured;
    await resumed;
    await mine.audioWorklet.addModule("/mic.js");
    if (run !== epoch) return;
    if (mine.sampleRate < 16000) throw new Error("The audio device sample rate is too low.");
    const {token} = await api("start", {method:"POST", body:JSON.stringify({language:lang, mode})});
    if (run !== epoch) {
      void api("stop", {method:"POST", key:token}).catch(() => {});
      return;
    }
    room = token;
    starting = false;
    lastFrame = performance.now();
    lines.lang = lang;
    source = mine.createMediaStreamSource(stream);
    mic = new AudioWorkletNode(mine, "room-mic", {channelCount:1, channelCountMode:"explicit"});
    const mutedOutput = mine.createGain();
    mutedOutput.gain.value = 0;
    source.connect(mic).connect(mutedOutput).connect(mine.destination);
    mic.onprocessorerror = () => { if (room === token) end("Microphone processing stopped."); };
    stream.getAudioTracks().forEach(track => {
      for (const event of ["ended", "mute"]) {
        track.addEventListener(event, () => { if (room === token) end("Microphone disconnected or muted."); });
      }
    });
    mic.port.onmessage = event => {
      if (room !== token) return;
      lastFrame = performance.now();
      if (frames.length >= 5) { end("Connection too slow for live audio. Start again to resume."); return; }
      // The protocol is explicit little-endian, independent of the client architecture.
      const native = new Int16Array(event.data);
      const bytes = new DataView(new ArrayBuffer(native.length * 2));
      native.forEach((value, i) => bytes.setInt16(i * 2, value, true));
      frames.push(bytes.buffer);
      void sendFrames(token);
    };
    toggle.textContent = "End room";
    status("Starting microphone");
    $("empty").textContent = "Listening. Speak near the microphone.";
    void wakeScreen();
  } catch (e) {
    if (run === epoch) end(e.name === "NotAllowedError" ? "Microphone permission denied. Allow it in your browser and try again." : e.message);
  }
}

toggle.addEventListener("click", () => {
  if (room || starting) end();
  else void start();
});
viewport.addEventListener("scroll", () => {
  following = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 35;
  $("live").hidden = following;
});
$("live").addEventListener("click", () => {
  following = true;
  viewport.scrollTop = viewport.scrollHeight;
  $("live").hidden = true;
  viewport.focus();
});
$("theme").addEventListener("click", () => {
  const light = document.documentElement.dataset.theme !== "light";
  document.documentElement.dataset.theme = light ? "light" : "dark";
  $("theme").textContent = light ? "Dark mode" : "Light mode";
});
$("size").addEventListener("change", e => {
  lines.dataset.size = e.target.value;
  if (following) viewport.scrollTop = viewport.scrollHeight;
});
window.addEventListener("pagehide", () => {
  if (reader) {
    readerKey = null;
    if (wake) void wake.release().catch(() => {});
    render([]);
    status("Not connected");
  } else end();
});
setInterval(() => {
  if (!room) return;
  const active = stream?.getAudioTracks().some(track => track.readyState === "live" && !track.muted);
  if (!active || performance.now() - lastFrame > 2300) {
    end("No audio from the microphone. Check the device and start again.");
  }
}, 150);

async function poll() {
  if (reader) {
    const key = readerKey;
    if (key) {
      try {
        const current = await api("status", {key});
        if (readerKey !== key) return;
        const live = current.mic === "live" && !current.warning;
        status(live ? "Live captions" : current.mic === "starting" ? "Waiting for microphone" : current.mic === "paused" ? "Captions paused for enrollment" : "Not live", live);
        warning(current.warning || (current.mic === "off" ? "The room is not live." : ""));
        render(live ? current.lines || [] : []);
        if (live) { $("empty").textContent = "Waiting for speech."; void wakeScreen(); }
      } catch (err) {
        if (readerKey !== key) return;
        render([]);
        status("Not connected");
        if ([401,403,404,410].includes(err.status)) {
          readerKey = null;
          if (wake) void wake.release().catch(() => {});
          warning("This reader invite ended. Ask the host for a new link.");
        } else {
          if (wake) void wake.release().catch(() => {});
          warning("Connection lost. Trying to reconnect to the room.");
        }
      }
    }
    if (readerKey) setTimeout(poll, 350);
    return;
  }
  const owner = room;
  if (owner) {
    try {
      const current = await api("status", {key:owner});
      if (room === owner) {
        if (current.warning || current.mic === "off") end(current.warning || "The room stopped.");
        else {
          const enrolling = current.enrollment?.status === "recording";
          status(enrolling ? "Voice enrollment · captions paused" : current.mic === "live" ? "Live captions are on" : "Starting microphone", current.mic === "live" && !enrolling);
          render(current.lines || []);
          renderTools(current);
        }
      }
    } catch { if (room === owner) end("Connection to the caption server lost. Start again to resume."); }
  }
  setTimeout(poll, 180);
}
void poll();
if (!reader) void api("status", {key:null}).then(current => {
  accuracyAvailable = current.german_accuracy === true;
  updateModeControls();
}).catch(() => {});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
