import { useEffect, useRef, useState } from "react";
import api from "../../utils/api";
import { subscribeQueueUpdates } from "../../utils/realtime";
import { chime, unlockSound } from "../../utils/turnAlerts";
import Icon from "../common/Icon";

const REFRESH_MS = 15000;
const ANNOUNCE_MS = 8000;

// Loads the public waiting-screen data for one doctor and keeps it live.
export function useWaitingScreen(doctorId) {
  const [screen, setScreen] = useState(null);
  const [state, setState] = useState("loading"); // loading | live | offline | missing
  const [announce, setAnnounce] = useState(null);
  const lastServing = useRef(undefined);

  useEffect(() => {
    if (!doctorId) return undefined;
    let cancelled = false;
    lastServing.current = undefined;
    setScreen(null);
    setState("loading");

    const load = async () => {
      try {
        const { data } = await api.get(`/tokens/waiting-screen/${Number(doctorId)}`);
        if (cancelled) return;
        const serving = data.now_serving?.token_number ?? null;
        // Announce a newly called token, but not the one already showing on first load.
        if (lastServing.current !== undefined && serving !== null && serving !== lastServing.current) {
          setAnnounce({ token: data.now_serving, doctorName: data.doctor_name, at: Date.now() });
        }
        lastServing.current = serving;
        setScreen(data);
        setState("live");
      } catch (error) {
        if (cancelled) return;
        setState(error?.response?.status === 404 ? "missing" : "offline");
      }
    };

    load();
    const timer = setInterval(load, REFRESH_MS);
    const unsubscribe = subscribeQueueUpdates((event) => {
      if (event?.type === "appointment_update" || event?.type === "queue_update") load();
    });
    return () => {
      cancelled = true;
      clearInterval(timer);
      unsubscribe();
    };
  }, [doctorId]);

  useEffect(() => {
    if (!announce) return undefined;
    const timer = setTimeout(() => setAnnounce(null), ANNOUNCE_MS);
    return () => clearTimeout(timer);
  }, [announce]);

  return { screen, state, announce };
}

function speak(text) {
  try {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 0.9;
    window.speechSynthesis.speak(utterance);
  } catch {
    // Speech is optional.
  }
}

function formatEta(minutes) {
  if (minutes == null) return "";
  if (minutes <= 1) return "Next";
  if (minutes < 60) return `~${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `~${h} h${m ? ` ${m} min` : ""}`;
}

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="qb-clock">
      <strong>{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</strong>
      <span>{now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</span>
    </div>
  );
}

// The waiting-room board. `tv` makes it fill the screen with large type and
// shows the sound/fullscreen controls; otherwise it renders as a preview.
export default function QueueBoard({ doctorId, tv = false }) {
  const { screen, state, announce } = useWaitingScreen(doctorId);
  // Browsers only allow sound after a click, so it starts off on every load.
  const [soundOn, setSoundOn] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  useEffect(() => {
    if (!announce || !tv || !soundOn) return;
    chime(2);
    const doctor = announce.doctorName ? `${announce.doctorName}'s` : "the doctor's";
    setTimeout(() => speak(`Token ${announce.token.token_number}, please go to ${doctor} room.`), 1300);
  }, [announce, tv, soundOn]);

  useEffect(() => {
    const onChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    if (next) {
      unlockSound();
      chime(1);
    }
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else document.documentElement.requestFullscreen?.().catch(() => {});
  };

  if (state === "missing") {
    return (
      <div className={`qb ${tv ? "qb-tv" : "qb-preview"}`}>
        <div className="qb-message">
          <h2>This doctor isn't taking patients</h2>
          <p>The doctor may be unavailable or the link may be wrong.</p>
          {tv ? (
            <a className="qb-btn" href="/waiting-screen">
              Choose another doctor
            </a>
          ) : null}
        </div>
      </div>
    );
  }

  if (!screen) {
    return (
      <div className={`qb ${tv ? "qb-tv" : "qb-preview"}`}>
        <div className="qb-message">
          <p>{state === "offline" ? "Can't reach the server. Retrying…" : "Loading the queue…"}</p>
        </div>
      </div>
    );
  }

  const serving = screen.now_serving;
  const upcoming = screen.upcoming_tokens || [];

  return (
    <div className={`qb ${tv ? "qb-tv" : "qb-preview"}`}>
      <header className="qb-header">
        <div className="qb-brand">
          <span className="qb-logo" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          <div>
            <h1>{screen.doctor_name}</h1>
            <p>OPD queue</p>
          </div>
        </div>
        <Clock />
      </header>

      <main className="qb-main">
        <section className={`qb-serving ${announce ? "qb-announce" : ""}`} aria-live="polite">
          <span className="qb-label">Now serving</span>
          {serving ? (
            <>
              <strong className="qb-serving-token">{serving.token_number}</strong>
              <span className="qb-serving-name">{serving.display_name}</span>
              <span className="qb-serving-hint">Please go to {screen.doctor_name}'s room</span>
            </>
          ) : !upcoming.length && screen.closed_message ? (
            <>
              <strong className="qb-serving-token qb-closed">Closed</strong>
              <span className="qb-serving-hint">{screen.closed_message.replace(/\.$/, "")}</span>
            </>
          ) : (
            <>
              <strong className="qb-serving-token qb-dash">–</strong>
              <span className="qb-serving-hint">
                {upcoming.length ? "The doctor will call the next token shortly" : "No one is waiting right now"}
              </span>
            </>
          )}
        </section>

        <section className="qb-next">
          <span className="qb-label">Up next</span>
          {upcoming.length ? (
            <ol className="qb-list">
              {upcoming.slice(0, tv ? 7 : 6).map((token, index) => (
                <li key={token.token_number} className={index === 0 ? "qb-first" : ""}>
                  <span className="qb-list-token">{token.token_number}</span>
                  <span className="qb-list-name">
                    {token.display_name}
                    {token.priority === "emergency" ? <em className="qb-urgent">Urgent</em> : null}
                  </span>
                  <span className="qb-list-eta">{formatEta(token.estimated_wait_minutes)}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="qb-empty">No more tokens in the queue.</p>
          )}
        </section>
      </main>

      <footer className="qb-footer">
        <div className="qb-facts">
          <span>
            <b>{screen.waiting_count}</b> waiting
          </span>
          {screen.average_service_minutes ? (
            <span>
              about <b>{screen.average_service_minutes} min</b> per patient
            </span>
          ) : null}
          {!screen.accepting_bookings && screen.availability_label ? (
            <span className="qb-bookings-closed">No new bookings · {screen.availability_label}</span>
          ) : null}
          <span className={`qb-live ${state === "live" ? "" : "qb-offline"}`}>
            <i /> {state === "live" ? "Live" : "Reconnecting…"}
          </span>
        </div>
        {tv ? (
          <div className="qb-controls">
            <button type="button" className="qb-btn" onClick={toggleSound} aria-pressed={soundOn}>
              <Icon name="bell" size={16} /> {soundOn ? "Sound on" : "Turn on sound"}
            </button>
            <button type="button" className="qb-btn" onClick={toggleFullscreen}>
              <Icon name="screen" size={16} /> {isFullscreen ? "Exit full screen" : "Full screen"}
            </button>
          </div>
        ) : null}
      </footer>
    </div>
  );
}
