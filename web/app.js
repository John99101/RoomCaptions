"use strict";
const $ = id => document.getElementById(id);
const viewport = $("viewport"), lines = $("lines"), toggle = $("toggle");
let room = null, stream, audio, source, mic, wake, starting = false, epoch = 0;
let frames = [], sending = false, following = true, lastFrame = 0;
const rendered = new Map();
let accuracyAvailable = false;

function updateModeControls() {
  const available = accuracyAvailable && $("language").value === "de";
  $("mode-control").hidden = !available;
  $("mode-hint").hidden = !available;
  if (!available) $("mode").value = "fast";
}
$("language").addEventListener("change", updateModeControls);


async function api(path, {method = "GET", body, key = room, keepalive = false} = {}) {
  const headers = {"X-RoomCaptions": "1"};
  if (key) headers["X-Room-Session"] = key;
  const response = await fetch("/api/" + path, {method, headers, body, keepalive,
    cache:"no-store", signal:AbortSignal.timeout(1400)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || data.warning || "The room is no longer live.");
  return data;
}

function status(text, live = false) {
  $("mic-status").textContent = text;
  $("mic-status").dataset.live = live ? "yes" : "no";
}

function warning(text) {
  $("alert").textContent = text;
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
      lines.append(row);
      rendered.set(line.id, row);
    }
    if (row.textContent !== line.text) row.textContent = line.text;
    row.dataset.draft = line.final ? "no" : "yes";
  }
  $("empty").hidden = captions.length !== 0;
  if (following) viewport.scrollTop = viewport.scrollHeight;
}

async function wakeScreen() {
  if (!room || document.hidden || !navigator.wakeLock || (wake && !wake.released)) return;
  const owner = room;
  try {
    const lock = await navigator.wakeLock.request("screen");
    if (room === owner) wake = lock;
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
window.addEventListener("pagehide", () => end());
setInterval(() => {
  if (!room) return;
  const active = stream?.getAudioTracks().some(track => track.readyState === "live" && !track.muted);
  if (!active || performance.now() - lastFrame > 2300) {
    end("No audio from the microphone. Check the device and start again.");
  }
}, 150);

async function poll() {
  const owner = room;
  if (owner) {
    try {
      const current = await api("status", {key:owner});
      if (room === owner) {
        if (current.warning || current.mic === "off") end(current.warning || "The room stopped.");
        else {
          status(current.mic === "live" ? "Live captions are on" : "Starting microphone", current.mic === "live");
          render(current.lines);
        }
      }
    } catch { if (room === owner) end("Connection to the caption server lost. Start again to resume."); }
  }
  setTimeout(poll, 180);
}
void poll();
void api("status", {key:null}).then(current => {
  accuracyAvailable = current.german_accuracy === true;
  updateModeControls();
}).catch(() => {});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
