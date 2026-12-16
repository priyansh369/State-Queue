function storedToken() {
  try {
    return JSON.parse(localStorage.getItem("smarthospital_auth") || "null")?.token || null;
  } catch {
    return null;
  }
}

// Anyone can listen (the public waiting screen does). Logged-in users identify
// themselves right after connecting so the server can include the patient
// details they are allowed to see. The token is sent as a message, not in the
// URL, so it doesn't end up in server logs.
export function subscribeQueueUpdates(onEvent) {
  let ws = null;
  let stopped = false;
  let retry = 0;
  let pingTimer = null;
  let reconnectTimer = null;

  const clearTimers = () => {
    if (pingTimer) clearInterval(pingTimer);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    pingTimer = null;
    reconnectTimer = null;
  };

  const connect = () => {
    if (stopped) return;

    const url = import.meta.env.VITE_WS_URL || "ws://127.0.0.1:8000/ws";
    ws = new WebSocket(url);

    ws.onopen = () => {
      retry = 0;
      clearTimers();
      const token = storedToken();
      if (token) ws.send(JSON.stringify({ type: "auth", token }));
      pingTimer = setInterval(() => {
        try {
          ws?.send("ping");
        } catch {
          // ignore
        }
      }, 15000);
    };

    ws.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data);
        onEvent(parsed);
      } catch {
        // ignore non-JSON payloads
      }
    };

    ws.onerror = () => {
      try {
        ws?.close();
      } catch {
        // ignore
      }
    };

    ws.onclose = () => {
      clearTimers();
      if (stopped) return;
      const delay = Math.min(10000, 500 * 2 ** retry);
      retry += 1;
      reconnectTimer = setTimeout(connect, delay);
    };
  };

  connect();

  return () => {
    stopped = true;
    clearTimers();
    try {
      ws?.close();
    } catch {
      // ignore
    }
  };
}

