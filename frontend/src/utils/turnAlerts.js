// "Your turn is near" alerts for patients waiting in the queue.
//
// Works while the app is open in a tab (in the background too). Each patient
// gets each alert at most once, even across page reloads. When the browser
// can't show notifications (blocked, unsupported, iPhone outside a home-screen
// app) the page still alerts with a banner, a sound, a vibration and the tab
// title.

const PREF_KEY = "statq_turn_alerts";
const FIRED_KEY = "statq_turn_alerts_fired";

// Alert when this many people (or fewer) are still ahead of the patient.
export const NEAR_PEOPLE_AHEAD = 2;

let audioCtx = null;
let workerReady = null;

export function notificationsSupported() {
  return typeof window !== "undefined" && "Notification" in window;
}

export function notificationPermission() {
  return notificationsSupported() ? Notification.permission : "unsupported";
}

export function alertsEnabled() {
  return localStorage.getItem(PREF_KEY) !== "off";
}

export function registerAlertWorker() {
  if (workerReady || !("serviceWorker" in navigator)) return workerReady;
  workerReady = navigator.serviceWorker
    .register("/sw.js")
    .then(() => navigator.serviceWorker.ready)
    .catch(() => null);
  return workerReady;
}

// Must run from a click: browsers only allow the permission prompt and audio
// after the user does something.
export async function enableAlerts() {
  localStorage.setItem(PREF_KEY, "on");
  unlockSound();
  registerAlertWorker();
  if (notificationsSupported() && Notification.permission === "default") {
    try {
      await Notification.requestPermission();
    } catch {
      // Old Safari only supports the callback form; ignore.
    }
  }
  return notificationPermission();
}

export function disableAlerts() {
  localStorage.setItem(PREF_KEY, "off");
}

export function unlockSound() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    audioCtx = audioCtx || new Ctx();
    if (audioCtx.state === "suspended") audioCtx.resume();
  } catch {
    audioCtx = null;
  }
}

export function chime(times) {
  try {
    unlockSound();
    if (!audioCtx || audioCtx.state !== "running") return;
    const start = audioCtx.currentTime;
    for (let i = 0; i < times; i += 1) {
      [660, 880].forEach((freq, j) => {
        const t = start + i * 0.7 + j * 0.18;
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
        osc.connect(gain).connect(audioCtx.destination);
        osc.start(t);
        osc.stop(t + 0.4);
      });
    }
  } catch {
    // Sound is a nice-to-have.
  }
}

let originalTitle = null;
function flagTitle(text) {
  if (document.visibilityState === "visible" && document.hasFocus()) return;
  if (originalTitle === null) originalTitle = document.title;
  document.title = `🔔 ${text}`;
  const restore = () => {
    if (document.visibilityState !== "visible") return;
    if (originalTitle !== null) document.title = originalTitle;
    originalTitle = null;
    document.removeEventListener("visibilitychange", restore);
    window.removeEventListener("focus", restore);
  };
  document.addEventListener("visibilitychange", restore);
  window.addEventListener("focus", restore);
}

async function showSystemNotification(title, body, tag) {
  if (notificationPermission() !== "granted") return false;
  const options = { body, tag, renotify: true, icon: "/icon-192.png", badge: "/icon-192.png", data: { url: "/patient" } };
  try {
    const reg = await Promise.race([
      registerAlertWorker(),
      new Promise((resolve) => setTimeout(() => resolve(null), 1500)),
    ]);
    if (reg?.showNotification) {
      await reg.showNotification(title, options);
      return true;
    }
  } catch {
    // fall back to the page notification below
  }
  try {
    const n = new Notification(title, options);
    n.onclick = () => {
      window.focus();
      n.close();
    };
    return true;
  } catch {
    return false;
  }
}

// Where the patient stands: null (nothing to say), "near" or "now".
export function turnStage(patient) {
  if (!patient || patient.status !== "waiting") return null;
  const position = Number(patient.queue_number);
  if (!Number.isFinite(position) || position < 1) return null;
  if (position === 1) return "now";
  if (position - 1 <= NEAR_PEOPLE_AHEAD) return "near";
  return null;
}

function readFired() {
  try {
    return JSON.parse(localStorage.getItem(FIRED_KEY)) || {};
  } catch {
    return {};
  }
}

// Fires the alert for this stage once per patient. Returns the message shown,
// or null if nothing was due.
export function alertForTurn(patient, doctorName, tokenNumber) {
  const stage = turnStage(patient);
  if (!stage || !alertsEnabled()) return null;

  const fired = readFired();
  const already = fired[patient.id] || [];
  if (already.includes(stage) || (stage === "near" && already.includes("now"))) return null;
  // Only remember the current patient so the store never grows.
  localStorage.setItem(FIRED_KEY, JSON.stringify({ [patient.id]: [...already, stage] }));

  const ahead = Number(patient.queue_number) - 1;
  const message =
    stage === "now"
      ? {
          title: "It's your turn",
          body: `Please go to ${doctorName || "the doctor"}'s room now.${tokenNumber ? ` Token ${tokenNumber}.` : ""}`,
        }
      : {
          title: "Your turn is near",
          body: `${ahead} ${ahead === 1 ? "person is" : "people are"} ahead of you. Please stay close to ${
            doctorName || "the doctor"
          }'s room.`,
        };

  showSystemNotification(message.title, message.body, `statq-turn-${patient.id}`);
  chime(stage === "now" ? 3 : 1);
  if (navigator.vibrate) navigator.vibrate(stage === "now" ? [300, 150, 300, 150, 300] : [250]);
  flagTitle(message.title);
  return { stage, ...message };
}
